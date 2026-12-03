# L2 有限产能排程（正排 + 甘特 + 人工确认回写）系统设计

| 项 | 内容 |
|---|---|
| 文档版本 | v1.0（系统设计 / 工程实现依据） |
| 上游输入 | `docs/PRD-L2-Scheduling.md` v1.0（唯一需求来源）；风格对齐 `docs/ARCHITECTURE-L1-Scheduling.md` |
| 技术栈 | Flask 2.2.5 + SQLAlchemy 3.0.5 + Jinja2 + Bootstrap5 + Flask-Migrate / MySQL 5.5（内网单体） |
| 计算位置 | 服务端唯一口径：`app/services/scheduling_service.py`（与 L1 七个函数并列，**不改 L1 语义**） |
| 迁移 head | 保持 `c4d5e6f7a8b9`；**本期不新增 Alembic 迁移**（见第 7 节结论） |
| 回归基线 | `DB_ENGINE=sqlite venv/Scripts/python.exe -m pytest tests -q`（基线 720 passed） |

> **决策前置声明**：team-lead 已对 PRD 第十一节开放问题拍板（O-1 方案 B、O-2 回写后 `plan_manual=False`、O-3 手工调整仅会话内有效、O-4 混合方案、O-5 统一 `production.schedule`、O-6 不允许超载 + 人工超载预警、O-7~O-10 默认口径）。本文严格遵循，不再推翻，并在第 11、13 节记录理由与被否决方案的代价。

---

## 1. 设计目标、范围与已定口径

### 1.1 目标
有限日产能**正排** + 工序级**甘特可视化** + 人工确认**可控回写**。不追求最优解、不自动决策：让计划员「看得见排布、调得动工序、回写可控」。

### 1.2 范围
- 做：正排算法、甘特 + 列表（同源数据）、单工序手工调整、人工确认回写、超载/预计超期预警、数据权限与审计、权限/菜单/国际化增量。
- 不做：工序级计划日期落库、新字段/新表/新迁移、设备/班组主数据、节假日日历、动态自动重排、L3 求解器（守轻量边界）。
- 保留 L1 全部 7 个函数与行为（`sum_standard_hours` / `calculate_plan` / `apply_plan` / `is_overdue` / `is_start_warning` / `days_remaining` / `plan_status`），L2 函数并列追加。

### 1.3 已定口径速览
| 决策 | 结论 |
|---|---|
| O-1 | 工序级计划日期**不落库**；建议态仅存在；回写只写 `plan_start_date` / `plan_end_date`；无新字段/表/迁移 |
| O-2 | 回写后 `plan_manual=False`（含显式覆盖人工锁定工单）；审计记 `original_manual` 与覆盖动作 |
| O-3 | 手工调整仅本次建议会话有效；「重新生成建议 / 重置建议」即丢弃全部调整，UI 明示 |
| O-4 | session 只存小参数 + 每次请求无状态重算；30 分钟过期；快照签名陈旧检测（详见 4.2~4.4） |
| O-5 | 查看 / 生成 / 调整 / 回写统一 `production.schedule`，不放宽为 `production.view` |
| O-6 | 自动排程不允许超载（按产能顺延）；超载色块仅由人工把工序调整到已排满日期产生，标红且调整仍生效 |
| O-7~O-10 | 已完结不参与、软删按 0、`priority` 接入排序、交期落周末竖线保留原值 |

---

## 2. 总体架构与分层

### 2.1 分层职责

| 层 | 载体 | 职责 | 严禁 |
|---|---|---|---|
| **服务层（纯函数）** | `app/services/scheduling_service.py` 追加 L2 函数 | 正排计算、排序、快照签名、回写落值；`today` / `capacity` 可注入；duck typing 读对象，不 import models | 不 commit、不读 session、不 import app.models、不改 L1 函数 |
| **路由层** | `app/routes/production.py` 追加 5 个路由 | 权限/数据权限校验、参数校验、session 读写、事务编排、flash、审计 | 不写排程算法；工单一律经 `base_order_query()` |
| **模板层** | `app/templates/production/schedule.html`（新建） | 工作台（选工单/起点日）、甘特图、同源列表、工序调整入口、确认表单、L1/L2 双标签 | 不计算业务规则；只消费 `suggestion` 契约 |
| **session 暂存层** | Flask 签名 cookie，键 `l2_schedule` | 只存小参数（批次号/id 列表/调整映射/时间戳/签名）；**不存建议结果** | 不塞入完整建议（会爆 4KB，见 4.4） |

### 2.2 调用链

```mermaid
flowchart TD
    U[计划员] -->|GET schedule| R1[production.schedule 路由]
    R1 -->|base_order_query 数据权限| DB[(WorkOrder/Step/Process)]
    R1 -->|有 batch 则重算| SV[scheduling_service L2 纯函数]
    SV -->|SuggestionResult| T[schedule.html 甘特+列表]
    U -->|POST generate| R2[generate 路由]
    R2 -->|校验权限/id/起点日| DB
    R2 -->|写小参数+签名| S[session l2_schedule]
    U -->|POST adjust| R3[adjust 路由]
    R3 -->|校验 step/日期| S
    U -->|POST confirm| R5[confirm 路由]
    R5 -->|读参数→重算→校验签名| SV
    R5 -->|apply_schedule_plan→审计→commit| DB
    R5 -->|确认成功清 batch| S
```

