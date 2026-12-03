# 功能设计说明书

> 文档版本：v1.0 ｜ 编写日期：2026-12-01 ｜ 状态：交付说明
> 项目：工厂管理系统（`factory-mgmt`），Flask 单体 + Jinja2 + Bootstrap5，中文内网部署
> 编写依据：`README.md`、`docs/PRD*.md`、`docs/ARCHITECTURE*.md`，以及 `app/`（`models/`、`routes/`、`services/`、`utils/`）、`scripts/seed.py`、`config.py` 真实源码
> 读者：开发、实施、系统管理员

---

## 1. 概述

### 1.1 技术架构

| 层 | 技术 | 说明 |
|---|---|---|
| Web 框架 | Flask 2.2.5（应用工厂模式） | `app/__init__.py` 的 `create_app()` 初始化扩展、注册蓝图、注入上下文 |
| ORM | Flask-SQLAlchemy 3.0.5 | 模型位于 `app/models/`，**61 张表（含 4 张多对多关联表）** |
| 登录 | Flask-Login | `UserMixin` + `user_loader`，`login_manager.login_view = 'auth.login'` |
| 表单 | Flask-WTF | 全站表单 CSRF 防护，`app/forms/` 分模块维护 |
| 迁移 | Flask-Migrate（Alembic） | 单一线性迁移链，head `e2f3a4b5c6d7` |
| 前端 | Jinja2 服务端渲染 + Bootstrap 5（本地托管）+ Bootstrap Icons | 无前后端分离、无 CDN 外链、无前端构建步骤 |
| 图表 | 纯 HTML/CSS（flex 柱状图 + `conic-gradient` 环形图） | 未引入 ECharts 等依赖，内网离线可用 |
| 服务运行 | Waitress | `start_server.py`，端口/线程数由 `.env` 配置 |
| 数据库 | MySQL（正式，`FactoryManagementSystem`）或 SQLite（开发验证） | `DATABASE_URL` 优先，其次 `DB_ENGINE`，最后 MySQL 分项变量 |

### 1.2 分层结构

```
Route(蓝图/Controller)  →  Form(Flask-WTF 校验)  →  Model(SQLAlchemy)
                                              ↘  Service(业务事务：库存/考勤/聊天/成本/薪资/排产/导入/批量删除)
                                              ↘  Utils(权限/菜单/时间/数据权限/分页/头像)
```

- **18 个蓝图路由文件**（`app/routes/`），共 6000+ 行路由代码。
- **统一入口**：`app/__init__.py` 注册全部蓝图，并注入 `current_menu`（按权限过滤）、`unit_name_choices`、`avatar_url`、`default_avatar_url`、`static_version` 等模板上下文。
- **统一过滤器**：`fmt_dt`（`YYYY-MM-DD HH:mm`）、`fmt_date`（`YYYY-MM-DD`）、`perm_codes`（权限码集合）。
- **错误页**：403、404 统一模板；业务页面返回 `Cache-Control: no-store, must-revalidate`。

### 1.3 数据表总览

| 域 | 表 |
|---|---|
| 用户与权限 | `users`、`roles`、`permissions`、`user_roles`、`role_permissions` |
| 组织与考勤 | `departments`、`attendance_records`、`leave_requests` |
| 生产 | `products`、`bom_items`、`processes`、`process_routes`、`process_route_items`、`defect_reasons`、`work_orders`、`work_order_steps` |
| 物料与单位 | `material_categories`、`materials`、`units`、`unit_conversions` |
| 仓储 | `warehouses`、`inventories`、`stock_documents`、`stock_ledgers`、`stock_warning_states`、`notifications` |
| 经营 | `customers`、`suppliers`、`sales_orders`、`sales_order_items`、`delivery_notes`、`delivery_note_items`、`purchase_orders`、`purchase_order_items`、`purchase_receipts`、`purchase_receipt_items` |
| 质量 | `inspection_orders`、`inspection_items` |
| 成本与薪资 | `cost_configs`、`cost_records`、`salary_profiles`、`salary_records` |
| 盘点调拨 | `stocktakings`、`stocktaking_items`、`stock_transfers` |
| 文件与聊天 | `file_categories`、`factory_files`、`file_role_visibility`、`file_department_visibility`、`chat_messages`、`conversation_reads` |
| 系统 | `operation_logs` |

---

## 2. 权限设计

### 2.1 权限点注册表

`app/utils/permissions.py` 的 `PERMISSION_REGISTRY` 是**唯一声明处**，结构为 `{模块中文名: {权限点: 中文名}}`，共 14 个分组、约 40 个权限点，供四处共用：

1. 菜单渲染（`app/utils/menu.py`）
2. 角色勾选矩阵（`app/templates/rbac/role_form.html`）
3. 种子数据（`scripts/seed.py`）
4. 装饰器校验（`@permission_required`）

命名约定：`模块.动作`，全部小写；动作分页面级（`view`）与操作级（`manage`/`clock`/`issue`/`approve` 等）。

| 分组 | 权限点 |
|---|---|
| 人员管理 | `hr.view`、`hr.manage` |
| 部门管理 | `dept.manage` |
| 角色权限 | `rbac.manage` |
| 考勤管理 | `attendance.clock`、`attendance.view`、`attendance.view_all`、`attendance.leave.apply`、`attendance.leave.approve`、`attendance.summary.view` |
| 生产管理 | `production.view`、`production.manage`、`production.issue`、`production.product.manage`、`production.process.manage`、`production.route.manage`、`production.defect_reason.manage`、`production.customer.manage`、`production.schedule`（L2 产能排程） |
| 物料管理 | `material.manage`、`material.unit.manage` |
| 仓库管理 | `warehouse.view`、`warehouse.manage`、`warehouse.ledger.view`、`warehouse.supplier.manage`、`warehouse.stocktake` |
| 文件管理 | `files.view`、`files.manage` |
| 销售管理 | `sales.view`、`sales.manage` |
| 采购管理 | `purchase.view`、`purchase.manage` |
| 成本核算 | `cost.view`、`cost.manage` |
| 薪资管理 | `payroll.view`、`payroll.manage` |
| 质量管理 | `quality.view`、`quality.manage` |
| 系统管理 | `system.log.view`、`system.export`、`system.import`、`system.recycle` |

### 2.2 装饰器与 superadmin 硬放行

```python
@bp.route('/employees')
@login_required
@permission_required('hr.view')
def employee_list(): ...
```

