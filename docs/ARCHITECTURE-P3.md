# 架构增量：P3 经营闭环 + UI 设计系统

> 版本 v1.0 ｜ 2026-11-23 ｜ 与 `docs/ARCHITECTURE.md` / `PRD-P3.md` 配套

## §1 共享契约（所有模块必须遵守）

### 1.1 权限点（新增 12 个，注册在 `app/utils/permissions.py`）

| 中文分组 | 权限码 | 说明 | 目录 |
|---|---|---|---|
| 销售管理 | `sales.view` | 销售订单/发货查看 | sales,keeper,leader |
| 销售管理 | `sales.manage` | 销售订单/发货维护 | sales,leader |
| 采购管理 | `purchase.view` | 采购订单/收货查看 | purchase,keeper,leader |
| 采购管理 | `purchase.manage` | 采购订单/收货维护 | purchase,keeper,leader |
| 成本核算 | `cost.view` | 成本参数/成本记录查看 | cost,leader,producer |
| 成本核算 | `cost.manage` | 成本参数维护/重算 | cost,leader |
| 薪资管理 | `payroll.view` | 薪资档案/薪资单查看 | hr,leader |
| 薪资管理 | `payroll.manage` | 薪资档案/薪资单维护 | hr,leader |
| 质量管理 | `quality.view` | 质检单查看 | quality,producer,leader |
| 质量管理 | `quality.manage` | 质检单维护 | quality,producer |
| 仓储管理 | `warehouse.stocktake` | 盘点/调拨操作 | keeper,leader |
| 仓储管理 | `warehouse.view`（复用） | 盘点/调拨查看 | 已有 |

> 内置角色编码沿用 seed.py：`superadmin/leader/keeper/producer/staff/archivist`；新增业务角色 `sales`（销售）、`purchase`（采购）、`quality`（质检）、`cost`（成本/财务）、`hr` 复用。全部权限由 seed_roles 幂等写入。

### 1.2 菜单（`app/utils/menu.py` MENU_REGISTRY）

- 生产管理组：不动。
- 新增顶层分组：
  - `销售管理`（bi-cart）→ 销售订单 / 发货单
  - `采购管理`（bi-truck）→ 采购订单 / 收货单
  - `成本核算`（bi-calculator）→ 成本参数 / 成本记录
  - `薪资管理`（bi-cash-coin）→ 薪资档案 / 月度薪资
  - `质量管理`（bi-shield-check）→ 质检单
- 物料仓库组追加：盘点单 / 调拨单。

### 1.3 模型清单（`app/models/`，全部 `SoftDeleteMixin` 除配置/明细/流水）

| 文件 | 模型 | 表名 | 关键字段 |
|---|---|---|---|
| `sales.py` | SalesOrder | sales_orders | order_no, customer_id/name快照, order_date, delivery_date, status(pending/partial/shipped/cancelled), total_amount, remark, created_by/at |
| | SalesOrderItem | sales_order_items | order_id(FK CASCADE), product_id/name快照, quantity, unit_price, amount |
| | DeliveryNote | delivery_notes | delivery_no, sales_order_id, warehouse_id, delivery_date, status(draft/confirmed), remark, created_by/at |
| | DeliveryNoteItem | delivery_note_items | delivery_id(FK CASCADE), sales_order_item_id(nullable), material_id/name快照, quantity, unit_id/name/factor/input_quantity |
| `purchase.py` | PurchaseOrder | purchase_orders | order_no, supplier_id/name快照, order_date, delivery_date, status, total_amount, remark, created_by/at |
| | PurchaseOrderItem | purchase_order_items | order_id(FK CASCADE), material_id/name快照, quantity, unit_price, amount, received_qty |
| | PurchaseReceipt | purchase_receipts | receipt_no, purchase_order_id, warehouse_id, receipt_date, status, remark, created_by/at |
| | PurchaseReceiptItem | purchase_receipt_items | receipt_id(FK CASCADE), order_item_id(nullable), material_id/name快照, quantity, unit_id/name/factor/input_quantity |
| `cost.py` | CostConfig | cost_configs | 单行配置：labor_rate(元/小时), material_price_source(recent_purchase/bom_price), updated_by/at |
| | CostRecord | cost_records | scope(work_order/product), target_id/name快照, material_cost, labor_cost, total_cost, unit_cost, quantity, calculated_at/by |
| `payroll.py` | SalaryProfile | salary_profiles | user_id(唯一), monthly_base, hourly_rate, remark |
| | SalaryRecord | salary_records | user_id, period(YYYY-MM), attendance_days, leave_days, base, overtime_pay, allowance, deduction, Net/gross, remark, created_by/at；唯一(user_id, period) |
| `quality.py` | InspectionOrder | inspection_orders | inspection_no, type(iqc/ipqc/oqc), source_type(source_id), material_id/product_id/work_order_id(nullable), supplier_id(nullable), inspection_date, result(pass/fail/pending), inspector_id, defect_reason_id, remark, created_by/at |
| | InspectionItem | inspection_items | inspection_id(FK CASCADE), item_name, standard, measured, result(pass/fail), remark |
| `stockops.py` | Stocktaking | stocktakings | taking_no, warehouse_id, taking_date, status(draft/confirmed), remark, created_by/at |
| | StocktakingItem | stocktaking_items | taking_id(FK CASCADE), material_id/name快照, book_qty, actual_qty, diff_qty |
| | StockTransfer | stock_transfers | transfer_no, from_wh_id, to_wh_id, material_id/name快照, quantity, unit_id/name/factor/input_quantity, transfer_date, status, remark, created_by/at |