### 2.3 新增服务层函数（与 L1 七函数并列）

| 函数签名 | 职责 | 关键约束 |
|---|---|---|
| `next_workday_incl(d)` → `date`（建议加到 `time_utils`，对称于 `prev_workday_incl`） | 含当日的向后工作日锚定 | 纯函数，周一~周五 |
| `order_sort_key(order)` → `tuple` | 排序键：`priority`→`due_date`（空置后）→`id` | 返回可比较 tuple，避免 `None < date` |
| `step_hours(step, quantity)` → `float` | 单工序工时 = `standard_hours × quantity`；无效工序返回 0 | duck typing；软删/空工时按 0 |
| `build_suggestion(orders, start_date, capacity=None, adjustments=None)` → `dict` | **核心正排**：产出 SuggestionResult | `capacity` 可注入；`<=0` 抛 `ValueError`；纯函数、幂等 |
| `snapshot_signature(orders)` → `str` | 工单关键字段快照签名（sha256 前 16 位） | 覆盖全部影响排程/回写的字段 |
| `apply_schedule_plan(order, suggest_start, suggest_end)` → `None` | **L2 专用写库入口**：写两日期 + `plan_manual=False`（O-2），不 commit | 与 L1 `apply_plan` 并列；L2 回写**不得**调用 `apply_plan`（它是倒排语义，会覆盖成正排之外的日期） |

> **写库入口协调（FR-7 / O-2）**：L1 `apply_plan` 仍是「单工单倒排」的唯一写库入口，语义不变；L2 新增 `apply_schedule_plan` 作为「正排建议回写」的写库入口，二者互不影响。L2 回写**不走** `apply_plan`，因为后者会用 `due_date` 倒推日期，覆盖掉正排建议值。

### 2.4 确认回写时序（核心事务）

```mermaid
sequenceDiagram
    actor P as 计划员
    participant V as production.schedule 路由
    participant S as session(l2_schedule)
    participant SV as scheduling_service
    participant DB as 数据库

    P->>V: POST confirm (+csrf, 可选 confirm_override)
    V->>S: 读取 batch 参数
    alt batch 不存在 / 已过期(>30min)
        V-->>P: flash「建议已过期，请重新生成」并清 session
    end
    V->>DB: base_order_query().filter(id.in_(order_ids))
    DB-->>V: 可见工单集合（数据权限）
    alt 数量不符（越权/被删）
        V-->>P: flash 中止，不写库
    end
    V->>DB: 加载工单+工序（当前数据）
    V->>SV: snapshot_signature(orders)
    SV-->>V: sig'
    alt sig' != session.snapshot_sig
        V-->>P: flash「数据已变化，请重新生成建议」+清 session
    end
    V->>SV: build_suggestion(orders, start_date, capacity, adjustments)
    SV-->>V: SuggestionResult
    V->>V: 过滤 writable（未完结 + plan_manual/override）
    loop 每个回写工单
        V->>SV: apply_schedule_plan(order, start, end) 写两日期+plan_manual=False
    end
    V->>DB: log_operation(summary 含 batch_id + 前后摘要)
    V->>DB: commit()
    V->>S: 清 l2_schedule（幂等）
    V-->>P: flash 回写结果 + 重定向 GET schedule
```

---

## 3. 正排算法（核心）

### 3.1 排序键（稳定、幂等、接入 L1 的 priority）

```python
PRIORITY_RANK = {'high': 0, 'normal': 1, 'low': 2}

def order_sort_key(order):
    prio = PRIORITY_RANK.get(getattr(order, 'priority', None), 1)
    due = getattr(order, 'due_date', None)
    due_key = (1, date.max) if due is None else (0, due)   # 空交期排最后；避免 None<date
    return (prio, due_key, getattr(order, 'id', 0) or 0)   # id 升序兜底 → 全序 → 幂等
```
- 完全同键的工单按 `id` 决胜，保证全序（total order），因此排序结果确定。

### 3.2 工序工时口径
```
step_hours = Process.standard_hours × order.quantity
```
- 与 L1「单件参考工时 × 数量」一致；**不得**用 `WorkOrderStep.labor_hours`（完工实耗）。
- 无效工序（无 `process` / `process.is_deleted` / `step.is_deleted` / 工时为空或 0）按 0 计并跳过。
- 工单 `planned_hours` = Σ 有效 `step_hours`。

### 3.3 产能池与跨天续排（O-6：自动不超载）
- 共享全局 `day_load: dict[date, float]`，默认 0；`capacity = DAILY_CAPACITY_HOURS`（默认 8，可注入）。
- 工序按「工单排序键 → 工序 `seq`」展开成有序序列，依次填充；同一工作日可容纳多个工单的工序（按小时累加）。
- 单道工序工时未装完的部分**顺延到下一工作日续排**（跳过周末）；当天累计永不超过 `capacity`。
- 每道工序：开始日 = 首个工时落入的工作日；结束日 = 最后一个工时落入的工作日。

