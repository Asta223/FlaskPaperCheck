# 数据库设计说明书

> 适用对象：开发、DBA、实施运维  
> 适用版本：当前仓库代码（Alembic 单线性迁移链 head = `e2f3a4b5c6d7`）  
> 编写依据：本项目 `README.md`、`config.py`、`app/models/`、`migrations/versions/`、`app/utils/permissions.py`、`scripts/seed.py` 等真实源码。本文只描述代码中确实存在的表、字段、约束与命令。

---

## 1. 概述

### 1.1 系统定位

本系统是基于 Flask 的单体内网小型工厂管理系统，覆盖销售、采购、物料仓库、生产、质量、成本、薪资、组织人事、考勤、文件、站内聊天与系统管理等模块。数据库层使用 SQLAlchemy ORM + Flask-Migrate（Alembic）管理，所有模型集中在 `app/models/`，由 `app/models/__init__.py` 统一 re-export 供迁移与业务代码导入。

### 1.2 数据库选型

| 场景 | 数据库 | 库名 / 文件 | 编码 / 排序规则 | 说明 |
|---|---|---|---|---|
| 生产（当前项目正式库） | MySQL 5.5 | `FactoryManagementSystem` | `utf8mb4` / `utf8mb4_unicode_ci` | 根目录 `.env` 中 `DB_NAME=FactoryManagementSystem`；`scripts/ensure_database.py` 使用同样编码建库 |
| 测试 / 回退 / 开发 | SQLite | 项目根目录 `factory_mgmt.db` | SQLite 默认 | `DB_ENGINE=sqlite` 或“完全不配置任何 DB_*”时自动回退 |

生产库建库语句（`README.md` 与 `scripts/ensure_database.py` 口径一致）：

```sql
CREATE DATABASE IF NOT EXISTS FactoryManagementSystem
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

> MySQL 5.5 是目标版本，迁移脚本中已针对其做了兼容（详见第 2.3、5.5 节），例如 `batch_alter_table`、删除复合唯一索引前先补普通索引（避免错误 1553）。

### 1.3 配置驱动的连接方式（`config.py`）

`config.py` 在读取任何 `os.environ` 之前先以纯标准库加载项目根目录 `.env`：**真实环境变量优先级高于 `.env`**，只有 `os.environ` 中不存在某 key 时，`.env` 的值才会写入。连接串生成函数 `_build_default_db_uri()` 的优先级如下：

| 优先级 | 配置 | 生成结果 / 说明 |
|---|---|---|
| 1（最高） | `DATABASE_URL` | 直接作为 `SQLALCHEMY_DATABASE_URI` 使用，例：`mysql+pymysql://root:123@127.0.0.1:3306/FactoryManagementSystem?charset=utf8mb4` |
| 2 | `DB_ENGINE=sqlite` | `sqlite:///项目根目录/factory_mgmt.db` |
| 3 | `DB_ENGINE=mysql` 或任一 `DB_*` 分项存在 | `mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4` |
| 4（兜底） | 无任何 `DB_*` 且无 `.env` | 自动 `DB_ENGINE=sqlite`，保证零配置也能连上本地库 |

分项默认值（`config.py` 第 114–120 行）：`DB_USER=root`、`DB_PASSWORD=123`、`DB_HOST=localhost`、`DB_PORT=3306`、`DB_NAME=FactoryManagementSystem`。

其他与数据库相关的固定配置：`SQLALCHEMY_TRACK_MODIFICATIONS = False`；`TIMEZONE = 'Asia/Shanghai'`。

---

## 2. 迁移管理

### 2.1 迁移目录约定

```
migrations/
  alembic.ini          # Alembic 配置
  env.py               # 从 Flask 应用上下文取引擎与 metadata；Flask-SQLAlchemy 3.x 兼容
  script.py.mako       # 新迁移脚本模板
  README
  versions/            # 全部版本脚本，共 23 个 revision 文件
```

- `env.py` 通过 `current_app.extensions['migrate'].db` 获取引擎 URL 与 metadata，`sqlalchemy.url` 在运行时由应用配置注入，因此**迁移脚本不写死数据库连接串**。
- 新功能涉及结构变更时才由开发生成迁移脚本；已入库的脚本**不要重写/替换**，`alembic_version` 也不要手工修改。
- 迁移脚本使用 `op.batch_alter_table()` 以兼容 SQLite（SQLite 不支持直接 `DROP COLUMN` / `ALTER COLUMN`）。

### 2.2 单线性迁移链与当前 head

仓库中是**一条线性迁移链**（无分支），从旧到新如下（与 `README.md` 版本链一致；每个 revision 的 `down_revision` 已逐个核对源码）：

```text
<base>
  → d220c1496af3  初始建表（departments / roles / users / work_orders 等 16 张表）
  → a1b2c3d4e5f6  P1 增量（7 张新表 + 4 个字段 + visibility_type 扩宽）
  → b2c3d4e5f6a7  生产工序档案
  → c3d4e5f6a7b8  物料库位
  → d4e5f6a7b8c9  软删除（15 张表加 is_deleted，删 8 个唯一约束）
  → e5f6a7b8c9d0  工单质量与不良原因
  → f6a7b8c9d0e1  L1 轻量排产
  → a7b8c9d0e1f2  聊天会话隐藏
  → b7c8d9e0f1a3  工艺路线
  → b8c9d0e1f2a4  工艺路线明细软删
  → c9d0e1f2a4b5  产品档案与 BOM
  → d0e1f2a4b5c6  客户/供应商档案
  → e0f1a2b3c4d5  单位档案与换算
  → 0a1b2c3d4e5f  销售订单与发货单
  → 1b2c3d4e5f60  采购订单与收货单
  → 2c3d4e5f6071  成本核算
  → 3d4e5f607182  薪资核算
  → 4e5f6a7b8c9d0  独立质检 IQC/IPQC/OQC
  → 5f6a7b8c9d0e1  库存盘点与调拨
  → 6a7b8c9d0e1f  采购订单明细单位快照
  → 7a8b9c0d1e2f  销售订单明细单位快照
  → 8b9c0d1e2f3  发货明细产品口径发货数
  → 9c0d1e2f3a4b  用户头像字段
  → a2b3c4d5e6f7  帮助中心 FAQ 条目表
  → b3c4d5e6f7a8  国际化词条表
  → c4d5e6f7a8b9  考勤规则单例配置
  → d5e6f7a8b9c0  班次档案与员工班次
  → e6f7a8b9c0d1  加班申请单 overtime_requests
  → f7a8b9c0d1e2  密码安全与登录失败字段（users 5 列）
  → a8b9c0d1e2f3  软件授权 license_records / license_payments
  → b9c0d1e2f3a4  自定义报表 custom_reports
  → c0d1e2f3a4b5  标签打印模板 label_templates
  → d1e2f3a4b5c6  200 并发查询索引（13 个普通索引）
  → e2f3a4b5c6d7  数据归档 archived_at（8 张表）（head）
```