- `permission_required(*codes)`：**任一**权限点满足即放行，否则 `abort(403)` → 渲染 `errors/403.html`。
- 持内置角色 `superadmin`（`SUPERADMIN_CODE = 'superadmin'`）的用户**直接放行全部权限**，走代码硬编码分支，不查库。
- 权限码按请求缓存到 `flask.g`（键 `_perm_codes_<user.id>`），同一请求内不重复查库。
- 权限查询路径：`user_roles → role_permissions → permissions.code`。

```mermaid
flowchart TD
    A["请求受保护路由"] --> B["@login_required"]
    B -->|"未登录"| C["重定向 /auth/login"]
    B -->|"已登录"| D{"持 superadmin?"}
    D -->|"是"| E["硬放行"]
    D -->|"否"| F["查 user_roles→role_permissions→permissions.code"]
    F --> G{"含所需权限点?"}
    G -->|"是"| E
    G -->|"否"| H["abort(403) → errors/403.html"]
    E --> I["进入视图：再过部门数据权限"]
```

### 2.3 内置角色（6 → 10）

`scripts/seed.py` 的 `BUILTIN_ROLES` 现含 **10 个内置角色**（P0 为 6 个，P3 新增 4 个业务角色）。`is_builtin=True` 的角色不可删除。

| 角色 code | 名称 | 权限概要 |
|---|---|---|
| `superadmin` | 超级管理员 | 全部权限点（代码硬编码放行） |
| `leader` | 部门主管 | 本部门人员/考勤、工单调度、请假审批、导入导出、经营闭环各模块 |
| `keeper` | 仓管员 | 打卡/出入库/库存/物料/流水/领料/盘点调拨/库存导入 |
| `producer` | 生产管理员 | 打卡/工单创建与流转、领料、质检、成本查看 |
| `seller` | 销售员 | 打卡/销售订单与发货、查看工单进度 |
| `buyer` | 采购员 | 打卡/采购订单与收货、供应商、库存查看 |
| `accountant` | 财务/成本 | 打卡/成本核算、薪资核算、查看销售采购与考勤、导出 |
| `quality` | 质检员 | 打卡/IQC-IPQC-OQC 质检单维护、查看工单与库存 |
| `staff` | 普通员工 | 打卡/查考勤/看文件/请假 |
| `archivist` | 档案管理员 | 打卡/文件上传/分类/可见范围 |

- 用户属**一个部门**（`users.department_id`），可挂**多个角色**（`user_roles`）。
- `seed.py` 幂等：已存在角色只更新名称/备注与权限绑定，不重复创建。
- 种子账号：`admin/admin123`（超管，首登改密）、`leader1`、`keeper1`、`producer1`、`staff1`、`arch1`（示例账号，上线前修改）。

### 2.4 菜单按权限过滤

`app/utils/menu.py` 的 `MENU_REGISTRY` 定义菜单树（名称/图标/endpoint/权限/子项）。`get_current_menu(user)` 遍历注册表：

- 检查 endpoint 已在 `current_app.view_functions` 注册（`_endpoint_available`），防止蓝图缺失导致 `url_for` 断链。
- 检查 `permission` 为空或 `has_permission(user, perm)` 为真。
- 可见子项为空则整组剔除。

菜单顺序按业务流转：工作台 → 站内聊天 → 销售 → 采购 → 物料仓库 → 生产 → 质量 → 成本 → 组织人事 → 考勤 → 薪资 → 文件 → 系统管理。

### 2.5 部门数据权限收窄

`app/utils/data_scope.py` 仅在**读查询出口**注入过滤，与功能权限取交集（非并集）：

| 用户 | `visible_department_ids()` | 效果 |
|---|---|---|
| `superadmin` | `None` | 完全豁免，不收窄 |
| 持 `leader` 且为某 `Department.leader_id` | 该部门 + 全部子孙 id（`descendant_ids()`） | 只可看本部门子树数据 |
| 其他角色 | `None` | 不收窄（不因缺 `view_all` 而越权） |

- `apply_dept_scope(query, column, user)` 追加 `column IN (ids)`；空集合注入恒假条件返回空结果，不报错。
- 结果缓存 `flask.g`（键 `_scope_dept_ids_<user.id>`）。
- 工单口径：`coalesce(WorkOrder.related_department_id, 负责人.部门)` 参与过滤。
- CSV 导出复用同一 `base_query`，保证"能看多少就能导多少"。

---

## 3. 分模块功能设计

> 说明：下列 URL 均为"蓝图前缀 + 路由后缀"的真实路径；权限点为源码 `@permission_required` 实际声明值。

### 3.1 认证与个人信息（`auth`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET/POST /auth/login`、`GET /auth/logout`、`GET/POST /auth/profile`、`GET /auth/avatar/{filename}` |
| 权限点 | 仅 `@login_required`（无独立权限点） |
| 数据表 | `users` |

**核心流程**

1. 登录：`User.query.filter_by(username=...)` → `check_password()` → `login_user()` → 302 到工作台；未登录访问受保护页跳 `/auth/login`。
2. 个人资料：修改姓名/邮箱/手机/岗位；改密走单独表单（`generate_password_hash` 存储）。
3. 头像：个人资料页上传，图片限 PNG/JPG/JPEG/GIF/WebP、最大 2MB（`AVATAR_MAX_BYTES`）；写 `data/avatars/`，数据库 `users.avatar` 只存 `uuid + 扩展名`；再次上传删除旧文件；读取走 `/auth/avatar/<filename>`，仅登录用户可访问且文件名严格白名单，阻断路径穿越；缺省由 `app/utils/avatar.py` 回退到本地 `app/static/avatar-default.svg`。

**关键校验**：Flask-WTF CSRF；登录失败 flash 提示；头像文件大小与扩展名双重校验。

### 3.2 工作台（`main`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /` |
| 权限点 | `@login_required`（无独立权限点） |
| 数据表 | 聚合 `users`、`work_orders`、`leave_requests`、`inventory`、`chat_messages`、`notifications` |

**核心流程**：`index()` 计算统计卡片 —— 我的工单数、未完工工单数与最近 6 条、待审批请假数（有 `attendance.leave.approve` 时）、库存预警数（有 `warehouse.view` 时）、聊天未读数、库存预警未读消息数、在职员工数、在用物料数。

**关键口径**：工单查询复用生产数据权限（`coalesce` 归属部门）；待审批请假按 `LeaveRequest.department_id` 收窄；预警数按 `quantity` 小于等于 `warn_threshold` 统计。