### 3.4 人工调整注入与超载（O-3 / O-6）
- `adjustments: {step_id: target_date}` 作为输入的一部分。`target_date` 必须是工作日、`>= start_date`。
- **钉住语义**：被调整的工序强制从 `target_date` 起排，其**整道工序工时压入 `target_date` 一天**（首日无视产能上限累加），因此若该日已被其他工序占满即产生 `day_load[target_date] > capacity` → 标记超载日、对应色块标红，**调整仍生效**。
- 同工单后续工序从被调整工序的结束日起继续按序排（不早于前道结束日），并重新走产能池填充。
- 「重新生成建议 / 重置建议」丢弃 `adjustments`，回到 3.3 原始正排（O-3）。

### 3.5 产出与超期判定
- 工单建议起止 = 首道有效工序开始日 / 末道有效工序结束日；无有效工序 → 该工单不产出排程行（标注「无有效工序工时，未排程」，**不伪造 1 天**）。
- `overload_days = {d | day_load[d] > capacity + 1e-6}`（浮点容差）。
- `is_expected_late = suggest_end > due_date`（`due_date` 非空才判；交期落周末不影响正排，竖线保留原值）。
- `writable = status ∈ {pending, in_progress} 且 (not plan_manual 或 id ∈ override_manual_ids)`.

### 3.6 完整伪代码

```python
def build_suggestion(orders, start_date, capacity=None, adjustments=None) -> dict:
    if capacity is None: capacity = current_app.config['DAILY_CAPACITY_HOURS']
    if capacity <= 0: raise ValueError('DAILY_CAPACITY_HOURS 必须大于 0')
    adjustments = adjustments or {}
    anchor = next_workday_incl(start_date)          # 起点非工作日 → 下一工作日
    day_load = {}                                    # date -> 已占小时（共享产能池）
    rows = []

    def alloc(earliest, hours, pinned=False):
        """从 earliest 起把 hours 小时填入产能池，返回 (first_day, last_day)。"""
        cur = next_workday_incl(earliest)
        first = cur
        remaining = hours
        while remaining > 0:
            used = day_load.get(cur, 0.0)
            if pinned and cur == first:
                day_load[cur] = used + remaining    # 钉住首日：无视上限，制造超载并预警
                remaining = 0
            else:
                free = capacity - used
                if free > 1e-9:
                    take = min(free, remaining)
                    day_load[cur] = used + take
                    remaining -= take
                if remaining > 1e-9:
                    cur = next_workday(cur)          # 顺延下一工作日
        return first, cur

    for order in sorted(orders, key=order_sort_key):
        valid_steps = [s for s in (getattr(order,'steps',None) or [])
                       if not getattr(s,'is_deleted',False)
                       and getattr(s,'process',None) is not None
                       and not s.process.is_deleted
                       and (s.process.standard_hours or 0) > 0]
        if not valid_steps:                          # 无有效工序：标注但不排程
            rows.append(no_plan_row(order)); continue
        quantity = getattr(order,'quantity',1) or 1
        prev_end, step_rows = None, []
        for s in sorted(valid_steps, key=lambda x: x.seq):
            hours = round(float(s.process.standard_hours) * quantity, 2)
            pinned = str(s.id) in adjustments
            earliest = adjustments[str(s.id)] if pinned else (prev_end or anchor)
            s_start, s_end = alloc(earliest, hours, pinned=pinned)
            prev_end = s_end
            step_rows.append(dict(step_id=s.id, seq=s.seq, name=s.name, hours=hours,
                                  suggest_start=s_start, suggest_end=s_end, adjusted=pinned))
        due = getattr(order,'due_date',None)
        o_start, o_end = step_rows[0]['suggest_start'], step_rows[-1]['suggest_end']
        rows.append(dict(
            order_id=order.id, order_no=order.order_no, product_name=order.product_name,
            quantity=quantity, priority=getattr(order,'priority','normal'), due_date=due,
            suggest_start=o_start, suggest_end=o_end,
            planned_hours=round(sum(r['hours'] for r in step_rows), 2),
            is_expected_late=bool(due and o_end > due),
            plan_manual=bool(getattr(order,'plan_manual',False)), steps=step_rows))
    return dict(
        batch_id=..., start_date=anchor, capacity=capacity, generated_at=...,
        order_rows=rows,
        overload_days=sorted(d for d,v in day_load.items() if v > capacity + 1e-6),
        expected_late_orders=[r['order_id'] for r in rows if r['is_expected_late']],
        stale=False)
```

