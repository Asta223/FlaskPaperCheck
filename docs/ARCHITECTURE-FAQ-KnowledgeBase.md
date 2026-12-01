# 系统架构设计：内嵌 FAQ 知识库 / 智能客服

| 项 | 内容 |
|---|---|
| 文档类型 | 增量功能架构设计 + 任务分解（工程师实施依据） |
| 需求基线 | `docs/PRD-FAQ-KnowledgeBase.md`（194 行） |
| Project | `faq_knowledge_base`（挂接现有 Flask 工厂管理系统） |
| 架构师 | 高见远 |
| 技术栈 | Flask 2.2.5 + Jinja2 + SQLAlchemy 2.0 + 本地 vendor Bootstrap 5.3.0 + 原生 JS |
| 硬约束 | **零新增依赖、不联网、不引入 LLM / 分词库 / 向量库；`requirements.txt`、`app/static/vendor/`、`docs/COMPLIANCE.md` 全部零改动** |
| 交付物 | 本文（含类图、两张时序图、任务分解、跨文件约定） |

---

## 0. 探查事实基线与 PRD 用语澄清

设计前逐条核对源码，以下事实**覆盖** PRD 中的若干口语化表述，工程师按本节口径实现：

| # | 探查项 | 源码事实（权威） | 对设计的修正 |
|---|---|---|---|
| 1 | `SoftDeleteMixin` | `app/models/mixins.py`：仅提供 `is_deleted` 列 + `soft_delete()` / `restore()` 两个方法；**没有 `mark_deleted()` 方法** | `mark_deleted()` 实际在 `app/services/soft_delete_service.py`（签名见 §9）。PRD"继承 SoftDeleteMixin 获得 mark_deleted()"应理解为：模型继承 mixin 拿字段，删除时调用独立服务函数 `mark_deleted()` |
| 2 | `MODULE_LABELS` | 位于 **`app/models/system.py` 的 `OperationLog.MODULE_LABELS`**（第 27–39 行），不存在 `app/models/operation_log.py` | 修改目标文件更正为 `app/models/system.py` |
| 3 | 删除/恢复/清除服务 | `soft_delete_service.py`：`mark_deleted / restore_record / purge_record`，三者均写 `OperationLog` 并 `commit()` | 单条/批量删除 handler 一律调 `mark_deleted(obj, module='help', target_type='help_faq', ...)`，禁止自行置 `is_deleted` 后裸 commit |
| 4 | 批量删除 | `app/services/bulk_delete_service.py`：`register_bulk_delete(target_type, permission=None, label=None)` 注册 `handler(obj_id)->(ok,msg)`；统一 POST 入口 `system.bulk_delete`（`target_type` + `ids[]` + `return_to`） | **`bulk_delete_service.py` 本身零改动**；仅在 `app/routes/help.py` 用装饰器注册 handler。批量提示文本由 `system.bulk_delete` 统一输出"成功 N 条 / 失败 M 条" |
| 5 | 回收站 | `app/routes/system.py` 的 `RECYCLE_REGISTRY = {type_key: (model, label, module, target_type, unique_fields)}`，键序即下拉序；`recycle_restore()` 仅对库存类单据有特殊入账分支，其余走通用 `restore_record()` | FAQ 无库存副作用 → 只需在注册表增一行 + `_describe()` 增一个分支，恢复走通用分支，**不碰任何入账逻辑** |
| 6 | 权限 | `PERMISSION_REGISTRY` 唯一声明处；`ALL_PERMISSION_CODES` 由注册表推导；`@permission_required(*codes)` 任一命中放行；superadmin 经 `get_user_permission_codes()` 返回全集实现硬放行；缓存 key `_perm_codes_<user.id>`（flask.g） | 新增 '帮助中心' 分组两个权限点即可；superadmin 自动获得 view+manage，无需显式授权 |
| 7 | 菜单 | `MENU_REGISTRY` + context_processor（`app/__init__.py`）注入 `current_menu`；`_endpoint_available()` 防 `url_for` 断链；排序口径"工作台→站内聊天→业务→系统管理" | 帮助中心做成**带 children 的分组**，插在"站内聊天"之后（理由见 §5.3） |
| 8 | 分页 | `app/utils/pagination.py`：`paginate_latest(query, model, *extra, ...)`、`paginate_items(items)`；宏 `render_pagination(p, endpoint, ...)` 在 `_macros.html` | 管理列表用 `paginate_latest`；回收站列表已由 `paginate_items` 统一，无需改 |
| 9 | 迁移链 | 当前 head = **`9c0d1e2f3a4b`**（user_avatar）。**`a1b2c3d4e5f6` 已被 `a1b2c3d4e5f6_p1_increment.py` 占用！** | 新 revision id 建议 **`a2b3c4d5e6f7`**（已 grep 确认全库未占用），`down_revision='9c0d1e2f3a4b'` |
| 10 | 测试文案坑 | `tests/test_ui_action_labels.py` 正则 `搜索\|筛选` 扫描 `app/templates/**/*.html` **全文（含 JS 注释）**；统一用"查询" | 新增/修改模板（含 base.html 悬浮面板 JS 注释）**严禁出现"搜索""筛选"字样**；用"查询""提问" |
| 11 | CSRF | 全局 `CSRFProtect`；FlaskForm `hidden_tag()` 自动带 token；批量宏 `_bulk_delete.html` 内置 hidden csrf_token；`chat.py` 的 POST JSON 接口用 `@csrf.exempt`；GET 接口（`api_unread`/`api_messages`）无豁免 | 本次**不新增任何 `@csrf.exempt`**：悬浮面板两个 API 均设计为 GET（见 §5.2） |
| 12 | 时间 | `app/utils/time_utils.now()`（Asia/Shanghai naive）；模型默认值 `default=now` / `onupdate=now` | `created_at` / `updated_at` 由模型默认值提供，种子脚本不写死时间 |
| 13 | 测试基线 | `tests/conftest.py`：`client` / `login` / `get_csrf` / `app_ctx`；函数级 `drop_all→create_all→seed_*`；内存 SQLite + StaticPool；当前 **586 passed** | conftest **不改**；FAQ 测试数据在新增测试文件内自建或调用 `seed_faq_items()`，不污染既有基线 |
| 14 | 蓝图注册 | `app/__init__.py` 集中 `from app.routes import ...` + `app.register_blueprint(...)`；模型经 `from app import models` 让 Alembic 发现 | **必须修改 `app/__init__.py` 注册 `help.bp`**，否则菜单 `_endpoint_available()` 判假、页面 404 |