**当前 head：`e2f3a4b5c6d7`**（`migrations/versions/e2f3a4b5c6d7_archived_at.py`，给 8 张终态业务表增加归档标记）。完整链共 36 个 revision，单线无分支；`flask db heads` 只应输出一个 head。

### 2.3 建表顺序要点

`d220c1496af3`（初始建表）按外键依赖顺序创建：`departments` → `file_categories` → `material_categories` → `permissions` → `roles` → `warehouses` → `materials` → `role_permissions` → `users` → `attendance_records` → `chat_messages` → `factory_files` → `inventories` → `user_roles` → `work_orders` → `file_role_visibility` → `stock_documents` → `work_order_steps`。其中 `departments.leader_id → users.id` 与 `users.department_id → departments.id` 构成循环外键，迁移中使用 `use_alter=True` + 具名约束 `fk_departments_leader` 解开。

后续增量按依赖继续建表：P1（`operation_logs`、`notifications`、`stock_warning_states`、`leave_requests`、`stock_ledgers`、`conversation_reads`、`file_department_visibility`）、工序/路线、BOM、客户供应商、单位换算、销售、采购、成本、薪资、质检、盘点调拨。

### 2.4 常用命令

已激活虚拟环境时（在项目根目录执行）：

```bash
flask db upgrade       # 升级到 head（日常部署只需此命令）
flask db current       # 查看当前库版本
flask db heads         # 查看 head（应为 e2f3a4b5c6d7）
flask db history       # 查看完整迁移链
flask db downgrade <目标 revision>   # 回滚（仅排障，先备份数据库）
```

未激活虚拟环境时统一用 `venv\Scripts\python.exe -m flask db ...`（Windows）或 `venv/bin/python -m flask db ...`（Linux/macOS）。

> 注意：`flask db migrate` 只在开发新增结构变更时由开发执行；部署环境**不要重复执行**。`scripts/seed.py` 负责幂等写入权限点/角色/账号，不属于 Alembic 链。

---

## 3. 表结构总览

下表按模块列出**全部业务表与关联表**（表名来自各模型 `__tablename__` / `db.Table` 定义；`alembic_version` 由 Alembic 自动维护，未列入）。

### 3.1 用户与组织

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `users` | 员工/账号 | `id, username, employee_no, name, password_hash, department_id, avatar, is_active` | 主键 id；`username`/`employee_no` 原唯一索引已在软删迁移中删除，改由业务层只校验未删除行；`department_id → departments.id`；`avatar` 存 uuid+扩展名 |
| `departments` | 部门 | `id, name, parent_id, leader_id, sort_order, is_active` | `parent_id → departments.id`（自引用树）；`leader_id → users.id`（`fk_departments_leader`，`use_alter`） |
| `user_roles` | 用户-角色关联 | `user_id, role_id` | 复合主键；双外键分别指向 `users`、`roles` |

### 3.2 权限（RBAC）

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `roles` | 角色 | `id, code, name, is_builtin, remark` | `code` 原唯一索引已删除（软删兼容）；`is_builtin=True` 的内置角色不可删除 |
| `permissions` | 权限点 | `id, code, name, module` | `code` 数据库唯一约束保留；内容由 `scripts/seed.py` 从 `PERMISSION_REGISTRY` 幂等同步 |
| `role_permissions` | 角色-权限关联 | `role_id, permission_id` | 复合主键；双外键 |

### 3.3 考勤与请假

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `attendance_records` | 每日打卡记录 | `id, user_id, work_date, check_in_at, check_out_at, late_minutes, early_leave_minutes, day_status` | 原 `uq_attendance_user_date(user_id, work_date)` 已删除，改由业务层只校验未删除行；`user_id → users.id` |
| `leave_requests` | 请假申请 | `id, applicant_id, department_id, leave_type, start_at, end_at, days, status, approver_id` | 索引 `ix_leave_dept_status`、`ix_leave_applicant_created`；单级审批 `pending→approved/rejected` |

### 3.4 生产

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `products` | 产品档案 | `id, code, name, spec, unit, is_active, remark` | 编码/名称唯一性业务层校验（未删除行） |
| `bom_items` | 产品 BOM 明细 | `id, product_id, material_id, quantity, unit` | `uq_bom_product_material(product_id, material_id)`；`ix_bom_item_material`；`product_id → products.id ON DELETE CASCADE` |
| `processes` | 工序档案 | `id, code, name, standard_hours, sort_order, is_active` | `code`/`name` 原唯一索引已删除；被引用时拒绝删除 |
| `defect_reasons` | 不良原因 | `id, code, name, category, is_active` | 唯一性业务层校验；被质量记录引用时拒绝删除 |
| `process_routes` | 工艺路线 | `id, code, name, product_id, product_name, is_active` | 唯一性业务层校验；`product_id → products.id` |
| `process_route_items` | 工艺路线明细 | `id, route_id, process_id, seq` | `uq_process_route_item_route_seq(route_id, seq)`；`ix_process_route_item_process`；`route_id → process_routes.id ON DELETE CASCADE` |
| `work_orders` | 生产工单 | `id, order_no, product_id, product_name, customer_id, customer_name, quantity, due_date, plan_start_date, plan_end_date, priority, status` | `order_no` 数据库唯一；状态机 `pending→in_progress→completed→accepted`；多外键指向 users/products/customers/departments/defect_reasons |
| `work_order_steps` | 工单工序行项 | `id, work_order_id, process_id, name, seq, status, labor_hours` | `work_order_id → work_orders.id`；状态机 `pending→in_progress→completed` |