### 3.3 人事与部门（`hr`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /hr/employees`、`/hr/employees/new`、`/hr/employees/{id}/edit`、`POST /hr/employees/{id}/toggle`、`/hr/employees/{id}/delete`、`GET /hr/employees/export.csv`；`GET /hr/departments`、`POST /hr/departments/new`、`/hr/departments/{id}/edit|delete|purge` |
| 权限点 | 列表/导出 `hr.view`（导出叠加 `system.export`），增删改 `hr.manage`，部门 `dept.manage` |
| 数据表 | `users`、`departments`、`user_roles` |

**核心流程**

- 员工列表：左侧部门树筛选（`?dept_id=x`）+ 关键词搜索 + 服务端分页；表单内多选角色。
- 离职 = `is_active=False`（停用账号、保留历史数据），可复用启用。
- 部门树：邻接表 `parent_id` 自引用 + `leader_id` 指向用户（`use_alter` 解循环）；`Department.get_tree()` 在 Python 层内存组装；管理页左侧树 + 右侧只读详情。
- CSV 导出：按当前筛选与数据权限导出（工号/姓名/部门/岗位/手机/邮箱/状态）。

**关键校验**：工号、登录名应用层唯一（只校验未删除记录）；删除守卫：当前登录账号、仍被考勤/请假/工单/文件引用的员工拒绝删除；部门有子部门或在职员工拒绝删除。

### 3.4 角色权限 RBAC（`rbac`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /rbac/roles`、`/rbac/roles/new`、`/rbac/roles/{id}/edit`、`POST /rbac/roles/{id}/delete`、`GET /rbac/permissions` |
| 权限点 | `rbac.manage` |
| 数据表 | `roles`、`permissions`、`role_permissions`、`user_roles` |

**核心流程**：角色列表 → 新建/编辑（按 `PERMISSION_REGISTRY` 分组渲染权限勾选矩阵）→ 保存 `role_permissions`；`permissions` 表由 `seed_permissions()` 从注册表幂等同步；权限点总览页只读展示注册表。用户挂角色在人员编辑页完成。

**关键校验**：内置角色不可删除；仍被用户持有的角色拒绝删除；权限码禁止模板硬编码，一律引用注册表。

### 3.5 考勤（`attendance`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET/POST /attendance/clock`、`GET /attendance/records`、`POST /attendance/records/{id}/delete`、`GET /attendance/monthly`、`GET /attendance/export/csv`、`GET/POST /attendance/leave/new`、`GET /attendance/leave/list`、`GET /attendance/leave/approvals`、`POST /attendance/leave/{id}/approve`、`POST /attendance/leave/{id}/delete` |
| 权限点 | `attendance.clock`、`attendance.view`、`attendance.view_all`、`attendance.leave.apply`、`attendance.leave.approve`、`attendance.summary.view`；导出 `system.export` |
| 数据表 | `attendance_records`、`leave_requests`、`users`、`departments` |

**核心流程与口径**

- **打卡**：`(user_id, work_date)` 唯一；重复签到为更新（幂等）。班次阈值由【系统管理 → 班次设置】单例配置决定（默认 09:00–18:00、宽限 15 分钟）：签到晚于「上班时间+迟到宽限」记迟到（`late_minutes > 0`），签退早于「下班时间-早退宽限」记早退（`early_leave_minutes > 0`）；`day_status` 取正常/迟到/早退/缺卡/请假；判定结果**落库**，阈值调整不影响历史。
- **请假**：提交时校验起止时间有效、跨度 > 0，状态 `pending`；主管在"待我审批"只见本部门（含子部门）的 pending 申请；批准/驳回记录审批人、时间、意见；批准的时段不计缺卡、不判迟到早退。
- **月度统计**：`attendance_service` 取当月记录 + 工作日历（周一～周五，无节假日），算出勤天数（有 `check_in`）与缺卡天数（工作日无记录且在入职/离职区间内）；部门汇总列每位员工的出勤/迟到/早退/请假/缺卡天数。
- **导出**：CSV（UTF-8 BOM）复用当前筛选与数据权限，上限 `MAX_EXPORT_ROWS=10000`。

### 3.6 生产（`production`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /production/orders`、`/orders/new`、`/orders/{id}/edit`、`/orders/{id}`、`POST /orders/{id}/status`、`/orders/{id}/reopen`、`/orders/{id}/plan/recalculate`、`GET /production/board`；L2 排程 `GET /production/schedule`、`POST /schedule/generate`、`/schedule/adjust`、`/schedule/reset`、`/schedule/confirm`；工序 `/processes*`；产品 `/products*`；客户 `/customers*`；工艺路线 `/process-routes*`；不良原因 `/defect-reasons*`；`POST /orders/{id}/steps/new`、`/steps/{id}/status`、`/steps/{id}/labor`、`/steps/{id}/delete`、`/orders/{id}/quality`、`/orders/{id}/issue`、`GET /production/api/stock` |
| 权限点 | 查看 `production.view`；工单写 `production.manage`；领料 `production.issue`；档案 `production.product/process/route/defect_reason/customer.manage`；L2 产能排程 `production.schedule`（查看/生成/调整/回写统一） |
| 数据表 | `work_orders`、`work_order_steps`、`products`、`bom_items`、`processes`、`process_routes`、`process_route_items`、`defect_reasons`、`customers` |

**核心流程**

1. **工单**：四态流转 `pending → in_progress → completed → accepted`（另有 `reopen` 路由）；单号 `WO + YYYYMMDD + 3 位当日序号`（`_generate_order_no()`）；新建/编辑时若未人工覆盖则自动倒排计划日期。
2. **工序**：工序档案独立维护（编码/名称/参考工时/排序/启用），工单只能下拉引用启用工序，名称写快照；工序三态 `pending → in_progress → completed`；流转到完成时按起止时间自动算 `labor_hours`（保留 2 位），可"修工时"弹窗按实际修正并记操作日志。
3. **状态守卫**：`WorkOrder.can_run_steps` 仅 `status == 'in_progress'` 为真；待开始工单锁定工序流转/修工时；已完成/已验收为终态。
4. **质量记录**：`record_quality()` 校验数量非负、`良品 + 不良 = 成品`、有不良必须选原因，计算良率/不良率；仅进行中/已完成工单可录入。
5. **领料**：弹窗 `/production/api/stock` 联动显示仓库+物料余量，超限红字禁用提交；服务端前置校验 + 库存事务 `with_for_update()` 行锁强校验；成功后生成出库单（`doc_type=out`、`related_order_id=本工单`）并写工单操作日志。
6. **L1 排产**：见 §5.5。
7. **进度看板**：顶部左栏按交期的并列柱状图（四状态同交期并排）、右栏状态占比环形图（最大余数法分配至 100.0%）；数据由 `board()` 计算，纯 CSS 绘制；卡片按数据权限收窄、图表统计保持全量口径。