---

# Part A：系统设计

## 1. 实现方案总览

### 1.1 分层与融合方式

本功能以**一个新增 `help` 蓝图**为主干，纵向切分六层，横向只改 7 处"注册表/注入点"，完全复用现有基础设施：

```
┌──────────────────────────────────────────────────────────────────┐
│ 表现层  templates/help/index.html · admin_list.html · _faq_card.html│
│         templates/base.html（悬浮入口，仅已登录分支）                │
├──────────────────────────────────────────────────────────────────┤
│ 路由层  routes/help.py（bp='help', url_prefix='/help'）             │
│         @login_required + @permission_required(view / manage)       │
├──────────────────────────────────────────────────────────────────┤
│ 表单层  forms/help.py（FaqItemForm / 提问走 GET 无 CSRF）            │
├──────────────────────────────────────────────────────────────────┤
│ 服务层  services/faq_search_service.py（纯函数，duck typing）        │
│         services/soft_delete_service.mark_deleted（复用不改）       │
│         services/bulk_delete_service.register_bulk_delete（复用不改）│
├──────────────────────────────────────────────────────────────────┤
│ 模型层  models/help.py：FaqItem(SoftDeleteMixin, db.Model)          │
│         models/__init__.py re-export（新增 1 行）                   │
├──────────────────────────────────────────────────────────────────┤
│ 全局接入点（既有文件局部修改）                                       │
│   app/__init__.py        注册 help.bp                              │
│   utils/permissions.py   PERMISSION_REGISTRY += '帮助中心'           │
│   utils/menu.py          MENU_REGISTRY += '帮助中心'分组              │
│   models/system.py       MODULE_LABELS += 'help'                    │
│   routes/system.py       RECYCLE_REGISTRY += help_faq + _describe    │
│   scripts/seed.py        BUILTIN_ROLES 各非超管角色 += help.faq.view  │
├──────────────────────────────────────────────────────────────────┤
│ 数据/脚本  migrations/versions/a2b3c4d5e6f7_faq_items.py            │
│            scripts/seed_faq.py（28 条，幂等）                        │
│            README.md（工程师阶段同步）                              │
└──────────────────────────────────────────────────────────────────┘
```

### 1.2 核心难点与对策

| 难点 | 对策 |
|---|---|
| 中文检索无分词库可用 | 标准库 `unicodedata` 归一化 + 字 bigram + 英文/数字整词；结果确定、可单测、零依赖（§2.2） |
| 检索服务既要能单测又要能 Web 用 | 服务层纯函数 + duck typing，不 import 任何 `app.models`（照抄 `scheduling_service.py` 风格）；路由层负责查库并把 ORM 对象列表传入（§4.2） |
| 悬浮面板提问不想引 CSRF 豁免 | 两个 API 设计为 **GET**（只读检索，无副作用），`CSRFProtect` 天然不拦截；与 `chat.api_unread` 惯例一致（§5.2） |
| FAQ 纳入回收站但无库存副作用 | 仅登记 `RECYCLE_REGISTRY`，恢复走通用 `restore_record()` 分支，不新增任何 service 特殊逻辑（§5.4） |
| 迁移须兼容 MySQL 5.5 | `question String(255)` **不加索引**（utf8mb4 下 1020B > 767B 限制）；仅 `category(32)` / `is_active` / `created_at` 建普通索引；本表**无任何外键**，规避复合唯一索引被外键借用的坑（§9.6） |

---

## 2. 框架选型与理由

### 2.1 复用既有栈（不引入任何新东西）

| 组件 | 选择 | 理由 |
|---|---|---|
| Web | Flask 蓝图 `help` | 与 18 个既有蓝图同级；应用工厂集中注册，菜单 `_endpoint_available()` 自动生效 |
| 模板 | Jinja2 + `base.html` 继承 + `_macros.html` / `_bulk_delete.html` | 分页、空状态、页头、批量表单宏已成熟，直接复用 |
| UI | 本地 vendor Bootstrap 5.3.0 + Bootstrap Icons（`bi-question-circle`） | 顶栏/图标口径一致；无 CDN、无新字体请求（COMPLIANCE §4.3） |
| 表单 | `FlaskForm` + WTForms | `hidden_tag()` 自带 CSRF；管理端表单沿用弹窗录入惯例 |
| 权限/菜单 | 既有注册表 | 一处声明，四处生效（菜单/角色矩阵/种子/装饰器） |
| 数据库 | SQLAlchemy ORM + Alembic | 新表 1 张，单线迁移接当前 head |

### 2.2 检索为何用标准库 bigram 而非分词库

`docs/COMPLIANCE.md` 明确记载：`jieba`/`nltk`/`gensim` 等 43 个包已作为合规清理项卸载，且约定"新增依赖前必须过审""禁止大模型 SDK 入列""前端保持本地托管"。项目内网离线部署。因此：

- **不引入** jieba / nltk / 向量库 / LLM / 任何 embedding；
- 采用 `unicodedata`（NFKC）+ `re`（`[a-z0-9]+` 整词）+ 相邻 2 字 bigram + 小停用词集，即可覆盖"问法相近即命中"；
- 算法结果**确定、可复现、可单测**，天然满足 P0-03 验收①⑤⑥与 G3 零依赖要求。