### 3.5 物料、单位与往来档案

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `material_categories` | 物料分类 | `id, name, parent_id, is_active` | `parent_id` 自引用树 |
| `materials` | 物料档案 | `id, code, name, spec, unit, storage_location, category_id, is_active` | `code` 原唯一索引已删除；`category_id → material_categories.id` |
| `units` | 计量单位档案 | `id, code, name, dimension, is_active` | `dimension ∈ quantity/weight/length/volume`；编码名称唯一性业务层校验 |
| `unit_conversions` | 物料单位换算 | `id, material_id, unit_id, factor` | `uq_unit_conversion_mat_unit(material_id, unit_id)` + 索引；口径：1 换算单位 = factor × 物料基本单位 |
| `customers` | 客户档案 | `id, code, name, contact, phone, address, tax_no, is_active` | 与 `suppliers` 共用抽象基类 `_PartnerBase`；编码/名称唯一性业务层校验 |
| `suppliers` | 供应商档案 | 同 `customers` | 同上 |

### 3.6 仓库、库存与流水

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `warehouses` | 仓库档案 | `id, name, location, is_active` | `name` 原唯一索引已删除；业务层只校验未删除行 |
| `inventories` | 库存 | `id, warehouse_id, material_id, quantity, warn_threshold` | `uq_inventory_wh_mat(warehouse_id, material_id)`；`quantity >= 0` 由出库校验保证 |
| `stock_documents` | 出入库单据 | `id, doc_no, doc_type, warehouse_id, material_id, quantity, handler_id, unit_id, unit_name, factor, input_quantity` | `doc_no` 数据库唯一；`doc_type ∈ in/out`；`related_order_id → work_orders.id`（领料）；`supplier_id → suppliers.id` |
| `stock_ledgers` | 库存变动流水 | `id, doc_no, doc_type, warehouse_id, material_id, quantity, before_balance, after_balance` | 索引 `ix_ledger_mat_created`、`ix_ledger_wh_type_created`、`ix_ledger_order`；**不可变审计表**，无 update/delete 路由、无 `is_deleted` |
| `stock_warning_states` | 库存预警去重状态 | `id, warehouse_id, material_id, is_low, last_notified_at` | `uq_stock_warn_wh_mat(warehouse_id, material_id)`；低位只推一次 |

### 3.7 销售、采购与经营闭环

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `sales_orders` | 销售订单 | `id, order_no, customer_id, customer_name, delivery_date, status, total_amount` | `order_no` 唯一；状态 `pending/partial/shipped/cancelled`；金额服务端计算 |
| `sales_order_items` | 销售订单明细 | `id, order_id, product_id, product_name, unit_name, quantity, unit_price, amount, shipped_qty` | `ix_so_item_order`、`ix_so_item_product`；`order_id → sales_orders.id ON DELETE CASCADE` |
| `delivery_notes` | 发货单 | `id, delivery_no, sales_order_id, warehouse_id, status` | `delivery_no` 唯一；`draft/confirmed` |
| `delivery_note_items` | 发货明细 | `id, delivery_id, sales_order_item_id, product_name, material_id, quantity, order_quantity, stock_doc_id` | `ix_dn_item_delivery`、`ix_dn_item_order_item`；`stock_doc_id → stock_documents.id` 精确关联出库单 |
| `purchase_orders` | 采购订单 | `id, order_no, supplier_id, supplier_name, delivery_date, status, total_amount` | `order_no` 唯一；状态 `pending/partial/received/cancelled` |
| `purchase_order_items` | 采购订单明细 | `id, order_id, material_id, material_name, unit_name, quantity, unit_price, received_qty` | `ix_po_item_order`、`ix_po_item_material`；`order_id → purchase_orders.id ON DELETE CASCADE` |
| `purchase_receipts` | 收货单 | `id, receipt_no, purchase_order_id, warehouse_id, status` | `receipt_no` 唯一；`draft/confirmed` |
| `purchase_receipt_items` | 收货明细 | `id, receipt_id, purchase_order_item_id, material_id, quantity, stock_doc_id` | `ix_pr_item_receipt`、`ix_pr_item_order_item`；`stock_doc_id → stock_documents.id` |
| `cost_configs` | 成本参数 | `id, labor_rate, remark, updated_by, updated_at` | 单行配置，`get_or_create()` 取/建 |
| `cost_records` | 成本记录 | `id, scope, target_id, target_name, quantity, material_cost, labor_cost, total_cost, unit_cost, missing_price` | `ix_cost_record_target(scope, target_id)`；成本快照，不随参数变化 |
| `salary_profiles` | 员工薪资档案 | `id, user_id, monthly_base, hourly_rate` | `ix_salary_profile_user`；一人一条 |
| `salary_records` | 月度薪资单 | `id, user_id, period, attendance_days, leave_days, overtime_pay, gross_pay, net_pay` | `uq_salary_user_period(user_id, period)`、`ix_salary_record_period(period)` |
| `inspection_orders` | 质检单 | `id, inspection_no, type, source_type, material_id, product_id, work_order_id, result, defect_reason_id` | `inspection_no` 唯一；`ix_inspection_order_no`、`ix_inspection_type_result`；`type ∈ iqc/ipqc/oqc` |
| `inspection_items` | 检验项目明细 | `id, inspection_id, item_name, standard, measured, result` | `inspection_id → inspection_orders.id ON DELETE CASCADE`；**不软删**，随主单物理替换 |
| `stocktakings` | 盘点单 | `id, taking_no, warehouse_id, taking_date, status` | `taking_no` 唯一；`ix_stocktaking_no`；`draft/confirmed` |
| `stocktaking_items` | 盘点明细 | `id, taking_id, material_id, book_qty, actual_qty, diff_qty` | `taking_id → stocktakings.id ON DELETE CASCADE`；账面数服务端读取 |
| `stock_transfers` | 调拨单 | `id, transfer_no, from_wh_id, to_wh_id, material_id, quantity, unit_id` | `transfer_no` 唯一；`ix_stock_transfer_no`；两仓外键同事务 |

### 3.8 文件、聊天与系统

| 表名 | 中文名 | 主要字段 | 关键约束 |
|---|---|---|---|
| `file_categories` | 文件分类 | `id, name, parent_id, is_active` | `parent_id` 自引用树 |
| `factory_files` | 工厂文件 | `id, name, stored_filename, file_ext, size_bytes, visibility_type, uploaded_by` | `visibility_type ∈ all/roles/departments`；磁盘名 uuid；`stored_filename` 不入唯一约束 |
| `file_role_visibility` | 文件-角色可见关联 | `file_id, role_id` | 复合主键；双外键 |
| `file_department_visibility` | 文件-部门可见关联 | `file_id, department_id` | 复合主键；双外键 |
| `chat_messages` | 站内私聊消息 | `id, sender_id, receiver_id, content, is_read` | `ix_chat_receiver_read`、`ix_chat_pair_time`；`sender/receiver → users.id` |
| `conversation_reads` | 会话已读位点 | `id, user_id, peer_id, last_read_message_id, is_hidden, updated_at` | `uq_conversation_read_user_peer(user_id, peer_id)`；未读按 `id > 位点` 精确计算 |
| `operation_logs` | 全局操作日志 | `id, operator_id, module, action, target_type, target_id, summary, ip` | 3 个索引；**只读**，仅 `log_service.log_operation()` 追加，无编辑/删除路由 |
| `notifications` | 站内通知 | `id, receiver_id, notif_type, title, content, link_url, is_read` | `ix_notif_receiver_read(receiver_id, is_read, created_at)`；当前承载 `stock_warning` |