**关键校验**：工序存在且启用；计划态锁定；库存不足整体回滚；工单无审批流（生产侧仅状态流转与日志）。

### 3.7 物料与单位换算（`material` + `warehouse` 单位部分）

| 项 | 内容 |
|---|---|
| 入口 URL | 物料：`GET /material/categories`、`POST /material/categories/new`、`/categories/{id}/edit|delete|purge`；`GET /material/list`、`/material/new`、`/material/{id}/edit`、`POST /material/{id}/toggle|delete`；单位：`GET /warehouse/units`、`POST /warehouse/units/new`、`/units/{id}/edit|toggle|delete`；换算：`POST /warehouse/unit-conversions/new`、`/unit-conversions/{id}/edit|delete`；`GET /warehouse/api/units` |
| 权限点 | 物料 `material.manage`；单位与换算 `material.unit.manage` |
| 数据表 | `material_categories`、`materials`、`units`、`unit_conversions` |

**核心流程与口径**

- 物料分类树（`parent_id` 自引用）+ 物料档案（编码/名称/规格/单位/分类/库位 `storage_location`）；库位为单字段文本（如「原材料仓 A区-03排-2层」），不建独立库位表。
- **单位一律取自单位档案**：产品/物料档案为单位下拉（默认「个」）；销售/采购订单明细单位下拉，保存为名称快照，服务端拒绝档案外单位；历史自由文本单位作为兼容项保留。
- **换算口径**：`1 换算单位 = 系数 × 物料基本单位`；换算单位不得与基本单位相同；删除换算为软删，重新新增时自动恢复并更新原软删行（唯一键 `uq_unit_conversion_mat_unit` 不冲突）。
- `resolve_base_quantity()`（`app/services/unit_service.py`）统一折算为基本单位整数，库存记账始终按基本单位。

### 3.8 仓库（`warehouse` + `stockops`）

| 项 | 内容 |
|---|---|
| 入口 URL | 供应商 `GET /warehouse/suppliers` 及 `/suppliers/new|{id}/edit|toggle|delete`；仓库 `GET /warehouse/warehouses` 及 `/warehouses/new|{id}/edit|toggle|delete`；单据 `GET /warehouse/docs`、`GET/POST /warehouse/docs/new`、`POST /warehouse/docs/{id}/delete`；库存 `GET /warehouse/inventory`、`POST /warehouse/inventory/{id}/threshold`、导出 `/inventory/export.csv`；流水 `GET /warehouse/ledger`；预警已读 `POST /warehouse/notifications/{id}/read`；盘点 `GET /stockops/takings` 及 `/takings/new|{id}|edit|confirm|delete`；调拨 `GET /stockops/transfers` 及 `/transfers/new|{id}|edit|confirm|delete` |
| 权限点 | `warehouse.view`、`warehouse.manage`、`warehouse.ledger.view`、`warehouse.supplier.manage`、`warehouse.stocktake`；导出 `system.export` |
| 数据表 | `warehouses`、`inventories`、`stock_documents`、`stock_ledgers`、`stock_warning_states`、`notifications`、`suppliers`、`stocktakings`、`stocktaking_items`、`stock_transfers` |

**核心流程与口径**

- **出入库单据**：`apply_stock_document()` 单事务 —— 校验仓库/物料有效且启用、数量 > 0 → `with_for_update()` 行锁取库存 → 入库累加/出库校验余量 → 写单据行 → 写 `StockLedger` 流水（含变动前后余额、关联工单）→ 记操作日志 → commit → 触发库存预警（失败隔离）。单号 `IN/OUT + YYYYMMDD + 4 位序号`。
- **库存查询**：列表按仓库/物料筛选，低于阈值标红；阈值可维护；支持 CSV 导出与 Excel/CSV 导入（导入为库存快照覆盖，不生成单据）。
- **库存流水**：不可变审计记录，支持按物料/仓库/日期/类型筛选，可在工单详情聚合展示领料记录。
- **预警**：`quantity` 小于等于 `warn_threshold` 时向 `keeper` 角色推送站内消息；同一「仓库+物料」低位期间只推一次，回升后再跌破可再推；推送失败仅记日志。
- **盘点**：按仓库录实盘，账面数服务端读取，确认时按差异（实盘 − 账面）调整库存并写 `-ADJ` 流水。
- **调拨**：调出仓扣减、调入仓增加，同事务完成并各写一条流水（`-OUT`/`-IN`）；可按单位换算拆箱录入。
- **仓库档案**：可逆停用/启用（库存大于 0 禁止停用）、软删除（无库存/单据/流水引用）、按名称/位置搜索；操作全部记日志。
- **删除与恢复**：已确认单据删除反向冲销库存并追加 `-R` 流水；回收站恢复重新入账并追加 `-RS` 流水。

### 3.9 销售（`sales`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /sales/orders`、`/orders/new`、`/orders/{id}/edit`、`POST /orders/{id}/delete`；`GET /sales/deliveries`、`/deliveries/{id}`、`/deliveries/new`、`POST /deliveries/{id}/confirm`、`/deliveries/{id}/delete` |
| 权限点 | `sales.view`、`sales.manage` |
| 数据表 | `sales_orders`、`sales_order_items`、`delivery_notes`、`delivery_note_items`、`customers`、`products`、`bom_items` |

**核心流程与口径**

- 销售订单：客户档案选择时服务端注入 id→名称映射自动带出并置灰（清空可手工填）；提交以客户档案名称为准落库；产品明细可多行（不同单位/单价），单位下拉并保存快照；单价按该单位计，金额 = 数量 × 单价服务端计算。
- 发货单：新建页选销售订单自动带出未发完明细（订单数/已发数/未发数），可勾选多行、一单多产品；也可不选订单手工追加独立明细行。
- 出库数量默认取产品 BOM 首个物料、按「单件用量 × 本次产品发货数」预填，可修正；单位从单位档案选择，服务端口径折算基本单位。
- **产品口径数量与物料口径数量分离**：本次发货（产品）数回写订单已发数，出库数量按物料扣减库存，避免 BOM 一产品耗多物料时进度虚增。
- 确认发货逐行扣库存 + 写流水；库存不足整体回滚；删除已确认发货单冲销库存、回收站恢复重新出库并回写订单发货数/状态。