---

## 3. 文件清单

### 3.1 新增文件（13 个）

| 路径 | 职责 | 关键内容 |
|---|---|---|
| `app/models/help.py` | FAQ 数据模型 | `FaqItem(SoftDeleteMixin, db.Model)`，表 `faq_items`；字段见 §4.1；`to_dict()` 供 API 序列化；`keywords_list` 属性 |
| `app/routes/help.py` | help 蓝图全部路由 | `bp = Blueprint('help', __name__, url_prefix='/help')`；用户页 + 2 个 GET API + 管理 CRUD + 删除 handler；路由表见 §4.4 |
| `app/forms/help.py` | 表单 | `FaqItemForm`（question/answer/category/keywords/sort_weight/is_active）；提问走 GET，不建 FlaskForm |
| `app/services/faq_search_service.py` | 检索核心（纯函数） | `normalize / tokenize / coverage / score_item / search / get_hot / FALLBACK_TEXT` + 进程内 token 缓存；完整口径见 §4.2、§9.2 |
| `app/templates/help/index.html` | 帮助中心页 | 大提问框（GET 提交）+ 左侧热门 Top-8/分类导航 + 右侧主答案卡片/相关推荐 + 兜底区 |
| `app/templates/help/admin_list.html` | FAQ 管理列表 | 分类/状态查询表单 + `bulk_form_start('help_faq')` + 表格 + 居中 Modal 录入（`data-form-modal="faq"`） + `render_pagination` |
| `app/templates/help/_faq_card.html` | 答案卡片片段 | 问题/分类徽章/正文（保留换行）/相似度百分比/命中理由；被 index 与 API 渲染共用视觉口径 |
| `app/templates/help/_help_float.html` | 悬浮面板片段 | 从 `base.html` 抽出，便于维护；含按钮、面板、原生 JS（GET AJAX） |
| `scripts/seed_faq.py` | FAQ 种子 | 28 条 `FAQ_ITEMS`；`seed_faq_items()` 按 question 幂等、不覆盖编辑；`__main__` 入口用 `create_app()` |
| `migrations/versions/a2b3c4d5e6f7_faq_items.py` | 建表迁移 | `down_revision='9c0d1e2f3a4b'`；up 建表/索引，down 删表；MySQL 5.5 兼容 |
| `tests/test_faq_search.py` | 检索纯函数单测 | bigram/停用词/权重/精确加成取最大/阈值/排序/matched/top_n/兜底 |
| `tests/test_faq_web.py` | Web 集成测试 | 权限 403/菜单可见/检索页/GET API/软删不可见/回收站恢复/批量删除/种子幂等 |
| `docs/ARCHITECTURE-FAQ-KnowledgeBase.md` | 本文 | 设计基线（本文件） |

### 3.2 修改文件（9 个）

| 路径 | 改动点 | 注意事项 |
|---|---|---|
| `app/__init__.py` | import 行加 `help`；`register_blueprint(help.bp)` | 不注册则菜单自动隐藏、页面 404 |
| `app/models/__init__.py` | re-export `FaqItem` + 加入 `__all__` | Alembic 自动发现依赖 `from app import models` |
| `app/utils/permissions.py` | `PERMISSION_REGISTRY` 末尾加 `'帮助中心'` 分组（view/manage） | `ALL_PERMISSION_CODES` 自动推导，勿手改 |
| `app/utils/menu.py` | `MENU_REGISTRY` 在"站内聊天"后插帮助中心分组；同步顶部排序注释 | 子项按 `permission` 过滤，staff 仅见咨询问答 |
| `app/models/system.py` | `OperationLog.MODULE_LABELS` 加 `'help': '帮助中心'` | 操作日志页中文名依赖此映射 |
| `app/routes/system.py` | `RECYCLE_REGISTRY` 加 `'help_faq'` 项 + `_describe()` 加分支 + import `FaqItem` | 唯一字段传 `('question',)`；恢复走通用分支，勿加入账逻辑 |
| `app/templates/base.html` | 已登录分支 `</nav>` 之后 include `_help_float.html` | **注释/文案禁现"搜索/筛选"**；面板层级不遮挡分页与 Modal |
| `scripts/seed.py` | `BUILTIN_ROLES` 中 9 个非 superadmin 角色 perm_codes 各加 `'help.faq.view'` | superadmin 已是 `sorted(ALL_PERMISSION_CODES)` 自动含 view+manage；改完核对 `test_rbac.py` 断言 |
| `README.md` | 功能清单/菜单/权限点表/帮助中心与悬浮入口/维护步骤/种子用法/测试数/"零新增依赖、无外网 LLM" | 工程师阶段执行，架构阶段**不动** |

### 3.3 明确零改动

`requirements.txt`、`docs/COMPLIANCE.md`、`app/static/vendor/**`、`app/services/bulk_delete_service.py`、`app/services/soft_delete_service.py`、`tests/conftest.py`、`scripts/seed.py` 的**函数体**（仅改 `BUILTIN_ROLES` 数据）、所有既有业务蓝图。

---

## 4. 数据结构与接口

### 4.1 类图（模型 + 表单 + 服务 + 蓝图）