---

## 4. 核心表字段详表

以下 15 张表的字段以模型源码为准（类型、可空、默认值、含义均逐字对照 `app/models/`）。通用说明：所有模型均有自增主键 `id`（Integer, NOT NULL）；`is_deleted`（Boolean, NOT NULL, DEFAULT 0, 有索引）来自 `SoftDeleteMixin`；`created_at`（DateTime, NOT NULL, DEFAULT `now()`）见第 5 节。表中省略 `id` 与 `is_deleted`，除非该表特殊。

### 4.1 `users` 员工/账号

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `username` | String(64) | 否 | 无 | 登录名（业务层校验未删除行唯一） |
| `employee_no` | String(32) | 否 | 无 | 工号（业务层校验未删除行唯一） |
| `name` | String(64) | 否 | 无 | 真实姓名 |
| `email` | String(120) | 是 | 无 | 邮箱 |
| `phone` | String(20) | 是 | 无 | 手机号 |
| `avatar` | String(128) | 是 | 无 | 头像磁盘文件名（uuid+扩展名，存 `data/avatars`，空则用默认头像） |
| `password_hash` | String(256) | 否 | 无 | 密码哈希（Werkzeug `generate_password_hash`） |
| `position` | String(64) | 是 | 无 | 岗位 |
| `department_id` | Integer FK | 是 | 无 | 单部门归属 → `departments.id` |
| `hire_date` | Date | 是 | 无 | 入职日期 |
| `leave_date` | Date | 是 | 无 | 离职日期 |
| `is_active` | Boolean | 否 | True | 离职=停用（停用后拒绝登录） |
| `created_at` | DateTime | 否 | `now()` | 创建时间 |

### 4.2 `departments` 部门

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `name` | String(64) | 否 | 无 | 部门名称 |
| `parent_id` | Integer FK | 是 | 无 | 上级部门，空为根（自引用树） |
| `leader_id` | Integer FK | 是 | 无 | 部门负责人 → `users.id` |
| `sort_order` | Integer | 否 | 0 | 排序号 |
| `is_active` | Boolean | 否 | True | 停用 |

### 4.3 `roles` 角色

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `code` | String(32) | 否 | 无 | 编码（superadmin/leader/keeper/producer/staff/archivist 及 seller/buyer/accountant/quality） |
| `name` | String(64) | 否 | 无 | 中文名称 |
| `is_builtin` | Boolean | 否 | False | 内置角色不可删除 |
| `remark` | String(200) | 否 | `''` | 备注 |

### 4.4 `attendance_records` 打卡记录

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `user_id` | Integer FK | 否 | 无 | 员工 → `users.id` |
| `work_date` | Date | 否 | 无 | 打卡日期 |
| `check_in_at` | DateTime | 是 | 无 | 签到时间 |
| `check_out_at` | DateTime | 是 | 无 | 签退时间 |
| `late_minutes` | Integer | 否 | 0 | 迟到分钟数（服务端判定落库） |
| `early_leave_minutes` | Integer | 否 | 0 | 早退分钟数 |
| `day_status` | String(16) | 否 | `'normal'` | 日状态短码，逗号分隔组合：`normal/late/early/late,early/absent/leave` |

### 4.5 `leave_requests` 请假申请

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `applicant_id` | Integer FK | 否 | 无 | 申请人 |
| `department_id` | Integer FK | 是 | 无 | 申请时所属部门（冗余便于过滤） |
| `leave_type` | String(32) | 否 | 无 | 事假/病假/年假/调休/其他 |
| `start_at` / `end_at` | DateTime | 否 | 无 | 起止时间 |
| `days` | Float | 否 | 0 | 天数/时长 |
| `reason` | String(500) | 否 | `''` | 事由 |
| `status` | String(16) | 否 | `'pending'` | `pending/approved/rejected` |
| `approver_id` | Integer FK | 是 | 无 | 审批人 |
| `approved_at` | DateTime | 是 | 无 | 审批时间 |
| `approve_comment` | String(500) | 否 | `''` | 审批意见 |
| `created_at` | DateTime | 否 | `now()` | 创建时间 |

### 4.6 `work_orders` 生产工单

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `order_no` | String(32) | 否 | 无 | 单号 `WO+日期+序号`，数据库唯一 |
| `product_name` | String(128) | 否 | 无 | 产品名称快照 |
| `product_id` | Integer FK | 是 | 无 | 关联产品档案 |
| `customer_id` / `customer_name` | Integer FK / String(128) | 是 / 否 | 无 / `''` | 客户关联与名称快照 |
| `quantity` | Integer | 否 | 1 | 数量 |
| `due_date` | Date | 是 | 无 | 交期 |
| `plan_start_date` / `plan_end_date` | Date | 是 | 无 | 计划开工/完工日（L1 倒排，`plan_end_date=交期`） |
| `priority` | String(10) | 否 | `'normal'` | `high/normal/low`（仅展示/排序） |
| `plan_manual` | Boolean | 否 | False | 人工覆盖标记，True 时自动重算不改写计划日期 |
| `leader_id` / `related_department_id` | Integer FK | 是 | 无 | 负责人 / 归属部门（数据权限） |
| `status` | String(20) | 否 | `'pending'` | 状态机四态 |
| `remark` | String(500) | 否 | `''` | 备注 |
| `created_by` / `created_at` | Integer FK / DateTime | 否 | 无 / `now()` | 创建人 / 创建时间 |
| `output_qty` / `good_qty` / `defect_qty` | Integer | 否 | 0 | 成品/良品/不良数量（良品+不良=成品） |
| `yield_rate` / `defect_rate` | Float | 否 | 0 | 良率/不良率（%），服务端计算 |
| `defect_reason_id` | Integer FK | 是 | 无 | 不良原因（不良数量大于 0 时必填） |
| `quality_remark` | String(500) | 否 | `''` | 质量备注 |
| `quality_recorded_at` / `quality_recorded_by` | DateTime / Integer FK | 是 | 无 | 质量记录时间/人 |