### 3.7 幂等性与复杂度
- **幂等**：排序为全序（priority→due_date→id）；`day_load` 每次从空重建；调整映射是确定性输入。相同 `(orders, start_date, capacity, adjustments)` 必得逐字段一致的输出（无随机、无 `today()` 隐式取值——起点日由路由注入）。
- **无 N²**：排序 O(N log N)；工序展开 O(M)；产能池用 `dict` 按日累加、跨天游标单向推进，单工序最多跨 D 个工作日，总 O(M×D)。规模上界 M≤200×20=4000、D<90，约 36 万次简单操作，毫秒级，满足「50 工单×10 工序 <3 秒」。
- **today/capacity 注入**：`start_date` 由路由用 `time_utils.today()` 注入，纯函数内部不取当前时间；`capacity` 可显式传值以便零 app context 单测。

---

## 4. 数据结构契约（供模板与路由共用）

### 4.1 建议结果对象与 session 结构（classDiagram）

```mermaid
classDiagram
    class SuggestionResult {
        +str batch_id
        +date start_date
        +float capacity
        +str generated_at
        +list~OrderRow~ order_rows
        +list~date~ overload_days
        +list~int~ expected_late_orders
        +bool stale
    }
    class OrderRow {
        +int order_id
        +str order_no
        +str product_name
        +int quantity
        +str priority
        +date due_date
        +date suggest_start
        +date suggest_end
        +float planned_hours
        +bool is_expected_late
        +bool plan_manual
        +bool writable
        +list~StepRow~ steps
    }
    class StepRow {
        +int step_id
        +int seq
        +str name
        +float hours
        +date suggest_start
        +date suggest_end
        +bool adjusted
        +bool overloaded
    }
    class L2Session {
        +str batch_id
        +str start_date
        +list~int~ order_ids
        +dict adjustments
        +float generated_at
        +str snapshot_sig
        +list~int~ override_manual_ids
    }
    class L2Service {
        +order_sort_key(order) tuple
        +step_hours(step, quantity) float
        +build_suggestion(orders, start_date, capacity, adjustments) dict
        +snapshot_signature(orders) str
        +apply_schedule_plan(order, start, end) None
    }
    SuggestionResult "1" *-- "N" OrderRow
    OrderRow "1" *-- "N" StepRow
    L2Service ..> SuggestionResult : builds
    L2Service ..> L2Session : signature
```

- `SuggestionResult` 以普通 `dict` 传递（JSON 友好、模板 `row.xxx` 可直接取），字段/类型如上；不落库、不进 session，每次请求重算。
- `StepRow.overloaded`：由渲染时按其 `suggest_start ∈ overload_days` 派生，或路由统一置位，供甘特色块标红。
- `OrderRow.writable`：确认时用于决定是否回写及是否标注「人工锁定」。

### 4.2 session 暂存结构（键 `l2_schedule`）

```python
session['l2_schedule'] = {
    'batch_id': 'a1b2c3d4',           # uuid4().hex[:8]
    'start_date': '2026-11-19',       # 已锚定工作日，字符串
    'order_ids': [12, 15, 21],        # 选中工单 id（已过数据权限）
    'adjustments': {'308': '2026-11-20'},  # step_id(str) -> 目标工作日(str)
    'generated_at': 1763529600.0,     # time.time()
    'snapshot_sig': '9f2a...c1',      # sha256 前 16 位
    'override_manual_ids': [21],      # 显式勾选覆盖人工锁定的工单 id
}
```

### 4.3 快照签名算法（陈旧检测）

```python
def snapshot_signature(orders) -> str:
    payload = []
    for o in sorted(orders, key=lambda x: x.id):
        steps = [[s.id, s.seq, s.process_id, getattr(s,'is_deleted',False),
                  (s.process.standard_hours if s.process and not s.process.is_deleted else None)]
                 for s in (getattr(o,'steps',None) or [])]
        payload.append([o.id, o.order_no, str(o.plan_start_date), str(o.plan_end_date),
                        str(o.due_date), o.quantity, o.priority, o.status,
                        bool(o.plan_manual), steps])
    raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]
```
- 覆盖全部影响排程与回写的字段（含 `plan_start_date/plan_end_date`）：因此 L1 重新倒排、编辑数量/交期/工序、他处回写都会使签名变化 → 确认时中止并提示重新生成。
- **重复确认的幂等不依赖签名**：确认成功后立即清 `l2_schedule`；重复 confirm 因无 batch 而提示「已确认/已过期」。审计按 `batch_id` 可追溯，必要时按 batch_id 去重防并发双写。

### 4.4 session 大小上界评估与超限降级（O-4 核心）

Flask 默认 session 是 itsdangerous 签名 cookie，浏览器 cookie 通常上限 4096 字节（含全站其他 cookie），且签名/base64 使实际 cookie 约为 JSON 体积的 1.3~1.4 倍。逐项估算（JSON 原文 → cookie）：

| 项 | 满配估算 | 说明 |
|---|---|---|
| 固定字段（batch/start/generated_at/sig/keys） | ~0.15 KB | — |
| `order_ids` 200 个 int | ~1.4 KB → ~1.9 KB | `[12345,12346,...]` |
| `adjustments` 每条 `{step_id:date}` | ~25 B/条 | 50 条 ≈1.25 KB → ~1.7 KB |
| **200 工单 + 50 条调整合计** | **~3.6~4 KB** | **逼近 4KB 上限** |
| 200 工单 + 200 条调整 | ~7~9 KB | **超限，cookie 被浏览器丢弃 → session 失效** |