```mermaid
classDiagram
    class SoftDeleteMixin {
        +Boolean is_deleted
        +soft_delete() SoftDeleteMixin
        +restore() SoftDeleteMixin
    }
    class FaqItem {
        +Integer id
        +String question
        +Text answer
        +String category
        +String keywords
        +Integer sort_weight
        +Boolean is_active
        +DateTime created_at
        +DateTime updated_at
        +Boolean is_deleted
        +to_dict() dict
        +keywords_list() list
    }
    class FaqItemForm {
        +StringField question
        +TextAreaField answer
        +StringField category
        +StringField keywords
        +IntegerField sort_weight
        +BooleanField is_active
        +validate_on_submit() bool
    }
    class FaqSearchService {
        +float MIN_SCORE
        +dict FIELD_WEIGHTS
        +set STOPWORDS
        +str FALLBACK_TEXT
        +normalize(text) str
        +tokenize(text) list
        +coverage(q_tokens, f_tokens) float
        +score_item(query, q_tokens, item) dict
        +search(query, items, top_n) list
        +get_hot(items, limit) list
        +cached_tokens(item) tuple
    }
    class HelpBlueprint {
        +index()
        +api_ask()
        +api_hot()
        +admin_list()
        +admin_new()
        +admin_edit()
        +admin_toggle()
        +admin_delete()
        +_delete_faq(faq_id) tuple
    }
    class SoftDeleteService {
        +mark_deleted(obj, module, target_type, label, summary)
        +restore_record(obj, module, target_type, label, summary)
    }
    class BulkDeleteService {
        +register_bulk_delete(target_type, permission, label)
        +run_bulk_delete(target_type, ids) BulkDeleteResult
    }
    SoftDeleteMixin <|-- FaqItem
    FaqItemForm ..> FaqItem : 录入/校验
    HelpBlueprint ..> FaqItemForm : 使用
    HelpBlueprint ..> FaqSearchService : search/get_hot
    HelpBlueprint ..> SoftDeleteService : mark_deleted
    HelpBlueprint ..> BulkDeleteService : register handler
    FaqSearchService ..> FaqItem : duck typing 只读属性
```

**`FaqItem` 字段口径**（`app/models/help.py`）：

| 字段 | 类型 | 约束/默认 | 说明 |
|---|---|---|---|
| `id` | Integer PK | — | 排序末位键（稳定可测） |
| `question` | String(255) | nullable=False | 应用层和 seed 按此幂等；**不加 DB unique**（见 §9.6） |
| `answer` | Text | nullable=False | 纯文本 + 换行；模版用 `white-space: pre-wrap` 渲染，不用 `|safe` |
| `category` | String(32) | nullable=False, default='通用', index=True | 空值归"通用"；datalist 候选来自 distinct |
| `keywords` | String(500) | nullable=False, default='' | `、` / `,` 分隔 |
| `sort_weight` | Integer | nullable=False, default=50 | 0~100；**只作同分排序与热门权重，不参与 score** |
| `is_active` | Boolean | nullable=False, default=True, index=True | 停用条目不进入检索与下拉 |
| `created_at` / `updated_at` | DateTime | `default=now` / `default=now, onupdate=now` | mixin 只给 `is_deleted`，时间字段须自声明 |
| `is_deleted` | Boolean | mixin 提供，index=True | Session 级全局过滤，回收站用 `include_deleted=True` 绕过 |

> `to_dict()` 返回 `{'id','question','answer','category','score','matched'}` 中 API 需要的子集（score/matched 由服务层注入，模型方法只出基础字段）。

### 4.2 检索服务接口（纯函数，duck typing）

照抄 `app/services/scheduling_service.py`：全部为模块级函数、显式传参、不 import `app.models`、用 `getattr` 读 `item.question/keywords/answer/sort_weight/id/updated_at`，零 app context 即可单测。

| 函数 | 签名 | 职责 |
|---|---|---|
| `normalize` | `normalize(s: str) -> str` | NFKC → lower → 去标点与空白 |
| `tokenize` | `tokenize(s: str) -> list[str]` | bigram + `[a-z0-9]+` 整词 + 停用词过滤，**按出现顺序去重** |
| `coverage` | `coverage(qt: list, ft: list) -> float` | `len(set(qt)&set(ft))/len(qt)`；`qt` 空返回 0.0 |
| `score_item` | `score_item(query: str, qt: list, item) -> dict` | 返回 `{id,question,answer,category,score,matched,sort_weight}`（score 为 `round(...,4)`） |
| `search` | `search(query: str, items, top_n: int = 5) -> list[dict]` | 主入口：过滤 `is_active`、`score>=0.12` → 排序 → 截断 `top_n`（上限 10）；无命中返回 `[]` |
| `get_hot` | `get_hot(items, limit: int = 8) -> list[dict]` | 按 `sort_weight DESC → id ASC` 取前 N（P0 不含 hit_count，列 P1-02） |
| `cached_tokens` | `cached_tokens(item) -> tuple` | 进程内缓存 `(q_tokens, k_tokens, a_tokens)`，key = `(item.id, item.updated_at)` |

**算法口径（严格照 PRD §3.2，逐条落到单测）**：

| 环节 | 实现 |
|---|---|
| 归一化 | `unicodedata.normalize('NFKC', s).lower()`，再 `re.sub(r'[^\w\u4e00-\u9fff]+', '', ...)` 去标点空白 |
| 中文 bigram | 相邻 2 字切片；长度为 1 的中文词条保留单字 |
| 英文/数字 | `re.findall(r'[a-z0-9]+', normalized)` 整体作为 token |
| 停用词 | `{'怎么','如何','什么','请问','一下','可以','是否','这个','那个','我','你','的','了','吗','呢','啊'}`；拆为单字集 `STOP_CHARS`，过滤"两字均在 STOP_CHARS"的 bigram；单字 token 命中 STOP_CHARS 亦过滤 |
| 字段权重 | `question=0.5`、`keywords=0.3`、`answer=0.2` |
| 基础分 | `base = 0.5*cov_q + 0.3*cov_k + 0.2*cov_a` |
| 精确加成 | 归一化整串 `q`：`q in qnorm(question)` → `+0.15`；`q == qnorm(question)` → `+0.30`；`q in qnorm(keywords)` → `+0.10`。**三者取 max，不叠加**；再：`any(kw in q for kw in keywords_list)` → 额外 `+0.10`（仅一次） |
| 最终分 | `score = min(1.0, round(base + bonus, 4))`；`MIN_SCORE = 0.12` |
| 排序 | `(-score, -sort_weight, id)` 稳定排序 |
| 命中理由 | `matched = {'question':[...], 'keywords':[...], 'answer':[...]}`，各字段与问句交集 token 去重、按问句顺序；前端显示"命中：问题「打卡」、关键词「考勤」" |
| 兜底 | `search()` 返回 `[]` 时路由层用 `FALLBACK_TEXT` 固定话术 + 热门问题；不生成、不联网 |