### 4.7 `work_order_steps` 工单工序

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `work_order_id` | Integer FK | 否 | 无 | 所属工单 |
| `process_id` | Integer FK | 是 | 无 | 引用工序档案（历史可空） |
| `name` | String(128) | 否 | 无 | 工序名快照 |
| `seq` | Integer | 否 | 1 | 顺序号 |
| `status` | String(20) | 否 | `'pending'` | `pending/in_progress/completed` |
| `operator_id` | Integer FK | 是 | 无 | 操作人 |
| `started_at` / `finished_at` | DateTime | 是 | 无 | 开始/完成时间 |
| `labor_hours` | Float | 否 | 0 | 消耗工时（小时，可手工修正） |
| `remark` | String(255) | 否 | `''` | 备注 |

### 4.8 `stock_documents` 出入库单据

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `doc_no` | String(32) | 否 | 无 | 单据号 `IN/OUT` 前缀，数据库唯一 |
| `doc_type` | String(8) | 否 | 无 | `in=入库 / out=出库` |
| `warehouse_id` / `material_id` | Integer FK | 否 | 无 | 仓库 / 物料 |
| `quantity` | Integer | 否 | 无 | 折算后基本单位数量（大于 0） |
| `handler_id` / `created_by` | Integer FK | 否 | 无 | 经手人 / 创建人 |
| `related_order_id` | Integer FK | 是 | 无 | 关联工单（领料用） |
| `supplier_id` | Integer FK | 是 | 无 | 关联供应商（入库常用） |
| `unit_id` / `unit_name` / `factor` / `input_quantity` | FK / String(32) / Float / Integer | 是 / 否 / 是 / 是 | 无 / `''` / 无 / 无 | 录入单位与换算快照；`quantity` 始终为基本单位口径 |
| `remark` | String(255) | 否 | `''` | 备注 |
| `created_at` | DateTime | 否 | `now()` | 创建时间 |

### 4.9 `stock_ledgers` 库存流水

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `doc_no` | String(32) | 否 | 无 | 单据号 |
| `doc_type` | String(8) | 否 | 无 | `in/out` |
| `warehouse_id` / `material_id` | Integer FK | 否 | 无 | 仓库 / 物料 |
| `quantity` | Integer | 否 | 无 | 变动数量（正数，方向看 `doc_type`） |
| `before_balance` / `after_balance` | Integer | 否 | 0 | 变动前/后余额 |
| `related_order_id` / `handler_id` | Integer FK | 是 | 无 | 关联工单 / 经手人 |
| `remark` | String(255) | 否 | `''` | 摘要 |
| `created_at` | DateTime | 否 | `now()` | 变动时间 |

### 4.10 `sales_orders` 销售订单

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `order_no` | String(32) | 否 | 无 | 单号 `SO+日期+序号`，唯一 |
| `customer_id` / `customer_name` | Integer FK / String(128) | 是 / 否 | 无 / `''` | 客户关联与名称快照 |
| `order_date` / `delivery_date` | Date | 是 | 无 | 下单/交货日期 |
| `status` | String(16) | 否 | `'pending'` | `pending/partial/shipped/cancelled` |
| `total_amount` | Numeric(12,2) | 否 | 0 | 订单金额（服务端按明细计算） |
| `remark` | String(500) | 否 | `''` | 备注 |
| `created_by` / `created_at` | Integer FK / DateTime | 否 | 无 / `now()` | 创建人/时间 |

### 4.11 `purchase_orders` 采购订单

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `order_no` | String(32) | 否 | 无 | 单号 `PO+日期+序号`，唯一 |
| `supplier_id` / `supplier_name` | Integer FK / String(128) | 是 / 否 | 无 / `''` | 供应商关联与名称快照 |
| `order_date` / `delivery_date` | Date | 是 | 无 | 下单/预计到货日期 |
| `status` | String(16) | 否 | `'pending'` | `pending/partial/received/cancelled` |
| `total_amount` | Numeric(12,2) | 否 | 0 | 订单金额 |
| `remark` | String(500) | 否 | `''` | 备注 |
| `created_by` / `created_at` | Integer FK / DateTime | 否 | 无 / `now()` | 创建人/时间 |

### 4.12 `cost_records` 成本记录

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `scope` / `target_id` / `target_name` | String(16) / Integer / String(128) | 否 | 无 | `work_order/product`、目标 id、名称快照 |
| `quantity` | Integer | 否 | 1 | 核算数量 |
| `material_cost` / `labor_cost` | Numeric(12,2) | 否 | 0 | 物料成本 / 人工成本 |
| `total_cost` / `unit_cost` | Numeric(12,2) | 否 | 0 | 总成本 / 单位成本 |
| `missing_price` | Boolean | 否 | False | 是否存在缺采购价的物料 |
| `remark` | String(500) | 否 | `''` | 备注 |
| `calculated_by` / `calculated_at` | Integer FK / DateTime | 是 / 否 | 无 / `now()` | 核算人/时间 |

### 4.13 `salary_records` 月度薪资单

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `user_id` / `period` | Integer FK / String(7) | 否 | 无 | 员工 / 薪资月份 `YYYY-MM`（复合唯一） |
| `attendance_days` / `leave_days` / `workdays` | Float / Float / Integer | 否 | 0 | 出勤天数 / 请假天数 / 当月应出勤工作日 |
| `base_salary` | Numeric(12,2) | 否 | 0 | 基本工资 |
| `overtime_hours` / `overtime_pay` | Float / Numeric(12,2) | 否 | 0 | 加班小时 / 加班费（`×1.5`） |
| `allowance` / `deduction` | Numeric(12,2) | 否 | 0 | 补贴 / 其他扣款 |
| `gross_pay` / `net_pay` | Numeric(12,2) | 否 | 0 | 应发合计 / 实发（人工确认口径，未含个税社保） |
| `remark` | String(500) | 否 | `''` | 备注 |
| `created_by` / `created_at` | Integer FK / DateTime | 是 / 否 | 无 / `now()` | 创建人/时间 |