### 3.10 采购（`purchase`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /purchase/orders`、`/orders/new`、`/orders/{id}/edit`、`POST /orders/{id}/delete`；`GET /purchase/receipts`、`/receipts/{id}`、`/receipts/new`、`POST /receipts/{id}/confirm`、`/receipts/{id}/delete` |
| 权限点 | `purchase.view`、`purchase.manage` |
| 数据表 | `purchase_orders`、`purchase_order_items`、`purchase_receipts`、`purchase_receipt_items`、`suppliers`、`materials` |

**核心流程与口径**：采购订单（供应商 + 物料明细 + 交期 + 状态），明细显示单位并自动带出物料基本单位、保存快照；同一物料可多行不同单位/单价；订购数量按基本单位记账与累计收货；收货单关联订单、分批收货，确认时逐行加库存 + 写流水、入库单自动带供应商；删除已确认收货单冲销入库、回收站恢复重新入库并回写订单累计收货数/状态。金额服务端计算。

### 3.11 成本核算（`cost`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET/POST /cost/config`、`GET /cost/records`、`GET/POST /cost/calculate` |
| 权限点 | `cost.view`、`cost.manage` |
| 数据表 | `cost_configs`、`cost_records` |

**核心流程**：`cost_service.py` 提供 `calculate_work_order_cost(order)` 与 `calculate_product_cost(product, quantity)`，返回 dict 不写库；`save_record()` 落库为成本快照（历史不受参数变化影响）。

**计算口径**：见 §5.3。

### 3.12 薪资管理（`payroll`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /payroll/profiles`、`POST /profiles/new`、`/profiles/{id}/edit|delete`；`GET /payroll/records`、`/records/new`、`/records/{id}`、`POST /records/{id}/delete` |
| 权限点 | `payroll.view`、`payroll.manage` |
| 数据表 | `salary_profiles`、`salary_records` |

**核心流程**：薪资档案（员工 + 月薪 + 小时费率，员工唯一）→ 月度薪资单（按 `(user_id, period)` upsert）→ 计算时复用当月打卡（出勤天数）与已批准请假（请假天数），录入加班小时/补贴/扣款 → 生成应发/实发。

**计算口径**：见 §5.4。**实发为人工确认口径，页面明确提示未含个税/社保**。

### 3.13 质量检验（`quality`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /quality/inspections`、`/inspections/new`、`/inspections/{id}`、`/inspections/{id}/edit`、`POST /inspections/{id}/delete` |
| 权限点 | `quality.view`、`quality.manage` |
| 数据表 | `inspection_orders`、`inspection_items`、`defect_reasons` |

**核心流程与口径**

- 质检单类型：IQC 来料 / IPQC 制程 / OQC 出货；可关联采购来料、工单、产品与供应商，名称/供应商存快照不随主数据改名变化。
- 每条检验项目记录标准、实测值、判定与备注；最终判定由明细自动汇总（任一不合格 → 不合格；全部合格 → 合格）；**存在不合格项目时必须选择不良原因**。
- 编辑时整组替换检验项目；软删除与回收站恢复。

### 3.14 文件（`files`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /files/`、`GET/POST /files/upload`、`GET /files/{id}/preview`、`/files/{id}/preview_file`、`/files/{id}/download`、`POST /files/{id}/delete|purge`、`POST /files/categories/new`、`/categories/{id}/edit|delete|purge` |
| 权限点 | `files.view`（列表/下载/预览）、`files.manage`（上传/分类/删除） |
| 数据表 | `file_categories`、`factory_files`、`file_role_visibility`、`file_department_visibility` |

**核心流程与口径**

- 分类树（`parent_id` 自引用）+ 文件列表（名称/分类检索）+ 上传（分类 + 可见范围）。
- **可见范围** `visibility_type ∈ {all, roles, departments}`：可见 = 全员 ∪ 角色命中 ∪ 部门命中（含子部门）；上传人与 `superadmin` 始终可见；下载/预览前统一走 `FactoryFile.can_view()`，越权返回 403。
- 磁盘文件用 uuid 防冲突，原文件名存库；上传目录 `data/uploads`，上限 50MB，扩展名白名单见 `config.py`。
- **在线预览**：图片/PDF 内联原始字节；TXT/CSV 文本解析（自动识别编码/分隔符）；DOCX/XLSX/XLS 内容级解析（保留标题/表格/公式缓存值）；DOC/PPT 给"另存新版或下载"提示；其他格式跳转下载。解析上限：文本 2MB、表格 200×30、Excel 20 表、Word 300 块；模板自动转义杜绝注入。

### 3.15 站内聊天（`chat`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /chat/`、`POST /chat/send`、`POST /chat/conversations/<peer_id>/delete`、`POST /chat/messages/<msg_id>/delete`、`GET /chat/api/unread`、`GET /chat/api/messages`、`POST /chat/api/read` |
| 权限点 | 仅 `@login_required`（全体用户） |
| 数据表 | `chat_messages`、`conversation_reads`、`users` |

**核心流程与口径**

- 一对一消息收发；会话列表按对方分组取最近消息 + 未读数。
- 未读角标：base.html 每 13s 轮询 `/chat/api/unread`；未读按 `user + peer` 持久化 `ConversationRead.last_read_message_id`，打开会话即清零，多标签以服务端位点为准。
- 历史分页：`/chat/api/messages` 用 `before_id` 加载更早消息、`after_id` 拉增量，二者互斥；默认加载最近 20 条。
- 最近会话、同事列表、消息气泡均显示发送人头像（`sender_avatar` 由服务端给出）。
- 批量移除会话仅隐藏本端入口；消息撤回仅发送人本人有效。

### 3.16 系统管理（`system`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET /system/logs`、`GET /system/recycle`、`POST /system/recycle/<type_key>/{id}/restore`、`POST /system/recycle/<type_key>/{id}/purge`、`POST /system/bulk-delete` |
| 权限点 | `system.log.view`、`system.recycle`；批量删除按各 handler 声明的权限点 |
| 数据表 | `operation_logs` + 全部软删除表 |

**核心流程**：操作日志（模块/操作人/时间/动作筛选 + 分页，只读，复用 `log_operation()` 统一写入）；回收站（33 类 `RECYCLE_REGISTRY`，恢复前校验唯一性/引用/库存余量）；批量删除（33 类注册 handler，逐条部分成功汇总）；CSV 导出（见各模块）；数据导入（见 §3.17）。