### 4.3 路由表（`app/routes/help.py`）

| Endpoint | URL | 方法 | 权限 | 职责 |
|---|---|---|---|---|
| `help.index` | `/help/` | GET | `@login_required` + `view` | 帮助中心；读 `?q=`，调 `search` 渲染答案/兜底 + 热门 Top-8 + 分类导航 |
| `help.api_ask` | `/help/api/ask` | GET | `@login_required` + `view` | 悬浮面板：`?q=` → `{code,data:{top1,score,matched,question}}`；无命中 `data=None` |
| `help.api_hot` | `/help/api/hot` | GET | `@login_required` + `view` | 悬浮面板：热门 3 条 `{code,data:[{id,question,category}]}` |
| `help.admin_list` | `/help/admin/faqs` | GET | `@login_required` + `manage` | 管理列表：`?category=&is_active=` 查询 + `paginate_latest` |
| `help.admin_new` | `/help/admin/faqs/new` | POST | `manage` | 新增（`FaqItemForm.validate_on_submit` + question 重复校验） |
| `help.admin_edit` | `/help/admin/faqs/<int:faq_id>/edit` | POST | `manage` | 编辑（排除自身的 question 重复校验） |
| `help.admin_toggle` | `/help/admin/faqs/<int:faq_id>/toggle` | POST | `manage` | 启用/停用（仅翻 `is_active`，不写日志） |
| `help.admin_delete` | `/help/admin/faqs/<int:faq_id>/delete` | POST | `manage` | 单条删除，转调 `_delete_faq` |
| `_delete_faq`（handler） | — | — | `@register_bulk_delete('help_faq', permission='help.faq.manage', label='FAQ条目')` | 单条/批量共用：查不到返回 `(False,msg)`；否则 `mark_deleted(...)` 返回 `(True,msg)` |

> 批量删除复用 `system.bulk_delete`：表单 `target_type='help_faq'`，`return_to` 回填管理页 URL；失败原因由统一入口逐条 flash。

### 4.4 菜单结构（`MENU_REGISTRY`）

```python
{
    'name': '帮助中心', 'icon': 'bi-question-circle',
    'children': [
        {'name': '咨询问答', 'endpoint': 'help.index',      'permission': 'help.faq.view'},
        {'name': 'FAQ维护', 'endpoint': 'help.admin_list',  'permission': 'help.faq.manage'},
    ],
},
```

插在"站内聊天"之后：**全体角色**见"咨询问答"（种子已授 view），**仅 superadmin** 见"FAQ维护"（manage 未授予其他角色，superadmin 硬放行）。既满足 PRD P0-06"紧随站内聊天"，又满足 Q2"维护入口放帮助中心分组下按 manage 过滤"。

---

## 5. 程序调用流程

### 5.1 时序图一：帮助中心提问 → 打分 → 答案卡片

```mermaid
sequenceDiagram
    participant U as 用户(已登录)
    participant B as base.html/MENU
    participant R as help.index
    participant P as permissions.has_permission
    participant S as faq_search_service
    participant D as FaqItem.query
    participant T as help/index.html

    U->>B: 点击左侧“帮助中心→咨询问答”
    B->>R: GET /help/
    R->>P: @permission_required('help.faq.view')
    P-->>R: 放行（superadmin 或持 view 角色）
    R->>D: 查询 is_active=True 且未软删的条目
    D-->>R: items（Session 级已排除 is_deleted）
    R->>S: get_hot(items, 8) → 热门问题
    R->>S: search(q, items, top_n=5)
    S->>S: normalize → tokenize → score_item 逐条打分
    S->>S: 过滤 score<0.12 → 排序 → 截断
    S-->>R: results[{id,question,answer,category,score,matched}] 或 []
    alt 有命中
        R->>T: render(results[0]主卡片, results[1:]推荐, 相似度%, 命中理由)
    else 无命中
        R->>T: render(FALLBACK_TEXT, hot=[...])
    end
    T-->>U: 答案卡片 / 兜底话术 + 热门问题
```

### 5.2 时序图二：悬浮面板提问（GET AJAX，无 CSRF 豁免）

```mermaid
sequenceDiagram
    participant U as 任意业务页用户
    participant F as _help_float.html 原生JS
    participant A as help.api_ask (GET)
    participant P as permissions.has_permission
    participant S as faq_search_service
    participant H as help.api_hot (GET)

    U->>F: 点击右下角 bi-question-circle 展开面板
    F->>H: GET /help/api/hot
    H->>P: 校验 help.faq.view
    H-->>F: {code:0, data:[热门3条]}
    F-->>U: 面板渲染热门 3 条 + “打开帮助中心”链接
    U->>F: 输入问题并按 Enter / 点提问
    F->>A: GET /help/api/ask?q=用户问题
    Note over F,A: GET 只读无副作用 → CSRFProtect 不拦截；无需 @csrf.exempt；<br/>权限用 @login_required + @permission_required('help.faq.view')，403 时前端提示登录/无权限
    A->>P: 校验 help.faq.view
    P-->>A: 放行
    A->>S: search(q, items, top_n=1)
    S-->>A: top1 或 []
    alt 命中
        A-->>F: {code:0, data:{top1,score,matched}}
        F-->>U: 面板内 Top-1 摘要 + “查看完整解答”(→/help/?q=)
    else 未命中
        A-->>F: {code:0, data:null}
        F-->>U: 兜底话术 + “打开帮助中心”
    end
```