### 4.14 `inspection_orders` 质检单

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `inspection_no` | String(32) | 否 | 无 | 单号 `QC+日期+序号`，唯一 |
| `type` | String(8) | 否 | `'iqc'` | `iqc/ipqc/oqc` |
| `source_type` / `source_name` | String(16) / String(128) | 否 | `'other'` / `''` | 来源类别与单号快照 |
| `material_id` / `material_name` | Integer FK / String(128) | 是 / 否 | 无 / `''` | 被检物料与名称快照 |
| `product_id` / `product_name` | Integer FK / String(128) | 是 / 否 | 无 / `''` | 被检产品与名称快照 |
| `work_order_id` / `supplier_id` | Integer FK | 是 | 无 | 关联工单 / 供应商 |
| `inspection_date` | Date | 否 | 无 | 检验日期 |
| `result` | String(10) | 否 | `'pending'` | `pending/pass/fail`，由明细自动汇总 |
| `inspector_id` / `defect_reason_id` | Integer FK | 是 | 无 | 检验员 / 不良原因（不合格必填） |
| `remark` | String(500) | 否 | `''` | 备注 |
| `created_by` / `created_at` | Integer FK / DateTime | 否 | 无 / `now()` | 创建人/时间 |

### 4.15 `factory_files` 工厂文件

| 字段 | 类型 | 可空 | 默认值 | 含义 |
|---|---|---|---|---|
| `name` / `original_filename` | String(200) | 否 | 无 | 显示名 / 原始文件名 |
| `stored_filename` | String(128) | 否 | 无 | 磁盘存储名（uuid+扩展名） |
| `file_ext` | String(16) | 否 | `''` | 扩展名 |
| `size_bytes` | Integer | 否 | 0 | 文件大小（字节） |
| `category_id` | Integer FK | 是 | 无 | 文件分类 |
| `visibility_type` | String(16) | 否 | `'all'` | `all/roles/departments`（P1 迁移由 String(10) 扩宽） |
| `uploaded_by` | Integer FK | 否 | 无 | 上传人 |
| `created_at` | DateTime | 否 | `now()` | 上传时间 |
| `is_active` | Boolean | 否 | True | 停用=软删 |

---

## 5. 公共约定

### 5.1 软删除

- 所有“用户可新增”的数据删除时只置 `is_deleted=True`，数据库记录保留；页面、列表、下拉、详情、关联展示一律看不到已删除记录。
- 实现位于 `app/models/mixins.py`：通过 SQLAlchemy 2.0 `do_orm_execute` 事件 + `with_loader_criteria` 在 Session 级统一过滤 **SELECT**（Query / select / `Session.get` / 关联懒加载均覆盖），不干扰 Core SQL 与写入。
- 回收站（`system.recycle`）等需要看到已删除数据的查询，显式加 `.execution_options(include_deleted=True)` 绕过全局过滤。
- 管理员在「系统管理 → 回收站」恢复（`system.recycle_restore`）或彻底删除（`system.recycle_purge`，物理删除）。
- `d4e5f6a7b8c9` 迁移一次性给 15 张表加了 `is_deleted`：`users, departments, roles, processes, work_orders, work_order_steps, material_categories, materials, warehouses, stock_documents, file_categories, factory_files, attendance_records, leave_requests, chat_messages`；之后新增的软删表（如 `units`、`unit_conversions`、销售/采购/质检/盘点调拨等）在建表时直接带该列。
- 单据类软删有库存副作用：出入库单删除时反向冲销库存、回收站恢复时重新入账；盘点/调拨已确认单据同理；库存不足会拒绝删除并提示可用余量。

### 5.2 不可变表

`stock_ledgers`（库存流水）与 `operation_logs`（操作日志）是**只追加审计表**：无 `is_deleted`、无编辑/删除路由。绕过单据直接改 `Inventory` 不产生流水（约定边界）。

### 5.3 时间戳与本地时间

- 带时间语义的表统一有 `created_at`（DateTime, NOT NULL, DEFAULT `now()`）；部分表另有 `updated_at`（如 `conversation_reads`、`cost_configs`、`salary_profiles`）。
- 所有时间字段存**本地时间（Asia/Shanghai，naive datetime）**，取当前时间一律走 `app/utils/time_utils.py` 的 `now()`，禁止散落 `datetime.now()` / `utcnow()`；`config.py` 中 `TIMEZONE='Asia/Shanghai'` 仅作声明。
- 迁移脚本不运行于 Flask app context，历史数据初始化用 SQL `CURRENT_TIMESTAMP`（见 P1 迁移的已读位点初始化）。

### 5.4 单号唯一性

以下单据号/单号保留**数据库唯一约束**（系统生成、不接受手工重复）：`work_orders.order_no`（WO）、`stock_documents.doc_no`（IN/OUT）、`sales_orders.order_no`（SO）、`delivery_notes.delivery_no`（DN）、`purchase_orders.order_no`（PO）、`purchase_receipts.receipt_no`（RN）、`inspection_orders.inspection_no`（QC）、`stocktakings.taking_no`（TK）、`stock_transfers.transfer_no`（TR）、`permissions.code`。另有业务唯一约束：`uq_inventory_wh_mat`、`uq_unit_conversion_mat_unit`、`uq_salary_user_period`、`uq_bom_product_material`、`uq_process_route_item_route_seq`、`uq_stock_warn_wh_mat`、`uq_conversation_read_user_peer`。

### 5.5 唯一键与软删除的冲突处理

- 迁移 `d4e5f6a7b8c9` 删除了 7 个“业务唯一”索引/约束：`users.username`、`users.employee_no`、`roles.code`、`processes.code`、`processes.name`、`materials.code`、`warehouses.name`，以及 `attendance_records.uq_attendance_user_date`。唯一性改由**业务层只校验未删除记录**，从而软删后允许重建同编码/名称的数据。
- 删除 MySQL 5.5 上的复合唯一索引前，必须先补一个普通索引（如 `ix_attendance_records_user_id`），否则 DROP INDEX 报错误 1553（复合唯一索引同时充当外键引用索引）。
- 仍保留数据库唯一键的表，恢复时必须先校验是否已被未删除记录占用：`system.recycle_restore` 的 `_restore_conflict()` 对工单/出入库单会连已删除记录一起检查（系统生成单号不允许任何重复），其余按业务字段校验；`attendance_records` 单独校验“该员工当天是否已有未删除打卡”。
- `units` / `unit_conversions` / `customers` / `suppliers` / `products` / `processes` 等的编码/名称唯一性均为**应用层口径（只查未删除行）**。
- 特例：物料换算关系 `uq_unit_conversion_mat_unit(material_id, unit_id)` 仍存在——删除换算为软删，之后对同物料/同单位重新新增时**自动恢复并更新原软删行**，避免占用唯一键导致 500；极端并发冲突兜底为友好提示。