**评估结论**：session 只存小参数在高调整量下仍会逼近/突破 4KB。降级策略（按优先级实施）：

1. **硬阈值守卫**：`generate`/`adjust` 写 session 前，用 `len(itsdangerous 序列化结果)` 估算字节数；设 `L2_SESSION_BUDGET = 3800`（给其他 cookie 留余量）。超限则拒绝并 flash「工单/调整过多，请分批排程」。
2. **数量上限**：单次排程工单软上限 100（PRD 典型 50）、硬上限 200；`MAX_ADJUSTMENTS = 40`。100 工单 + 40 调整约 2.4 KB cookie，安全。
3. **紧凑编码**：`order_ids` 存逗号分隔字符串 `"1,2,3"` 而非 JSON 数组；`adjustments` 的键用 `str(step_id)`、值用 `YYYY-MM-DD`（10 字符，不用完整 datetime）。
4. **终极降级（可选，需 team-lead 另行确认）**：改服务端进程内 dict 缓存（键 `cache_key`）存全部参数，session 只存 32~40 字符 key + 过期时间。单机内网部署可接受，但引入进程内状态、重启丢失，代价是运维复杂度；不作为本期默认方案。

---

## 5. 回写事务与并发

### 5.1 事务边界（`POST confirm`，顺序即边界）
1. `@login_required` + `@permission_required('production.schedule')`；CSRF 由全局 `CSRFProtect` 校验。
2. 读 `session['l2_schedule']`；不存在 → flash「建议已过期，请重新生成」，重定向。
3. 过期校验：`time.time() - generated_at > 1800` → 清 session + flash「建议已过期」。
4. 二次确认：若 `override_manual_ids` 非空，表单须带 `confirm_override=1`，否则中止并提示先勾选确认。
5. **数据权限**：`base_order_query().filter(WorkOrder.id.in_(order_ids)).all()`；返回数量与 `order_ids` 去重后不一致 → flash 中止（防越权 IDOR）。
6. **陈旧检测**：重新 `snapshot_signature` 与 session 比对，不一致 → flash「数据已变化，请重新生成建议」+ 清 session + 中止。
7. **无状态重算**：`build_suggestion(...)` 得到 SuggestionResult（不用生成时缓存的结果）。
8. **过滤 writable**：跳过已完结、`plan_manual=True` 且未勾选覆盖者。
9. 对每个可回写工单调用 `apply_schedule_plan(order, suggest_start, suggest_end)`（写两日期 + `plan_manual=False`，O-2）。
10. `log_operation(module='production', action='confirm_schedule', ...)` 写审计（含 batch_id 与前后摘要）。
11. `db.session.commit()`；**成功后清 `session['l2_schedule']`**；flash 结果并重定向 `GET schedule`。
- **失败回滚**：任意异常 `db.session.rollback()`、flash 错误、重定向工作台；不写半成品数据。

### 5.2 plan_manual 处理（O-2）
- 回写后一律 `plan_manual=False`，包括显式覆盖人工锁定的工单（语义：L2 确认回写 = 用户接受系统排程，等同自动计划，保留后续 L1 重新倒排能力）。
- 跳过的人工锁定工单保持原值不变；审计摘要记录 `original_manual=True` 与「覆盖人工锁定」动作。

### 5.3 幂等
- 主：确认成功后清 batch → 重复 confirm 无 batch 可写。
- 辅：审计按 `batch_id` 记录，必要时按 batch_id 去重，防并发双提交重复留痕。

### 5.4 审计摘要格式
```
L2排程回写 批次=a1b2c3d4 工单数=3 成功=2 跳过人工锁定=1 覆盖人工=1 明细=[
 WO001:2026-11-18~2026-11-25→2026-11-20~2026-11-27;
 WO002:(人工锁定未回写,original_manual=True);
 WO003:→2026-11-21~2026-11-28(覆盖人工,original_manual=True)
]
```
- `log_operation` 参数：`module='production'`, `action='confirm_schedule'`, `target_type='work_order'`, `target_id=None`, `summary=上述文本`；不 commit（随事务提交），沿用 `system.log.view` 可查。

---

## 6. 路由与接口清单

### 6.1 路由表（均在 `app/routes/production.py`，蓝图前缀 `/production`）

| 方法 | URL | 函数名 | 装饰器 | 参数 | 响应 |
|---|---|---|---|---|---|
| GET | `/schedule` | `schedule` | `@login_required` `@permission_required('production.schedule')` | query: `status`/`keyword`（可选筛选） | 渲染 `schedule.html`；有 batch 则带重算的 `suggestion` |
| POST | `/schedule/generate` | `schedule_generate` | 同上 | `selected_ids`（多选）、`start_date` | 写 session + flash「已生成排程建议，批次 XXXX」+ 重定向 GET |
| POST | `/schedule/adjust` | `schedule_adjust` | 同上 | `step_id`、`target_date` | 更新 `adjustments` + flash + 重定向 GET |
| POST | `/schedule/reset` | `schedule_reset` | 同上 | 无 | 清 `adjustments`（O-3）+ flash「已重置为原始建议」+ 重定向 GET |
| POST | `/schedule/confirm` | `schedule_confirm` | 同上 | 隐含 session 参数、`confirm_override`（可选） | 事务回写 + flash 结果 + 重定向 GET |