`system/bulk-delete` 入口仅 `@login_required`，**逐条 handler 内部再校验各自权限**，防止越权；`return_to` 限定本站绝对路径防开放重定向。

### 3.17 数据导入（`data_import`）

| 项 | 内容 |
|---|---|
| 入口 URL | `GET/POST /import/hr/employees`、`/import/attendance/monthly`、`/import/warehouse/inventory` |
| 权限点 | **双权限**：对应模块管理权限 + `system.import`（人员 `hr.manage` / 考勤 `attendance.view_all` / 库存 `warehouse.manage`） |
| 数据表 | `users`、`attendance_records`、`inventories`、`materials` |

**核心流程与口径**

| 页面 | 唯一键 | 处理口径 |
|---|---|---|
| 人员管理 | 工号 | 已存在更新、不存在新建；新建账号登录名=工号，初始密码取 `IMPORT_DEFAULT_PASSWORD`（默认 `123456`） |
| 月度考勤 | 部门 + 姓名 + 日期 | 已存在更新、不存在新建；按文件值落库，不重算迟到/早退 |
| 库存查询 | 仓库 + 物料编码 | 已存在更新、不存在新建；规格/存放位置同步回物料档案；导入为库存快照覆盖，不生成出入库单据 |

支持 `.csv`（UTF-8/BOM/GBK）、`.xlsx`、`.xls`；模板复用各自导出文件；先全量校验再单事务写库，任一行失败整份不落库并一次列出所有错误；部门主管仍受数据权限限制。

---

## 4. 公共机制

### 4.1 软删除 + 回收站

- `app/models/mixins.py` 的 `SoftDeleteMixin` 提供 `is_deleted`；通过 SQLAlchemy 2.0 `with_loader_criteria` 在 Session 级统一过滤，列表/详情/下拉/懒加载/`Session.get` 自动排除已删除行。
- 回收站查询显式 `.execution_options(include_deleted=True)` 绕过过滤。
- 删除/恢复经 `soft_delete_service` 写 `OperationLog`（action=`delete`/`restore`），同事务提交。
- `app/utils/delete_guard.py` 引用守卫只统计未删除引用行；已软删子记录不再阻塞主记录删除。
- 唯一性由应用层只校验未删除记录，软删后可用同编码/名称重建；回收站恢复冲突时拒绝。
- 系统自动生成数据（操作日志、库存流水、通知、预警状态、权限点）不提供删除。
- 回收站共 33 个 `type_key`（`system.py` 的 `RECYCLE_REGISTRY`）。

### 4.2 数据权限收窄

见 §2.5。要点：只注入读出口、与功能权限取交集、`superadmin` 豁免、CSV 导出复用同一 `base_query`。

### 4.3 全站分页

`app/utils/pagination.py` 统一口径：

- `page` / `per_page` 由 `request.args` 读取；`per_page` 支持快捷档 10/20/50/100 与自定义 `1~200`（`MIN_PER_PAGE=1`、`MAX_PER_PAGE=200`）。
- 用户选择写入 cookie `factory_per_page`，下次进入未带 `per_page` 的页面自动沿用。
- 排序统一「创建时间倒序」：`created_at DESC`（无该字段按 `id DESC` 代理），并以 `id DESC` 兜底稳定。
- 分页条由 `_macros.html` 的 `render_pagination()` 渲染：左侧总数说明、中间页码、右侧每页条数控件。
- 一页多列表（单位/换算、聊天会话/同事、月度考勤明细、树与详情）使用独立 `page_param` / `per_page_param`，互不干扰。
- `paginate()`（Query）、`paginate_items()`（内存聚合）、`paginate_tree()` / `paginate_tree_nodes()`（树按根节点分页并保留当前页子树）分别覆盖不同数据来源。

### 4.4 批量删除统一 handler

- `app/services/bulk_delete_service.py` 的 `_HANDLERS` 由 `@register_bulk_delete(target_type, permission, label)` 注册，**共 33 类**。
- 单条与批量共用同一 handler，引用守卫/库存冲销/订单回写/日志/软删语义完全一致。
- 逐条执行、**部分成功并汇总**（成功 N / 失败 M，失败原因逐条 danger 提示），不因一条失败中断整批。
- 回收站"彻底删除"为物理删除，批量值用 `type_key:id` 复合格式并二次确认。
- 模板统一用 `_bulk_delete.html` 宏 + base.html 全选/勾选 JS；行内单条按钮通过 `form`/`formaction` 关联外层表单，避免嵌套 form。

### 4.5 弹窗录入机制

- 档案页（部门/单位/仓库/供应商/物料分类/客户/产品/工序/工艺路线/不良原因/薪资档案等）改为「列表页 + 居中 Modal 弹窗」。
- `base.html` 的 `{% block scripts %}` 通用脚本按 URL 参数 `?new=<key>` / `?edit_id=x` / `?conv_edit_id=x` 自动打开带 `data-form-modal` 的弹窗。
- 表单仍在 DOM 中（CSRF 可抓取、服务端零路由改动）；校验失败 redirect 后弹窗自然关闭并显示 flash。
- 部门管理页右侧只保留只读详情，树节点名称本身即详情入口（`?dept_id=x`）；薪资档案由行按钮 JS 填表并切换 action；物料分类「+子分类」走 `?new=category&parent_id=x` 整页重载预选父级。

### 4.6 备注列与查询

- 销售订单/发货单、采购订单/收货单、质检单、盘点单、调拨单、生产工单、出入库单列表统一增加「备注」列（多数在操作列左侧）。
- 长备注显示前 24 字 + 省略号，`title` 悬浮查看全文；Jinja 自动转义。
- 渲染统一收敛到 `_macros.html` 的 `remark_cell` 宏，空状态 `colspan` 同步更新。
- 上述列表关键词查询框把「备注」纳入搜索范围；生产工单/出入库单据补关键词查询框（工单号/产品/备注、单据号/物料/备注）。

### 4.7 树形样式与 UI 设计系统

- 部门树、文件分类树、物料分类树统一用 `app.css` 的 `.factory-tree` 样式：节点行卡片化、层级缩进虚线引导、图标、选中态左侧品牌色竖条 + 浅底高亮；维护型树行内操作按钮悬停显现（触屏常显）。
- 设计 token `--factory-*`、`--priority-*`、`--board-pie-*` 统一定义，模板不写死颜色。
- 通用宏：`status_badge`、`empty_state`、`render_field_errors`、`render_pagination`、`remark_cell`、`page_header`。
- 全站自动面包屑由 `base.html` 按 endpoint 从菜单注册表反查；表单错误红框 + 全局提交防重复；打印友好样式。
- 静态资源带自动版本号（`?v=文件修改时间`）；业务页面 `Cache-Control: no-store`。