---

## 6. 核心实体关系图

```mermaid
erDiagram
    departments ||--o{ users : "department_id"
    departments ||--o{ departments : "parent_id"
    departments ||--o| users : "leader_id"
    users ||--o{ user_roles : ""
    roles ||--o{ user_roles : ""
    roles ||--o{ role_permissions : ""
    permissions ||--o{ role_permissions : ""
    users ||--o{ attendance_records : "user_id"
    users ||--o{ leave_requests : "申请人/审批人"
    departments ||--o{ leave_requests : "department_id"
    users ||--o{ work_orders : "负责人/创建人"
    departments ||--o{ work_orders : "related_department_id"
    customers ||--o{ work_orders : "customer_id"
    products ||--o{ work_orders : "product_id"
    work_orders ||--o{ work_order_steps : "work_order_id"
    processes ||--o{ work_order_steps : "process_id"
    processes ||--o{ process_route_items : "process_id"
    process_routes ||--o{ process_route_items : "route_id"
    products ||--o{ process_routes : "product_id"
    products ||--o{ bom_items : "product_id"
    materials ||--o{ bom_items : "material_id"
    material_categories ||--o{ materials : "category_id"
    materials ||--o{ unit_conversions : "material_id"
    units ||--o{ unit_conversions : "unit_id"
    warehouses ||--o{ inventories : "warehouse_id"
    materials ||--o{ inventories : "material_id"
    warehouses ||--o{ stock_documents : "warehouse_id"
    materials ||--o{ stock_documents : "material_id"
    work_orders ||--o{ stock_documents : "related_order_id"
    stock_documents ||--o{ stock_ledgers : "doc_no"
    customers ||--o{ sales_orders : "customer_id"
    sales_orders ||--o{ sales_order_items : "order_id"
    products ||--o{ sales_order_items : "product_id"
    sales_orders ||--o{ delivery_notes : "sales_order_id"
    delivery_notes ||--o{ delivery_note_items : "delivery_id"
    sales_order_items ||--o{ delivery_note_items : "sales_order_item_id"
    delivery_note_items ||--o| stock_documents : "stock_doc_id"
    suppliers ||--o{ purchase_orders : "supplier_id"
    purchase_orders ||--o{ purchase_order_items : "order_id"
    materials ||--o{ purchase_order_items : "material_id"
    purchase_orders ||--o{ purchase_receipts : "purchase_order_id"
    purchase_receipts ||--o{ purchase_receipt_items : "receipt_id"
    purchase_receipt_items ||--o| stock_documents : "stock_doc_id"
    users ||--o{ salary_profiles : "user_id"
    users ||--o{ salary_records : "user_id"
    warehouses ||--o{ stocktakings : "warehouse_id"
    stocktakings ||--o{ stocktaking_items : "taking_id"
    materials ||--o{ stocktaking_items : "material_id"
    warehouses ||--o{ stock_transfers : "from_wh_id / to_wh_id"
    materials ||--o{ inspection_orders : "material_id"
    products ||--o{ inspection_orders : "product_id"
    work_orders ||--o{ inspection_orders : "work_order_id"
    inspection_orders ||--o{ inspection_items : "inspection_id"
    file_categories ||--o{ factory_files : "category_id"
    users ||--o{ factory_files : "uploaded_by"
    roles ||--o{ file_role_visibility : ""
    factory_files ||--o{ file_role_visibility : ""
    departments ||--o{ file_department_visibility : ""
    factory_files ||--o{ file_department_visibility : ""
    users ||--o{ chat_messages : "sender_id / receiver_id"
    users ||--o{ conversation_reads : "user_id / peer_id"
    users ||--o{ operation_logs : "operator_id"
    users ||--o{ notifications : "receiver_id"
```

> 图中“/”表示同一实体上的多个外键，例如 `stock_transfers` 同时引用两个仓库；关联表（如 `user_roles`）以中间实体形式给出。

---

## 7. 备份与恢复

> 本项目仓库内没有备份脚本；以下命令为按本项目库名/编码给出的**运维建议**，执行前请按现场 MySQL 账号与路径调整。

### 7.1 生产库备份（MySQL 5.5）

```bash
# 全库逻辑备份（InnoDB 推荐 --single-transaction 在线一致性快照）
mysqldump -uroot -p \
  --single-transaction --routines --events --triggers \
  --default-character-set=utf8mb4 \
  FactoryManagementSystem > backup_$(date +%F).sql

# 只备份表结构（无数据）
mysqldump -uroot -p --no-data --default-character-set=utf8mb4 \
  FactoryManagementSystem > schema_$(date +%F).sql
```

`--single-transaction` 适用于 InnoDB；若表含 MyISAM 则需改用 `--lock-tables`。建议在业务低峰执行并异地保存备份文件。

### 7.2 恢复

```bash
# 先确认目标库编码一致
mysql -uroot -p -e "CREATE DATABASE IF NOT EXISTS FactoryManagementSystem \
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# 恢复（覆盖导入）
mysql -uroot -p --default-character-set=utf8mb4 \
  FactoryManagementSystem < backup_2026-12-01.sql
```

恢复后执行校验：

```bash
flask db current     # 应显示 e2f3a4b5c6d7，与 alembic_version 一致
python scripts/seed.py   # 幂等补全权限点/角色/账号（不会覆盖已有业务数据）
python scripts/smoke_test.py  # 注意该脚本强制 DB_ENGINE=sqlite，见第 7.4 节
```

### 7.3 SQLite 回退库

SQLite 库文件为项目根目录 `factory_mgmt.db`。备份可直接复制文件（建议先停止服务或确认无写入）：

```bash
cp factory_mgmt.db factory_mgmt.db.bak
```

恢复时停服后覆盖文件，再 `flask db current` 校验版本。注意 SQLite 与 MySQL 之间不能直接互换数据文件，跨库迁移见 `scripts/migrate_sqlite_to_mysql.py`（该脚本为一次性历史脚本，硬编码目标 `factory_mgmt` 库与空密码，且表清单未覆盖 P3 新增表，使用前必须按现场情况修改）。

### 7.4 注意事项