约定：
- 单号前缀 SO/DN/PO/RN/QC/TK/TR + 日期 + 4 位当日序号，生成时查询含已删除记录避免撞号。
- 名称/单位/换算系数一律存**快照**，历史不随主数据改名变化。
- 数量统一存基本单位整数（复用 unit_service 折算），单价用 `Numeric(12,2)`，金额服务端计算不信任前端。
- 用户可删主单据走软删；明细随主单据整体物理替换（编辑时），不单独暴露回收站；删已确认单据须反向冲销库存。

### 1.4 服务层（`app/services/`）

- `document_service.py`：单号生成通用函数 `next_doc_no(prefix)`；金额行计算 `line_amount(qty, price)`。
- `cost_service.py`：`calculate_work_order_cost(order)` / `calculate_product_cost(product)` —— 纯计算 + 落库，不 commit（由路由 commit）。物料单价取该物料最近采购收货单明细价（无则 0 并在页面提示"缺采购价"）；工时取 `WorkOrderStep.labor_hours`，无则取 `standard_hours×quantity`。
- `payroll_service.py`：`calculate_salary(user, period, profile)` —— 复用 AttendanceRecord（出勤天数）+ LeaveRequest（请假天数）；扣款按出勤缺勤天数 ×（月薪/应出勤日），加班/补贴/扣款由录入。
- `stock_service.py`（或复用 inventory_service）：`adjust_inventory(warehouse_id, material_id, delta, ref_type, ref_id, operator_id)` —— 带行锁的差异调整/盘点/调拨统一入口，写 `StockLedger` 流水。

### 1.5 迁移链（线性，head 从 `e0f1a2b3c4d5` 续）

| revision | 内容 |
|---|---|
| `a1c2d3e4f5a6` | 销售订单 + 发货单（4 表 + 2 权限） |
| `b2d3e4f5a6b7` | 采购订单 + 收货（4 表 + 2 权限） |
| `c3d4e5f6a7b8` | 成本核算（2 表 + 2 权限） |
| `d4e5f6a7b8c9` | 薪资核算（2 表 + 2 权限） |
| `e5f6a7b8c9d0` | 独立质检（2 表 + 2 权限） |
| `f6a7b8c9d0e1` | 盘点调拨（3 表 + 1 权限） |

> ⚠️ 上表 revision 仅为命名占位，实际编写时**按真实时间顺序取唯一 id**，严格 down_revision 串成单链；不得复用历史 id，不得手工改 alembic_version。
> MySQL 5.5 注意：复合唯一索引被外键借用时，删列/删表前先补普通索引。

### 1.6 回收站与删除守卫

- `app/routes/system.py` RECYCLE_REGISTRY 新增：sales_order / delivery_note / purchase_order / purchase_receipt / cost_record / salary_profile / salary_record / inspection_order / stocktaking / stock_transfer（配置/明细不单独进回收站）。
- `app/utils/delete_guard.py` TABLE_LABELS 补齐全部新表中文名。

## §2 UI 设计系统（`static/app.css` + 模板）

- `:root` 定义 `--factory-brand/-brand-soft/-border/-active-bg/-text/-muted` 与 `--space-1..4`，`@media print` 单独段落。
- `_macros.html`：扩展 `empty_state(text, hint, action_url, action_label)`；新增 `status_badge(code, labels, map)` 与 `render_field_errors(field)`。
- `base.html`：引入 app.css；顶栏 `navbar-toggler` + offcanvas 承载菜单；菜单区抽 `_sidebar_menu.html` 双处 include；JS 选择器由 `#sidebar` 改 class 事件委托以兼容双容器；表单 submit 防重复提交；Ctrl+K / `/` 聚焦菜单查询；品牌位 `{% block brand %}`。
- 不引入任何新前端依赖（沿用本地 Bootstrap 5 + Bootstrap Icons）。

## §3 测试策略

- 每模块一个 `tests/test_<module>.py`，复用 conftest 的 client/login/get_csrf 夹具。
- 覆盖：列表/新建/编辑/软删/状态确认、库存联动与回滚、权限 403、金额/扣款计算口径、UI 结构与文案。
- 全量回归命令：`DB_ENGINE=sqlite venv/Scripts/python.exe -m pytest tests -q`。

## §4 交付顺序

1. UI 地基四项（P0） → 2. 销售订单/发货 → 3. 采购订单/收货 → 4. 成本核算 → 5. 薪资核算 → 6. 独立质检 → 7. 盘点调拨 → 8. UI P1/P2 → 9. 全量回归 + 文档同步 + 分模块提交。