---

## 5. 关键业务口径

### 5.1 单号规则

`app/services/document_service.py` 的 `next_doc_no(prefix, model, no_field)` 与 `inventory_service._generate_doc_no()` 统一实现：

```
单号 = 前缀 + YYYYMMDD + 当日 4 位序号（从 0001 起）
```

| 前缀 | 对象 | 单号字段 | 生成函数 |
|---|---|---|---|
| `SO` | 销售订单 | `order_no` | `sales_service.create_order_no()` |
| `DN` | 发货单 | `delivery_no` | `sales_service.create_delivery_no()` |
| `PO` | 采购订单 | `order_no` | `purchase_service.create_order_no()` |
| `RN` | 收货单 | `receipt_no` | `purchase_service.create_receipt_no()` |
| `QC` | 质检单 | `inspection_no` | `quality_service.create_inspection_no()` |
| `TK` | 盘点单 | `taking_no` | `stockops_service.create_taking_no()` |
| `TR` | 调拨单 | `transfer_no` | `stockops_service.create_transfer_no()` |
| `IN`/`OUT` | 入库/出库单 | `doc_no` | `inventory_service._generate_doc_no()` |
| `WO` | 生产工单 | `order_no` | `production.py` 的 `_generate_order_no()`（3 位序号） |

**关键口径**：生成时查询 `execution_options(include_deleted=True)`，含已删除记录，避免软删单据占用号被复用导致唯一键冲突。

### 5.2 库存联动与冲销

```mermaid
flowchart TD
    A["提交出入库/发货/收货/领料/盘点/调拨"] --> B["单事务 BEGIN"]
    B --> C["行锁 with_for_update 取库存"]
    C --> D{"出库/调出/扣减 且余量不足?"}
    D -->|"是"| E["ROLLBACK + 提示可用余量"]
    D -->|"否"| F["增减库存 + 写单据 + 写 StockLedger 流水 + 记日志"]
    F --> G["COMMIT"]
    G --> H["触发库存预警（失败隔离）"]
    I["软删除已确认单据"] --> J["反向冲销 + 追加 -R 流水"]
    K["回收站恢复"] --> L["重新入账 + 追加 -RS 流水"]
```

- 盘点差异流水单号 `{taking_no}-ADJ`，冲销/恢复分别追加 `-R`/`-RS`；调拨流水 `{transfer_no}-OUT`/`-IN` + 后缀。
- 库存不足整体回滚，单据与库存原子一致；原流水作为不可变审计保留。

### 5.3 成本计算口径（`cost_service.py`）

```
总参考工时 H_total = Σ(各工序 standard_hours) × quantity   # 倒排/产品成本
物料成本 = Σ(BOM 单件用量 × 物料最近采购价) × 数量
物料最近采购价 = 最近一张"已确认收货单"明细对应的采购订单明细单价（无则 0，标记 missing_price）
工单人工工时 = Σ(工单步骤 labor_hours > 0 取实际)；若无步骤工时，回退为 Σ(工序 standard_hours × 数量)
产品人工工时 = 工艺路线（首个启用）各工序 standard_hours 之和 × 数量
人工成本 = 人工工时 × 人工费率（cost_configs.labor_rate，元/小时）
总成本 = 物料成本 + 人工成本
单位成本 = 总成本 / 数量
```

- 全部金额服务端计算、保留 2 位；`calculate_*` 返回 dict 不写库，`save_record()` 落库为快照。
- 缺采购价按 0 计并在页面提示；不含制造费用分摊。

### 5.4 薪资计算口径（`payroll_service.py`）

```
workdays        = 当月周一~周五天数（无节假日表）
attendance_days = 当月有未删除打卡记录的工作日数（去重 work_date）
leave_days      = 当月已批准请假（status='approved'）的 days 之和
日工资          = 月基本工资 / max(1, workdays)
缺勤扣款        = 日工资 × max(0, workdays - attendance_days - leave_days)
加班费          = 加班小时 × 小时费率 × 1.5（不区分周末/节假日）
应发 gross      = 月基本工资 - 缺勤扣款 + 加班费 + 补贴 - 其他扣款
实发 net        = 应发（不含个税/社保，页面标注"人工确认口径"）
```

- 按 `(user_id, period)` upsert；`period` 格式 `YYYY-MM`。

### 5.5 L1 排产倒推口径（`scheduling_service.py`）

```
H_total          = Σ(未删除工序行的 process.standard_hours) × quantity  # 单件单工序参考工时 × 数量
D                = max(1, ceil(H_total / DAILY_CAPACITY_HOURS))        # 需要工作日数
plan_end_date    = due_date                                            # 计划完工日 = 交期原值
plan_start_date  = 从 plan_end_date（含）向前取第 D 个工作日             # 跳过周末
倒排剩余天数      = 按工作日计算 plan_start_date - today()
  >0 → "还剩 N 个工作日"；=0 → "今天最晚开工"；<0 → "已过 N 个工作日"
```

- 日产能 `DAILY_CAPACITY_HOURS` 默认 8 小时/天，可由环境变量覆盖；全局单值，不区分班组/产线。
- 人工覆盖：手工填两个计划日期后置 `plan_manual=True`，自动重算不再改写；"重新倒排"清除标记回到自动。
- 超期判定（未完工）：`due_date < today` → "已超期"；`plan_start_date <= today <= due_date` → "开工预警"；已超期优先；终态不标红。
- 边界：无交期/无工序/工时合计为 0 时计划日期留空、不标红、不伪造 1 天；交期落周末时 `plan_end_date` 保留原值但回退不计周末。

### 5.6 考勤判定口径

```
工作日：周一~周五（WORKDAYS=(0,1,2,3,4)），无节假日表
标准班次：09:00–18:00（SHIFT_START / SHIFT_END）
迟到：签到 > 上班时间 + 迟到宽限（默认 09:15）→ late_minutes > 0，day_status 含"迟到"
早退：签退 < 下班时间 - 早退宽限（默认 17:45）→ early_leave_minutes > 0，day_status 含"早退"
请假批准的时段：不计缺卡、不判迟到早退
判定结果落库，阈值调整不影响历史
```