1. **库名大小写**：MySQL 在 Linux 上库名/表名大小写敏感，在 Windows 上通常不敏感；`.env` 中 `DB_NAME=FactoryManagementSystem` 必须与现场建库名**完全一致**，否则报 `Unknown database` 或 `Table doesn't exist`。
2. **编码**：建库、备份、恢复统一 `utf8mb4` / `utf8mb4_unicode_ci`，连接串带 `?charset=utf8mb4`，避免中文乱码。
3. **版本一致**：`alembic_version` 必须与 head `e2f3a4b5c6d7` 一致；不要手工改该表，也不要对已应用 revision 重新生成脚本。
4. **软删数据也在备份内**：备份包含 `is_deleted=1` 的历史行与回收站可恢复数据；彻底删除（`purge`）后不可恢复，需靠备份找回。
5. **文件与头像不在数据库**：数据库只存文件名（文件 `stored_filename`、头像 `avatar`），实际文件位于 `data/uploads/` 与 `data/avatars/`（可由 `.env` 的 `UPLOAD_FOLDER` / `AVATAR_FOLDER` 覆盖）。**备份必须同时打包这两个目录**，否则恢复后文件/头像打不开。
6. **冒烟脚本强制 SQLite**：`scripts/smoke_test.py` 第 8 行直接 `os.environ['DB_ENGINE']='sqlite'`，按“单次/新库”设计；它验证的是 SQLite 路径，不能替代对生产 MySQL 的验证。生产验证请按部署手册的验证清单逐项检查。

---

## 8. 发布包与初始化数据边界

### 8.1 表结构来源

发布包不带数据库文件，表结构由 `migrations/` 全量迁移脚本建立：现场执行 `flask db upgrade` 后得到当前 head `e2f3a4b5c6d7` 的完整 schema。当前模型元数据共 61 张表（含多对多关联表），正式库建议 MySQL 5.5+ / utf8mb4；SQLite 仅供开发验证，跨版本约束变更处不支持 ALTER。

### 8.2 系统管理初始化数据

`scripts/seed_system.py` 只写入以下表，且全部幂等：

| 表 | 初始化内容 | 实测新增 |
|---|---|---|
| `permissions` | 来自 `PERMISSION_REGISTRY` 的权限点 | 55 |
| `roles` / `role_permissions` | 10 个内置角色及权限矩阵 | 10 |
| `users` | 仅 `admin` 超管（初始密码 admin123，首登改密） | 1 |
| `shifts` | 白班、夜班档案 | 1 次播种调用 |
| `attendance_configs` | 单例考勤规则，按 `config.py` 默认值建行 | 1 |
| `translation_entries` | 内置词条 + 页面采集词条 | 2397 |
| `faq_items` | 操作手册 SOP 问答（21 分类） | 79 |

重复执行时新增数均为 0；FAQ 按问题判重，不覆盖管理员编辑过的答案。

### 8.3 明确不初始化的数据

部门、员工（admin 除外）、产品/BOM、物料/分类/单位、客户/供应商、仓库/库存/流水、工单/工序、考勤记录、请假/加班申请、销售/采购/成本/薪资/质检单据、文件与聊天消息等**业务表在发布包初始化后必须为空**。`scripts/seed_system.py --verify` 会逐表断言，发现业务数据直接报错退出。

操作日志 `operation_logs` 是系统审计数据，初始化过程本身会写入 FAQ 导入日志，因此不计入“业务表为空”的校验范围。

### 8.4 开发演示与生产交付的区别

| 脚本 | 用途 | 是否写入业务数据 |
|---|---|---|
| `scripts/seed.py` | 开发/演示：权限、角色、超管 + 示例部门/员工/物料/仓库/工单 | 是 |
| `scripts/seed_system.py` | 生产交付：仅系统管理初始化数据 | 否 |
| `scripts/seed_faq.py` / `scripts/seed_i18n.py` | 单独补 FAQ / 字典（已包含在 seed_system 中） | 否 |

发布包构建：`python scripts/build_release.py`，产物在 `dist/`，源码、迁移与系统初始化脚本齐全，不含 `.env`、数据库文件、备份与任何业务数据。


## 本轮新增表与字段

| 对象 | 变更 | 说明 |
|---|---|---|
| `license_records` | 新表 | 许可编号、客户、类型（perpetual/monthly）、机器码、签发/到期日、模块、并发上限、合同/已收金额、状态、签名、已见最大日期 |
| `license_payments` | 新表 | 分期付款流水（期间、金额、登记时间、操作人） |
| `custom_reports` | 新表 | 报表定义：主表、关联/字段/条件/排序 JSON、最大行数、创建人，支持软删除 |
| `label_templates` | 新表 | 标签模板：业务对象、编码类型、标题、字段 JSON、尺寸、字号、默认标记，支持软删除 |
| `users` | 5 个新列 | `password_changed_at` / `failed_login_count` / `locked_until` / `last_login_at` / `last_login_ip` |
| 8 张终态业务表 | `archived_at` | 工单/销售/采购/质检/请假/加班/薪资/考勤，默认查询排除归档行 |
| 13 个索引 | 性能优化 | 高频状态+时间、编码、日期与外键组合索引，兼容 MySQL 5.5 |

密码策略与登录失败机制的状态落在 `users` 的上述 5 列，策略阈值（最小长度、有效期、失败次数、锁定时长）由 `config.py` 环境变量配置，不新增表。过载保护（并发上限、IP 限流分桶）为进程内计数器，同样不落库；管理员通过 `/system/health` 查看。

归档过滤与软删除过滤同在 `app/models/mixins.py` 的 `do_orm_execute` 事件中；需要查看归档行时加 `.execution_options(include_archived=True)`。


## 表数据分类口径

- 系统管理/基础配置表（初始化后保留）：`users`、`roles`、`permissions`、`role_permissions`、`user_roles`、`departments`、`shifts`、`attendance_configs`、`cost_configs`、`units`、`material_categories`、`file_categories`、`defect_reasons`、`warehouses`、`translation_entries`、`faq_items`、`license_records`、`license_payments`、`operation_logs`、`custom_reports`、`label_templates`。
- 业务数据表（发布包初始化或现场清理后必须为空）：其余 40 张表，包括工单/工序、考勤、请假加班、销售采购、库存流水与盘点调拨、成本薪资、质检、文件可见性、聊天与通知等；软删除记录也包含在内，回收站不单独保留业务行。
- 口径由 `scripts/seed_system.py::BUSINESS_TABLES` 与 `scripts/reset_business_data.py::KEEP_TABLES/CLEAR_ORDER` 共同维护，两边必须一致。