- **CSRF**：全部 POST 由全局 `CSRFProtect` 覆盖；模板表单必须含 `<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">`（项目已有此用法）。
- **表单**：轻量直接用 `request.form` 读取 + 手动校验（对齐 L1 `order_plan_recalculate` 风格），不新增 WTForms 类。

### 6.2 参数校验与中止口径
- `selected_ids` 为空 → flash「请至少选择一个工单」中止；每个 id 必须属于 `base_order_query()` 集合，否则中止。
- `start_date` 非法格式 → flash「起点日格式无效」；非工作日在 generate 时锚定到下一工作日并存入 session。
- `adjust`：`step_id` 必须属于当前 batch 的 `order_ids` 且是有效工序；`target_date` 必须是工作日且 `>= start_date`，否则 flash 明确原因并中止（非工作日调整、早于起点日均拒绝）。
- 所有失败「中止当前动作 + flash 明确原因」，不静默降级、不写半成品。

### 6.3 flash 文案口径（中文为默认，静态文案走 t()，见第 8 节）
- 「已生成排程建议，批次 XXXX」
- 「建议已过期，请重新生成」
- 「数据已变化，请重新生成建议」
- 「已重置为原始建议」（UI 明示手工调整仅本次会话有效）
- 「工序日期必须是工作日」/「目标日期不能早于排程起点」
- 「该工单人工锁定，未回写；勾选覆盖后可强制回写」
- 「回写完成：成功 N 单，跳过 M 单（人工锁定），覆盖 K 单」

---

## 7. 权限 / 菜单 / 种子增量与迁移结论

### 7.1 同步点（新增 `production.schedule`，中文名「生产排程」）

| 文件 | 改动 |
|---|---|
| `app/utils/permissions.py` | `PERMISSION_REGISTRY['生产管理']` 增 `'production.schedule': '生产排程'`；`ALL_PERMISSION_CODES` 自动纳入 → superadmin 由 `get_user_permission_codes` 自动放行 |
| `scripts/seed.py` | `BUILTIN_ROLES` 中 `leader`、`producer`（计划员角色）权限列表增 `'production.schedule'`；`seed_permissions()` 自动同步新权限行到 `Permission` 表 |
| `app/utils/menu.py` | 「生产管理」`children` 中「生产工单」之后、「进度看板」之前插入 `{'name':'产能排程','endpoint':'production.schedule','permission':'production.schedule'}` |
| `app/services/i18n_service.py` / `app/services/i18n_entries_ui.py` | 补「产能排程」及第 8 节文案的 `en/ja/ko` 词条 |

- 新路由一律 `@permission_required('production.schedule')`；工单访问一律 `base_order_query()`，superadmin 豁免，跨部门 404/403（O-5、FR-9.3）。

### 7.2 是否需要新迁移——**明确结论：不需要**

依据：
1. O-1 已定不新增字段/表/迁移；两日期字段 `plan_start_date`/`plan_end_date` 由 L1 迁移 `f6a7b8c9d0e1` 提供，本期直接复用。
2. `production.schedule` 是 `Permission` 表的**数据行**，不是 schema 变更。项目权限点同步机制本就是 `scripts/seed.py::seed_permissions()`（从 `PERMISSION_REGISTRY` 幂等同步：存在则更新 name/module，不存在则新增），**从不靠 Alembic 迁移**。
3. head 保持 `c4d5e6f7a8b9`；不新建 `migrations/versions/*`。
4. 运维步骤（非迁移）：部署/CI 已有 `python scripts/seed.py` 步骤则新权限行自动生效；否则需手动执行一次以插入 `production.schedule` 行并更新角色矩阵。superadmin 不受影响（代码硬编码放行），但普通角色需 seed 后才可见菜单。

---

## 8. 国际化接入点

### 8.1 机制
- 模板内静态中文由 `I18nEnvironment`（编译期 `t('中文')`）+ 运行时 `app.utils.i18n_context.t()` 翻译；默认 `zh` 原样输出。
- 菜单名来自 Python 注册表，`localize_menu()` 集中 `t()` 翻译，需词条表有对应项。
- Python 侧 flash 文案若需多语，显式 `from app.utils.i18n_context import t` 后用 `flash(t('...'), ...)`；词条缺项时 `t()` 返回原文，保证默认中文与既有测试不变。

### 8.2 新增静态文案清单与落点
- 菜单/按钮/表头/标签：产能排程、生成建议、重新生成建议、重置建议、调整日期、确认回写、覆盖人工锁定、工单号、产品、数量、优先级、交期、建议开工日、建议完工日、占用工时、预警标签、超载、预计超期、人工锁定、无有效工序工时未排程、L1 标签（已超期/开工预警）与 L2 标签（预计超期/产能超载）。
- 落点：`schedule.html` 内中文（编译期自动 t()）+ `app/services/i18n_service.py::BUILTIN_ENTRIES` 与 `app/services/i18n_entries_ui.py::UI_ENTRIES` 补 `en/ja/ko` 三语词条；菜单名「产能排程」务必入词条表。
- **不翻译边界**：工单号、产品/工序名、数量、日期等业务数据一律原样输出。