**取舍说明（为什么不用 POST + CSRF，也不做服务端渲染热门）**：

| 备选 | 结论 | 理由 |
|---|---|---|
| **GET AJAX（采用）** | ✅ | 检索只读无副作用；GET 天然免 CSRF；与 `chat.api_unread`/`api_messages` 惯例一致；面板内就地出答案，满足 P0-05"Top-1 摘要"；不落库（Q6） |
| POST AJAX + `@csrf.exempt` | ❌ | 需额外豁免面，扩大安全边界；`chat.api_read` 的豁免是历史轮询场景，FAQ 无此必要（Q3 不与真人聊天耦合） |
| 表单 POST 跳转帮助中心 | ❌ | 面板内无法就地展示 Top-1，体验退化为跳转；且 POST 表单需 CSRF |
| context_processor 全局注入热门 | ❌ | 会让**每个页面**查 FAQ 表；改由 `api_hot` 展开时按需 GET，改动面更小、不污染全局上下文 |

### 5.3 管理：新增/编辑（Modal 录入）与删除（单条/批量共用 handler）

```mermaid
sequenceDiagram
    participant A as 管理员(superadmin)
    participant L as help.admin_list
    participant F as FaqItemForm(Modal)
    participant R as help.admin_new/edit
    participant H as _delete_faq handler
    participant S as soft_delete_service
    participant O as OperationLog

    A->>L: GET /help/admin/faqs?new=faq （Modal 自动打开）
    L-->>A: 居中 Modal（表单含 csrf_token，datalist 候选分类）
    A->>R: POST 新增/编辑（CSRF 校验）
    R->>R: question 重复校验（排除自身）
    R->>F: validate_on_submit()
    R-->>L: flash 成功/失败 → redirect 列表
    A->>L: 点单条删除 或 勾选后批量删除
    L->>H: 单条 / system.bulk_delete(target_type='help_faq')
    H->>S: mark_deleted(obj, module='help', target_type='help_faq')
    S->>O: log_operation(action='delete') + commit
    H-->>L: (ok,msg) / 批量汇总“成功 N / 失败 M”
    Note over A,O: 回收站 /system/recycle?type=help_faq 可筛选；<br/>restore 走通用 restore_record（action='restore'），FAQ 无库存副作用
```

---

## 6. Anything UNCLEAR（不阻塞开工的默认口径）

| # | 事项 | 默认口径（已按 team-lead 对 Q1~Q6 的裁决锁定） |
|---|---|---|
| 1 | 富文本 | P0 答案**纯文本 + 换行**，模板 `white-space: pre-wrap`，不用 `|safe`，无 XSS 面（Q4） |
| 2 | 兜底深链 | 仅文字提示 + 热门问题，**不链到 `/chat/`**（Q3） |
| 3 | 未命中收集 | P0 **不落库**，列 P1-01（Q6） |
| 4 | 种子执行时机 | `scripts/seed_faq.py` **仅首次手动** `python scripts/seed_faq.py`，按 question 幂等、不覆盖管理员编辑（Q5）；不并入 `conftest` 的 seed 流程 |
| 5 | 热门排序 | P0 纯 `sort_weight DESC → id ASC`；`hit_count` 加权列 P1-02 |
| 6 | 分类存储 | P0 字符串字段 + datalist，**不建分类表**（P0-02）；空值归"通用" |
| 7 | 答案扩写 | 28 条种子 answer 按 PRD §4 要点扩写，工程可微调措辞但须保留关键 token（否则 answer 0.2 覆盖率下降） |
| 8 | revision id | 建议 `a2b3c4d5e6f7`（已核对未占用）；工程师落地前再 `grep -R a2b3c4d5e6f7 migrations/versions` 复核一次 |

---

# Part B：任务分解

## 7. 依赖包列表

**零新增依赖**。`requirements.txt`、`docs/COMPLIANCE.md`、`app/static/vendor/**` 全部零改动。

复用的 Python 标准库模块：

| 模块 | 用途 |
|---|---|
| `unicodedata` | `normalize('NFKC', s)` 归一化全角/兼容字符 |
| `re` | `[a-z0-9]+` 英文数字整词、去标点 |
| `math` | 如需 IDF 扩展（P2-02，P0 不用） |
| `collections`（`Counter`/`defaultdict`） | matched 交集 token 去重与顺序统计 |
| `functools` | 排序 key / 缓存装饰（如采用） |

复用的项目内模块：`app/utils/time_utils.now`、`app/utils/permissions`、`app/utils/pagination`、`app/services/soft_delete_service`、`app/services/bulk_delete_service`、`app/utils/menu`、`app/models/mixins`。

## 8. 任务列表（按依赖顺序，T1 → T5）

> 粒度：每任务覆盖一个完整可验收的功能面；文件数 ≥3；除标注外均只依赖 T1，避免过长线性链。

### T1 — 基础设施与全局接入（P0）

**涉及文件**：`app/models/help.py`（新增）、`app/models/__init__.py`、`app/__init__.py`、`migrations/versions/a2b3c4d5e6f7_faq_items.py`（新增）、`app/utils/permissions.py`、`app/utils/menu.py`、`app/models/system.py`