### 5.7 工作日历工具（`time_utils.py`）

`now()`（Asia/Shanghai naive）、`fmt_dt`/`fmt_date`、`workdays_in_month(year, month)`、`prev_workday_incl()`、`prev_workday()`、`workday_diff()` 统一提供；倒排、月度考勤、薪资均复用，禁止散落 `datetime.now()`/`utcnow()`。

---

## 6. 配置与部署要点

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `SECRET_KEY` | `factory-mgmt-secret-key` | 可由环境变量覆盖 |
| `SQLALCHEMY_DATABASE_URI` | 见 `config.py` | `DATABASE_URL` 优先于 `DB_ENGINE=sqlite`，再到 MySQL 分项变量 |
| `TIMEZONE` | `Asia/Shanghai` | 全站统一本地时间 |
| `UPLOAD_FOLDER` / `MAX_CONTENT_LENGTH` | `data/uploads` / 50MB | 文件附件 |
| `AVATAR_FOLDER` / `AVATAR_MAX_BYTES` | `data/avatars` / 2MB | 头像 |
| `PREVIEW_*` | 见 §3.14 | 在线预览上限 |
| `MAX_EXPORT_ROWS` | 10000 | 单次导出/导入上限 |
| `IMPORT_DEFAULT_PASSWORD` | `123456` | 导入新建账号初始密码 |
| `DAILY_CAPACITY_HOURS` | 8 | L1 日产能（小时/工作日） |
| `SERVER_HOST` / `SERVER_PORT` / `SERVER_THREADS` | `0.0.0.0` / `5000` / `8` | Waitress 服务参数 |

部署脚本：`deploy_env.bat` / `deploy.sh`（部署）、`run_system.bat` / `run_system.sh`（运行）、`启动系统.bat` / `start.sh`（一键）。迁移 `flask db upgrade`，种子 `scripts/seed.py`（幂等）。测试基线：全量 pytest 887 项、端到端冒烟 39 项。发布包初始化请用 `scripts/seed_system.py --verify`（只含系统管理数据），`seed.py` 仅用于开发演示。

---

## 7. 授权与发布包设计

### 7.1 商务授权与系统权限的分界

- **商务授权（License）**决定“能不能用、用到什么时候、开放哪些模块”：一次性结清永久买断或分期付款按月授权 + 机器码绑定 + 离线许可文件 + 续期码；源码内置 `LICENSE_ENFORCE` 开关，到期只读降级且不锁业务数据。
- **系统权限（RBAC）**决定“登录后能做什么”：55 个 `模块.动作` 权限点、10 个内置角色、用户单部门多角色、superadmin 硬放行。
- 两者相互独立：License 由 `app/services/license_service.py` 离线校验，RBAC 由 `PERMISSION_REGISTRY` 声明；新增页面/功能须同步权限点、菜单、README 与测试。密码策略与登录失败机制属于认证安全层，不占用商务权限点。

### 7.2 发布包功能边界

| 组件 | 职责 | 入口 |
|---|---|---|
| `scripts/build_release.py` | 打包源码 + 迁移 + 配置模板 + 文档，排除业务数据与现场配置 | `dist/factory-mgmt-<version>.zip` |
| `scripts/seed_system.py --verify` | 现场初始化权限/角色/admin/班次/考勤配置/字典/FAQ，并断言业务表为空 | 首次部署执行一次 |
| `flask db upgrade` | 建立全部表结构（head `e2f3a4b5c6d7`） | 初始化种子之前 |
| `scripts/seed.py` | 开发演示种子，含业务数据 | 生产环境禁止执行 |

发布包不附带 `.env`、数据库文件、备份、上传文件与头像；业务数据由客户现场导入或日常业务产生。详细授权方案对比与组织架构分析见 `docs/项目交付与授权方案.md`。

---

*本说明书所有 URL、权限点、表名与计算口径均取自当前源码；如后续版本变更，以源码为准同步修订。*


## 本轮新增功能设计

| 模块 | 入口 | 权限点 | 服务层 | 关键口径 |
|---|---|---|---|---|
| 软件授权 | `/system/license/*` | `system.license.view/manage` | `app/services/license_service.py` | HMAC 签名 JSON、机器码绑定、到期只读、结清换永久 |
| 自定义报表 | `/report/*` | `report.view/manage` | `app/services/report_service.py` | 表/字段白名单、Core SELECT、参数绑定、5000 行上限 |
| 标签打印 | `/label/*` | `label.view/manage` | `app/services/label_service.py` | 四类对象、CODE128/QR SVG、模板尺寸排版 |
| 登录安全 | `/auth/login`、`/auth/profile` | 登录公开 | `app/utils/password_policy.py` + `app/models/user.py` | 弱口令拒绝、scrypt、失败锁定、透明度升级 |
| 过载保护 | 应用中间件 + `/system/health` | `system.log.view`（健康页） | `app/utils/overload.py` | 并发闸门 + 滑动窗口限流，503/429 错误页 |
| 数据归档 | `/system/archive*` | `system.archive.manage` | `app/services/archive_service.py` | 终态 + 保留期，`archived_at` 全局 ORM 过滤；`restore_many()` 单事务批量恢复并汇总失败项 |

所有新路由均带 `@login_required` + `@permission_required`，由 `tests/test_feature_governance.py` 自动守卫；权限点已在 README 权限总表同步。


## 12. 本轮实现变更

- `app/services/i18n_service.py`：`_sorted_keys()` 排除单字词条参与长句切分，避免未知文本被切碎；全站可见中文词条补入 `app/services/i18n_entries_ui.py`，`tests/test_i18n.py` 新增扫描断言。
- `scripts/reset_business_data.py`：按 `KEEP_TABLES` 与 `CLEAR_ORDER` 清空业务表并备份；`scripts/seed_system.py` 的 `BUSINESS_TABLES` 与之对齐（部门/单位/分类/仓库/不良原因/报表/标签模板归系统管理配置）。
- `scripts/generate_acceptance_report.py`：读取 JUnit XML 与 `MENU_REGISTRY`，输出菜单→endpoint→URL→方法→权限→测试覆盖矩阵；`tests/test_route_acceptance.py` 验收全部无参数 GET 页面无 500。
- `Dockerfile`、`docker-compose.yml`、`docker/entrypoint.sh`：非源码一体化部署；容器启动自动迁移与初始化。
- `scripts/load_test.py` 修正工单页面 URL 为 `/production/orders`，200 并发压测结果记录在 `reports/load_test_200.md`。