---

## 9. 文件清单（逐文件改动）

| 文件 | 改动类型 | 要点 |
|---|---|---|
| `app/services/scheduling_service.py` | 修改 | 追加 §2.3 六个 L2 函数，不改 L1 七函数 |
| `app/utils/time_utils.py` | 修改（可选） | 新增 `next_workday_incl`（对称于 `prev_workday_incl`） |
| `app/routes/production.py` | 修改 | import L2 函数；新增 §6.1 五个路由 + `writable`/回写编排；候选工单查询（未完结 + 有效工序） |
| `app/templates/production/schedule.html` | **新建** | 工作台 + 甘特 + 列表 + 调整弹窗 + 确认表单 + 双标签 |
| `app/utils/permissions.py` | 修改 | 注册 `production.schedule` |
| `app/utils/menu.py` | 修改 | 插入「产能排程」菜单 |
| `scripts/seed.py` | 修改 | `BUILTIN_ROLES` 增 `production.schedule`（`seed_permissions` 自动同步权限行） |
| `app/services/i18n_service.py`、`app/services/i18n_entries_ui.py` | 修改 | 补 §8.2 三语词条 |
| `tests/test_l2_scheduling.py` | **新建** | §10 测试用例 |
| `docs/ARCHITECTURE-L2-Scheduling.md` | **新建** | 本文 |

> **不改**：`app/models/production.py`（无字段变更）、`config.py`（复用 `DAILY_CAPACITY_HOURS`）、任何 `migrations/versions/*`、README、既有文档。

---

## 10. 测试方案

### 10.1 纯函数单测（`tests/test_l2_scheduling.py`，零 app context，注入 `today`/`capacity`）
| # | 用例 | 断言要点 |
|---|---|---|
| 1-3 | 排序键：priority 三级 / due_date 升序空置后 / 同键 id 决胜 | key 元组顺序正确、稳定 |
| 4 | 单工序工时 | `standard_hours × quantity`，孤立/软删/0 工时按 0 |
| 5-6 | 跨周末填充：周五排满顺延周一；起点日周末锚定 | 起止日为工作日 |
| 7-8 | 产能累加：同一天多工序累加 ≤ capacity；跨天续排 | `day_load` 不超 capacity |
| 9 | 超载顺延：单工序工时 > capacity 跨多天且不标超载 | `overload_days` 空 |
| 10 | 无有效工序工单 | 标注不排程，不伪造日期 |
| 11-12 | 预计超期：suggest_end > due_date；无交期不判 | `is_expected_late` |
| 13 | 交期落周末 | 竖线原值、正排跳周末 |
| 14-15 | 人工调整重算：钉到已排满日 → 超载日标记 + 后续工序顺延 | `overloaded`/`overload_days` |
| 16 | 重置/重新生成丢弃调整 | 输出回到原始正排 |
| 17 | 幂等 | 相同输入两次输出逐字段相等 |
| 18 | capacity<=0 | 抛 `ValueError` |
| 19-20 | snapshot_signature：改字段签名变、重复算一致；字段变化类型覆盖 | 16 位 hex |
| 21 | `apply_schedule_plan` | 写两日期且 `plan_manual=False`，不 commit |

### 10.2 Web 集成测试（client/login/get_csrf 夹具）
| # | 用例 | 断言要点 |
|---|---|---|
| 1 | 无 `production.schedule` 访问/生成/回写 | 403 |
| 2 | superadmin 全流程 | 200 |
| 3 | 数据权限：跨部门 id 不可选/不可回写 | 数量不符中止、无写入 |
| 4 | 生成建议不改工单字段 | plan dates 不变 |
| 5 | 确认回写写两日期 + `plan_manual=False` | 值等于建议 |
| 6 | `plan_manual=True` 默认跳过 | 日期不变、标注人工锁定 |
| 7 | 显式覆盖人工锁定 + 二次确认 + 审计 | 回写且 `original_manual=True` 入审计 |
| 8 | 陈旧检测：签名不匹配 | 中止 + 提示重新生成 |
| 9 | 重复确认幂等 | 无重复写/无重复审计 |
| 10 | 30 分钟过期 | 提示重新生成 |
| 11 | 菜单出现「产能排程」、位置正确 | `get_current_menu` 断言 |
| 12 | 审计含 batch_id 与前后摘要 | `system.log.view` 可查 |
| 13 | 国际化：zh/en/ja/ko 静态文案正确、业务数据不翻译 | 模板输出 |
| 14 | CSRF 缺失 POST | 400 |
| 15 | flash 文案口径 | 各失败场景文案精确 |

### 10.3 用例数量预估
- 纯函数约 **21**，Web 集成约 **15**，权限/种子一致性约 **3**，合计新增约 **39** 个用例。
- 回归：全量 pytest 不回归（基线 720 passed）。