**要做的事**：
1. 建 `FaqItem(SoftDeleteMixin, db.Model)`，字段严格按 §4.1（含 `created_at/updated_at` 自声明、`to_dict()`、`keywords_list`）。
2. `models/__init__.py` re-export + `__all__`；`app/__init__.py` import 并 `register_blueprint(help.bp)`（此时 help.py 可先建空 `bp` 占位，T3 填充）。
3. 写迁移：`revision='a2b3c4d5e6f7'`、`down_revision='9c0d1e2f3a4b'`；up 建 `faq_items` 表 + `ix_faq_category`/`ix_faq_active`/`ix_faq_created`（`is_deleted` 由 mixin 索引，迁移中亦建 `ix_faq_deleted`）；down 删表；**question 不加任何唯一/普通索引**。
4. `PERMISSION_REGISTRY` 加 `'帮助中心': {'help.faq.view':'帮助中心访问','help.faq.manage':'FAQ知识库维护'}`。
5. `MENU_REGISTRY` 在"站内聊天"后插帮助中心分组（§4.4），同步排序注释。
6. `OperationLog.MODULE_LABELS` 加 `'help':'帮助中心'`。

**验收点**：`flask db upgrade` 后 `flask db current` 显示 `a2b3c4d5e6f7`，`downgrade` 可逆；权限点总览页可见两项；以 staff 登录菜单见"咨询问答"不见"FAQ维护"；`sqlite`/`mysql` 两种引擎均建表成功；`test_rbac.py` 既有断言不回归。

### T2 — 检索服务与表单层（P0，依赖 T1）

**涉及文件**：`app/services/faq_search_service.py`（新增）、`app/forms/help.py`（新增）、`tests/test_faq_search.py`（新增）

**要做的事**：
1. 按 §4.2 实现全部纯函数与常量；不 import `app.models`，只 `getattr` 读属性；进程内 token 缓存 key `(id, updated_at)`。
2. 严格实现权重、精确加成取 max 不叠加、阈值 0.12、排序、matched、兜底；`score` 保留 4 位。
3. `FaqItemForm`：question/answer/category(datalist)/keywords/sort_weight(0~100)/is_active，中文校验文案。
4. 单测覆盖：bigram 与停用词、"怎么打卡"/"考勤打卡在哪里"/"迟到怎么算"命中、无命中返回 `[]`、精确加成不叠加、排序稳定、matched 内容、top_n 上限、`sort_weight` 不参与 score。

**验收点**：`pytest tests/test_faq_search.py` 全绿；服务模块 `grep` 无第三方 import；脱离 Flask app context 可直接跑函数。

### T3 — 路由层 + 回收站登记 + 角色授权（P0，依赖 T1、T2）

**涉及文件**：`app/routes/help.py`（新增，全部路由）、`app/routes/system.py`、`scripts/seed.py`

**要做的事**：
1. 按 §4.3 实现 9 个路由/handler；用户页读 `?q=`；两个 GET API 返回 `{code,data,message}`；管理端全部 `@login_required` + 权限装饰器。
2. `_delete_faq` 用 `@register_bulk_delete('help_faq', permission='help.faq.manage', label='FAQ条目')`，单条/批量共用；调 `mark_deleted(module='help', target_type='help_faq')`。
3. `system.py`：import `FaqItem`；`RECYCLE_REGISTRY['help_faq'] = (FaqItem, 'FAQ条目', 'help', 'help_faq', ('question',))`；`_describe()` 加 `if type_key == 'help_faq': return obj.question`。
4. `scripts/seed.py`：`BUILTIN_ROLES` 中 leader/keeper/producer/seller/buyer/accountant/quality/staff/archivist 各加 `'help.faq.view'`（superadmin 不动）。

**验收点**：staff 访问 `/help/` 200、`/help/admin/faqs` 403；superadmin 两者 200；直接访问管理页对无 manage 角色 403；`/system/recycle?type=help_faq` 可筛选、恢复后条目重现且可再次检索；批量删除汇总文案正确；⑨ 权限矩阵断言不回归。

### T4 — 模板层与全站悬浮入口（P0，依赖 T1、T2）

**涉及文件**：`app/templates/help/index.html`（新增）、`app/templates/help/admin_list.html`（新增）、`app/templates/help/_faq_card.html`（新增）、`app/templates/help/_help_float.html`（新增）、`app/templates/base.html`

**要做的事**：
1. `index.html`：继承 base；大提问框 **GET 提交到 `help.index`**（`name="q"`）；Enter/Ctrl+Enter 提交照抄 chat 的 `!e.isComposing` 防误触（`requestSubmit()`）；左侧热门 Top-8 + 分类导航；右侧主卡片 + 相关推荐；无命中兜底卡片。
2. `_faq_card.html`：问题/分类徽章/正文 `white-space: pre-wrap`/相似度 `int(round(score*100))`%/命中理由浅灰小字。
3. `admin_list.html`：查询表单（category + is_active）+ `bulk_form_start('help_faq')` + 表格 + `bulk_row_delete` + 居中 Modal（`data-form-modal="faq"`、`data-edit-param="edit_id"`、`modal-dialog-centered`、`data-bs-dismiss="modal"`、表单含 `hidden_tag()`）+ `render_pagination`；新增按钮 `?new=faq`，编辑链接 `?edit_id=x`。
4. `_help_float.html` + `base.html`：已登录分支 include；`position:fixed; right:24px; bottom:24px`，z-index 低于 Modal（如 1030），移动端缩至 48px；原生 JS 在 `{% block scripts %}`（bootstrap.bundle 之后）展开时 GET `api_hot`、提问时 GET `api_ask`。

**验收点**：`tests/test_ui_action_labels.py` 全绿（**所有新增模板与注释不得出现"搜索/筛选"**）；`test_archive_modal_forms.py` 既有断言不回归；悬浮按钮登录可见未登录不可见；面板不遮挡分页与 Modal；无 `https://` 外链。

### T5 — 种子脚本、README 与全量回归（P0，依赖 T1~T4）

**涉及文件**：`scripts/seed_faq.py`（新增）、`README.md`、`tests/test_faq_web.py`（新增）