---

## 11. 风险与取舍

| 决策 | 采纳 | 理由 | 被否决方案及代价 |
|---|---|---|---|
| O-1 | 建议态不落库 | 守轻量边界、避免为建议态引入持久化复杂度 | 方案 A（工序计划字段+迁移）：多字段/迁移/历史回溯成本，超出本期边界 |
| O-2 | 回写后 `plan_manual=False` | 等同「用户接受自动计划」，保留 L1 再倒排能力 | 置 `True` 永久锁定需额外解锁 UI；新增 `plan_source` 字段需迁移 |
| O-3 | 调整仅会话内 | 语义清晰、实现简单、UI 明示即可 | 跨会话保留调整需持久化建议态，退回 O-1 方案 A 的复杂度 |
| O-4 | session 小参数 + 无状态重算 | 不持久化建议、天然幂等；配签名做陈旧检测 | 整份建议塞 session：4000 行必爆 4KB cookie → session 丢失 |
| O-5 | 统一 `production.schedule` | 查看/回写同权限，最小授权面 | 放宽 `production.view`：查看权限用户可见排程但无法操作，语义割裂 |
| O-6 | 自动不超载 + 人工超载预警 | 产能口径可信；人工调整仍能落地并标红 | 允许自动超载：产能池失真、预警泛滥 |
| 钉住工序整道压目标日 | 首日无视上限累加 | 超载语义直观、易测、调整必生效 | 首日软上限跨天续排：超载量难解释、测试复杂 |

### 其他风险
- **写库入口混淆**：L2 误调 L1 `apply_plan` 会把正排日期覆盖成倒排日期 → 必须用 `apply_schedule_plan`（已在 §2.3、§5.1 强调，为「最容易踩的坑」之一）。
- **NULL/浮点**：所有日期比较前判空；产能容差 `1e-6`，避免 `None < date` 与浮点误判超载。
- **时区**：一律 `time_utils.today()`（Asia/Shanghai, naive），禁 `datetime.utcnow()`；`Date` 无时区问题。
- **日历简化**：无节假日表，长假高估产能，属已知简化（与 L1 一致）。
- **工时口径**：`standard_hours` 视作「单件单工序小时」，上线前需与现场数据口径统一。

---

## 12. 实现任务分解（给工程师，按依赖排序）

| Task | 名称 | 涉及文件（≥3） | 依赖 | 优先级 |
|---|---|---|---|---|
| T01 | 项目基础设施与权限骨架 | `app/utils/permissions.py`、`scripts/seed.py`、`app/utils/menu.py`、`app/services/i18n_service.py`、`app/services/i18n_entries_ui.py`、`app/utils/time_utils.py` | — | P0 |
| T02 | L2 纯函数服务层 | `app/services/scheduling_service.py`、`app/utils/time_utils.py`、`tests/test_l2_scheduling.py` | T01 | P0 |
| T03 | 路由与 session 暂存 | `app/routes/production.py`（5 路由）、`app/services/scheduling_service.py`（apply/signature）、session 结构 | T02 | P0 |
| T04 | 模板与甘特展示 | `app/templates/production/schedule.html`、`app/static/app.css`（甘特样式）、`app/routes/production.py`（传参） | T03 | P0 |
| T05 | 测试/国际化/审计收口 | `tests/test_l2_scheduling.py`、`app/services/i18n_*.py`、`app/routes/production.py`（审计文案 t()）、全量回归 | T02-T04 | P0 |

- 依赖尽量收敛到 T01，T02/T03/T04 可并行推进（T03/T04 共享 SuggestionResult 契约，先冻结 §4.1 字段）。

---

## 13. 决策速查表

| 决策点 | 结论 | 一句话理由 |
|---|---|---|
| 工序日期落库 | 否（O-1 方案 B） | 建议态不值得引入持久化复杂度 |
| 回写 plan_manual | 置 False（O-2） | 接受系统排程等同自动计划，保留 L1 再排能力 |
| 手工调整生命周期 | 仅会话内（O-3） | 「重新生成/重置」即丢弃，UI 明示 |
| 建议暂存 | session 小参数 + 无状态重算（O-4） | 幂等、不落库；签名防陈旧；4KB 靠上限+守卫兜底 |
| 排程权限 | 统一 `production.schedule`（O-5） | 查看/回写同权限，最小授权面 |
| 超载口径 | 自动顺延、人工超载预警（O-6） | 产能池可信且人工调整仍能落地 |
| 新迁移 | **不需要** | 无 schema 变更；权限点由 seed 幂等同步，head 保持 `c4d5e6f7a8b9` |
| 写库入口 | 新增 `apply_schedule_plan`，不复用 L1 `apply_plan` | 后者是倒排语义，会覆盖正排建议日期 |
| 排序键 | priority→due_date(空后)→id | 全序、稳定、幂等，接入 L1 的 priority |
| session 上限 | 3800B 硬阈值 + 100 工单/40 调整 | 满配 200 工单逼近 4KB，须守卫与分批 |