**要做的事**：
1. `seed_faq.py`：按 PRD §4 的 28 条填 `FAQ_ITEMS`（question/answer/category/keywords/sort_weight）；`seed_faq_items()` 按 question 查询存在即跳过、不覆盖编辑；`__main__` 用 `create_app()` + app_context 执行并打印新增/跳过数；时间走模型默认 `now()`。
2. `tests/test_faq_web.py`：权限 403/菜单可见、帮助中心命中与兜底、两个 GET API、软删不可见与回收站恢复、批量删除、种子幂等（执行两次数量不变 + 编辑值不被覆盖）。
3. `README.md` 同步：功能清单、菜单结构、权限点表（view/manage）、帮助中心与悬浮入口说明、FAQ 维护步骤、`python scripts/seed_faq.py` 用法、测试数更新、注明"无新增第三方依赖、无外网/LLM 调用"。

**验收点**：全新库 `flask db upgrade && python scripts/seed.py && python scripts/seed_faq.py` 后帮助中心可见 28 条；重复执行无重复数据且不覆盖编辑；**全量 `pytest` ≥586 passed 且新增用例全绿**；README 各项与实际一致；`requirements.txt`/vendor/COMPLIANCE 零 diff。

## 9. 共享知识 / 跨文件约定（工程师必读）

1. **权限点注册顺序**：只在 `PERMISSION_REGISTRY` 声明一次；view/manage 同属 `'帮助中心'` 分组；`ALL_PERMISSION_CODES` 自动推导，**禁止**在别处硬编码权限码。种子授权只在 `scripts/seed.py` 的 `BUILTIN_ROLES` 数据里加 view；manage 不给任何内置角色（superadmin 硬放行）。

2. **`mark_deleted` 真相**：它是 `app/services/soft_delete_service.py:12` 的函数
   `mark_deleted(obj, *, module: str, target_type: str, label: str = '', operator_id=None, summary: str = None)`，
   置 `is_deleted=True` → `log_operation(action='delete')` → `commit()`。FAQ 调用固定 `module='help'`、`target_type='help_faq'`。**不要**调用 `SoftDeleteMixin.soft_delete()` 代替（它不写日志、不 commit）。

3. **回收站接入**：`RECYCLE_REGISTRY` 元组第 5 位 `unique_fields=('question',)` 用于恢复前冲突校验（`_restore_conflict`：已删除记录不占唯一键，只与未删除记录冲突）。FAQ **无库存副作用**，恢复不要进 `StockDocument/Stocktaking/DeliveryNote` 那些分支。`_describe()` 返回简短问题文本即可。

4. **token 缓存 key**：`(faq_id, updated_at)`；管理端编辑会更新 `updated_at`（`onupdate=now`）→ 缓存自然失效；进程内 dict，无需外部缓存服务。

5. **score 精度与序列化**：服务层 `round(score, 4)`；API/卡片百分比 `int(round(score*100))`；JSON 统一 `{code, data, message}`（与 `chat.py` 一致），成功 `code=0`，无命中 `data=null`。

6. **MySQL 5.5 兼容**：连接串 `charset=utf8mb4`（config.py）；`question String(255)` utf8mb4=1020B 超过 5.5 单索引 767B 限制 → **不建索引**；`category(32)`、`is_active`、`created_at`、`is_deleted` 建普通索引安全；本表**无外键**，不存在"复合唯一索引被外键借用"问题，也**不建复合唯一索引**（唯一性靠应用层校验 + seed 幂等）。

7. **category 字符串口径**：datalist 候选来自 `db.session.query(FaqItem.category).distinct()`（过滤 `is_active=True`、未删）；空/纯空白提交归 `'通用'`；长度 ≤32 由表单 `Length(max=32)` 保证。

8. **软删与可见性**：管理列表/检索/下拉/热门一律自动排除 `is_deleted=True`（Session 级 `with_loader_criteria`）；管理端重复校验与 seed 幂等查询**也走默认过滤**（即已软删的同 question 不阻塞新建，符合回收站"已删不占唯一键"语义）。

9. **模板文案红线**：`test_ui_action_labels.py` 正则 `搜索|筛选` 扫全文含 JS 注释 → 新增模板一律用"查询/提问/输入你的问题"；按钮如需"查询"用 `<button …>查询</button>`（该测试要求全站查询按钮 ≥5，既有已满足，不新增亦可）。

10. **CSRF**：管理端 POST 表单靠 `FlaskForm.hidden_tag()` 与 `_bulk_delete.html` 内置 token；两个悬浮 API 为 GET，**不写 `@csrf.exempt`**；若工程师改为 POST，则必须补 `@csrf.exempt` 并单独评估（不推荐，见 §5.2）。

11. **迁移 id**：`a2b3c4d5e6f7`；`down_revision='9c0d1e2f3a4b'`；单线不分支；落地前复核未占用。

12. **测试基线**：586；新增用例放 `tests/test_faq_search.py` / `tests/test_faq_web.py`，不改 `conftest.py`；FAQ 数据由测试内部 `db.session.add(FaqItem(...))` 或调用 `seed_faq_items()` 准备。

## 10. 任务依赖图

```mermaid
graph TD
    T1["T1 基础设施与全局接入<br/>模型/蓝图注册/迁移/权限/菜单/日志"]
    T2["T2 检索服务与表单<br/>faq_search_service / forms / 纯函数单测"]
    T3["T3 路由层+回收站+角色授权<br/>help.py / system.py / seed.py"]
    T4["T4 模板层与悬浮入口<br/>help/*.html / base.html"]
    T5["T5 种子+README+回归<br/>seed_faq.py / README / test_faq_web.py"]
    T1 --> T2
    T1 --> T3
    T1 --> T4
    T2 --> T3
    T2 --> T4
    T1 --> T5
    T2 --> T5
    T3 --> T5
    T4 --> T5
```

---

**文档结束。** 工程师按 T1→T5 顺序实施；任何与本文冲突的 PRD 口语化表述，以 §0 探查事实基线为准。
