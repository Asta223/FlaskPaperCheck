# 项目长期记忆：小型工厂管理系统（原 FlaskPaperCheck 查重系统改造）

## 强制约定（用户明确要求）
- **每更新一个功能点，必须同步更新 README.md**，确保描述文档时刻是最新版（功能清单/权限点/菜单/测试数/迁移 head/依赖/部署步骤等随改动同步）。这是硬性要求，任何交付都不得遗漏 README 同步。
- **新增页面/功能必须检查两件事：权限 + README 同步**（用户 2026-12-03 明确要求）。已固化为自动守卫 `tests/test_feature_governance.py`（6 项）：① 每个路由必须带 `@login_required` 或 `@permission_required`，公开入口须在 `PUBLIC_ENDPOINTS` 白名单登记；② `@permission_required`/菜单引用的权限码必须在 `PERMISSION_REGISTRY`；③ 新增权限点必须同步 README「权限点总表」（46 项）。README 有「新增页面/新功能的交付检查清单」6 条（权限守卫/权限注册+README 同步/菜单登记/功能清单/国际化/测试）。今后每次新增功能跑该测试即为自动兜底。
- **国际化边界**：系统配置类数据（角色/部门/分类/单位/仓库/工序/不良原因/文件分类/班次及系统标签）用 `|ct` / `config_text()` 整条精确匹配翻译，配置只维护一次、译文在字典里填一次；业务数据（人名、客户/供应商/产品/物料、备注、文件名、FAQ 问答）保持原文，禁止用 `|tr` 片段翻译业务数据。

## 多班次与按时段排产（2026-12-03，迁移 head `e6f7a8b9c0d1`，测试 829）
- 加班申请单：新表 `overtime_requests`，权限 `attendance.overtime.apply`/`attendance.overtime.approve`（seed 随请假权限自动授予）；待我审批 `/attendance/leave/approvals?kind=leave|overtime` 双栏；跨天 22:00–06:00 计 8h；批准后可自动带入薪资单当月加班小时。迁移 `e6f7a8b9c0d1` 已应用 MySQL。
- 用户 4 项口径：可自定义多班次 / 夜班跨天按上班日归集 / 管理员在员工档案指定班次 / 排程排到具体上班时段跳过休息。
- 核心：`app/models/shift.py`（软删）+ `app/services/shift_service.py`（work_windows 扣休息、capacity_hours、judge_clock 按完整 datetime、resolve_check_out_work_date 跨天归日、seed 白/夜班）+ `app/services/scheduling_windows_service.py`（build_time_slots 跳过周末 + build_suggestion_by_windows，纯函数与 L2 并列，原 build_suggestion 不动）。
- User.shift_id（空=默认白班）；4 路由 `system.shift_list/new/edit/delete` 复用 `system.attendance.manage`，菜单【系统管理→班次设置】指 `/system/shifts`；旧单例 `/system/attendance-config` 保留为白班快捷设置且 save_settings 同步白班。
- 排程路由：session 状态加 `shift_id`，`_l2_build` 优先按时段排、无时段回退按天；模板显示班次工作时段/HH:MM 起止/休息不排产。产能白班 8h、夜班 7.5h。
- 坑：MySQL 5.5 TEXT 列无 server_default；时段排程必须跳周末；钉住工序无视容量压入目标日才制造超载；FAQ 加 NIGHT_* 占位符；shift 走回收站与 config_i18n。迁移已应用 MySQL（备份 backups/before_shifts_20261203.sql）。

## 项目现状（2026-10-23 改造完成）
- 原"论文查重系统"业务已**全量拆除**（paper/history 蓝图、similarity/doc2vec/爬虫/语料库、旧模型 Paper/CheckRecord/AlgorithmConfig/ReferencePaper 全删）。
- 现为**小型工厂管理系统**：单体 Flask + Jinja2 + Bootstrap5（CDN），服务端渲染，中文界面，内网部署。
- 交付基线：git commit `c9c27e5`。SOP 全流程（PRD→架构→实现→QA 2 轮）闭环，测试 137 项全过。

## 架构要点
- Flask 2.2.5 + Flask-SQLAlchemy 3.0.5 + Flask-Login + Flask-WTF(CSRFProtect) + Flask-Migrate。requirements 仅 7 个依赖（无任何 ML 重依赖）。
- 10 个蓝图：auth(/auth)、main(/ 工作台)、hr(/hr 人员+部门)、rbac(/rbac)、attendance、production、material、warehouse、files、chat。
- 模型/forms 拆包：`app/models/`（10 文件，18 张业务表）、`app/forms/`；服务层 `app/services/`（inventory_service 出入库同事务+行锁回滚、attendance_service、chat_service）；`app/utils/`（permissions/menu/time_utils）。
- RBAC：权限点 `模块.动作` 两级，PERMISSION_REGISTRY 唯一声明，@permission_required + superadmin 硬放行；菜单经 MENU_REGISTRY + context_processor 按权限过滤。6 内置角色，用户单部门、可多角色。
- 时间约定：全部存本地时间 Asia/Shanghai（naive），统一走 `app/utils/time_utils.now()`。
- 迁移：单一初始迁移 `factory_mgmt_init`（旧 6 个迁移已删除重建）。
- 聊天：一对一消息 + AJAX 轮询（13s 未读角标，/chat/api/unread、/chat/api/messages?after_id 增量、/chat/api/read 已豁免 CSRF——QA 已评估接受）。

## P1 增量（2026-11-17 完成，git 4e2e83b）
- 16 条 P1 需求全部交付：请假审批/迟到早退、部门数据权限、领料关联、库存流水与预警、文件部门可见/检索/预览、聊天分页与精确未读、全局操作日志、CSV 导出（人员/考勤/库存）。
- 新增 7 张表（18→25）：LeaveRequest/StockLedger/OperationLog/Notification/StockWarningState/ConversationRead/file_department_visibility；新增 7 权限点（14→21）；新增 system 第 11 蓝图。
- 关键约定：数据权限收窄集中在 utils/data_scope.py + 各蓝图 base_query 出口，superadmin 豁免；文件部门可见以 models/file.py 的 can_view() 为准（父部门授权→子部门可见）；未读按 id>位点计数；day_status 逗号短码、统计按分钟字段。
- 重要事故已修复：.gitignore 曾误伤 app/models/ 导致模型从未入库，现已改为 `/models/` 并纳入 13 个模型文件；后续任何交付务必用 git archive 干净检出验证。
- 文档：docs/PRD-P1.md、docs/ARCHITECTURE-P1.md（配套 -P1 mermaid 图）；测试 212 用例（P0 98 + P1 65 + QA 独立 49）。

## 数据库：MySQL 5.5 + FactoryManagementSystem 库（2026-11-18）
- 应用当前正式跑在本机 MySQL 5.5 的 `FactoryManagementSystem` 库（utf8mb4_unicode_ci），root/123。Windows 下 MySQL 5.5 会把库名内部存储为小写 `factorymanagementsystem`，用驼峰名连接完全正常。`.env` 已设 `DB_ENGINE=mysql` + DB_HOST=127.0.0.1 + DB_NAME=FactoryManagementSystem；切回 sqlite 只需把 DB_ENGINE 改回 sqlite（SQLite 原库备份为 `factory_mgmt.db.bak_sqlite_20261118_0200`）。
- 2026-11-18 晚按用户要求把原带空格库 `factory manager` 改名为 `FactoryManagementSystem`：先 mysqldump 完整备份到 `backups/factory_manager_before_rename_20261118.sql`（backups/ 已被 gitignore），再用单条 `RENAME TABLE` 移动 26 张表（实测 MySQL 5.5 跨库 rename 会自动把 44 个 InnoDB 外键引用更新到新库），逐表核对 574 行数据后 DROP 旧库。`.env`、`scripts/seed_test_data.py`、`.env.example` 中库名已同步更新。
- MySQL 5.5 装在 `C:\Program Files (x86)\MySQL\MySQL Server 5.5`，服务名 MySQL(Auto)，曾因 datadir 缺 mysql 系统库报 1067，已修复（备份+复制系统库）。迁移脚本 `scripts/migrate_sqlite_to_mysql.py` 保留可复用（目标仍是旧 factory_mgmt 库）。
- 启动服务/改服务配置需管理员权限（主理人执行环境非管理员，需用户在管理员终端操作）。

## 配置加载（2026-11-18 BugFix，git f3b36be）
- `config.py` 顶部纯标准库 `_load_dotenv()` 自动读取项目根 `.env`（零新增依赖，env 变量优先于 .env）；本地 `.env` 设 DB_ENGINE=sqlite 且已 gitignore 不入库。
- 无任何 DB_* 配置且无 .env 时回退 sqlite（原默认 MySQL）；显式 DATABASE_URL / DB_ENGINE=mysql / 任意 DB_* 分项均照常走 MySQL。VS Code Flask 扩展启动无需手动 set 环境变量。
- Flask CLI 会提示安装 python-dotenv，可忽略（config.py 自行加载）。

## P2 增量（2026-11-18 完成，git ca89bf9 起）
- 工序主数据/消耗工时/领料余量强校验；仓库档案 CRUD + 物料库位；全量软删除 + 管理员回收站（用户最终口径：删除=页面隐藏、数据库保留，不物理删）。
- 软删除统一在 `app/models/mixins.py`（16 表 is_deleted + Session 级 with_loader_criteria 全局过滤），恢复走 `app/services/soft_delete_service.py`；回收站 `system.recycle` 仅 superadmin（/system/recycle）。
- 关键坑：MySQL 5.5 复合唯一索引被外键借用，删前必须补普通索引；业务唯一性改为应用层只校验未删除记录；单测中 `db.session.get()` 因身份映射会返回已软删对象，应断言 `.is_deleted` 而非 `is None`。
- 迁移 d4e5f6a7b8c9 已应用 MySQL（15 表 + 回收站权限）；全量测试 **274 passed**。
- P2-5 多格式预览：`app/services/file_preview_service.py`（图片/PDF 内联；txt/csv/docx/xlsx/xls 内容级解析；doc/ppt 提示页），Jinja2 自动转义 + 大小/行列上限；依赖 python-docx/openpyxl/xlrd（xlwt 仅测试）。
- P2-6 工单质量：`WorkOrder.can_run_steps` 只认 in_progress，待开始/终态锁定工序流转与工时；质量数量/良率/不良率由 `record_quality()` 服务端计算；不良原因独立表 `defect_reasons` + `production.defect_reason.manage` 权限，引用守卫 + 回收站。迁移 e5f6a7b8c9d0 已应用 MySQL。

## 4 项修复（2026-11-18，曾随重置丢失后已恢复）
- 回收站硬删除：管理员可从回收站"彻底删除"(purge_record 扫全库外键，可空 FK 置 NULL、不可空已软删子记录递归删，写 purge 日志)；禁止删当前登录账号。工序新增/编辑表单 action 修复(原来 POST 打到只读列表路由报 Method Not Allowed)。工序被未完结工单引用时禁止编辑/删除/停用(unfinished_order_refs + _guard_process_locked)。进行中工单的工序禁止删除。

## L1 轻量排产（2026-11-22，commit 9742717）
- 定位：只算日期+只做提醒，不含 L2 有限产能排程/甘特、L3 APS、BOM。文档 docs/PRD-L1-Scheduling.md + docs/ARCHITECTURE-L1-Scheduling.md。
- WorkOrder 加 4 字段：plan_start_date/plan_end_date(Date可空)、priority(String10,normal/high/low,仅展示不参与计算)、plan_manual(Boolean,人工覆盖标记)。config 加 DAILY_CAPACITY_HOURS=8(环境变量可覆盖)。
- `app/services/scheduling_service.py` 7 纯函数(duck typing 不 import models、today 可注入、apply_plan 不 commit)；`time_utils.py` 加 6 个工作日函数(周一~周五无节假日)。
- 倒排口径：H=ΣProcess.standard_hours×quantity；D=max(1,ceil(H/日产能))；end=交期原值(落周末保留但回退跳周末)；start=从交期向前(含)第D工作日。无交期/无工时留空不伪造；交期已过照常倒排只标红。人工覆盖：两日期非空即人工(plan_manual=True)、清空即解除；超期「已超期」优先「开工预警」，仅未完工标红、不改状态机。
- **两个必守触发点**：step_new/step_delete 成功后必调 apply_plan(建单无工序,漏则计划永远为空,且尊重 plan_manual)；重新倒排 `POST /orders/<id>/plan/recalculate` 走 base_order_query 数据权限、仅未完结、production.manage。
- 领料单位显示：Material.unit 本就存在，领用表格/弹窗/出入库单列表补 `doc.material.unit` + api_stock 返回 unit。
- 迁移 f6a7b8c9d0e1(down=e5f6a7b8c9d0)已应用 MySQL；测试 342 passed(test_l1_scheduling 57 + test_issue_unit_display)。

## 分支污染事故与恢复（2026-11-22）
- 事故：分支被污染重置(旧论文代码+6 旧迁移被 merge，其中 a1b2c3d4e5f6_add_reference_paper 与工厂链撞车导致双 head)，未提交改动全丢。
- **救援关键**：reflog 悬空提交 `00a6aa0` 完整保留 L1+单位修复，先 `git branch recover-l1 00a6aa0` 钉住防 GC，再原样检出恢复；清理 25+4 个论文残留文件。已提交 commit 9742717 固化，工作区干净。
- **坑**：MySQL alembic_version 已是 f6a7b8c9d0e1、4 字段已存在，重建迁移必须复用同 revision id，**绝不 stamp/upgrade/改 alembic_version**。QA 验证连 MySQL 时注意外层 app context 的 REPEATABLE READ 旧快照看不到嵌套 context 新插行，需独立 context 提交退出后再请求。/warehouse/doc_list 是 endpoint 名，真实 URL 是 /warehouse/docs。

## P3 经营闭环（2026-11-24 全部交付，六模块收官）
- 定位：补齐「接单→采购→生产→质检→进出存→算成本/薪资」闭环，**仍非完整 ERP**（不做总账/应收应付核销/发票/MRP/APS）。文档 docs/PRD-P3.md + docs/ARCHITECTURE-P3.md。
- 提交序：`c8a89b1` UI 地基 → `529e97c` 销售 → `f4c6eda` 采购 → `519e595` 成本 → `eb2ba30` 薪资 → `9737c43` 质检 → 盘点调拨（待提交）。测试数 406→412→417→421→426→432→441。
- 新增 11 权限点（共 41）：sales/purchase/cost/payroll/quality 各 view+manage，`warehouse.stocktake`；新增 4 内置角色 seller/buyer/accountant/quality（共 10）。菜单新增销售/采购/成本/薪资/质量五个顶层组，物料仓库追加盘点单/调拨单。
- 新表 15 张：sales 4、purchase 4、cost 2、payroll 2、quality 2、stockops 3。迁移链 head `5f6a7b8c9d0e1`（0a1b2c3d4e5f→1b2c3d4e5f60→2c3d4e5f6071→3d4e5f607182→4e5f6a7b8c9d0→5f6a7b8c9d0e1），**MySQL 已 upgrade 到 head**；升级前备份 `backups/before_p3_20261124.sql`。
- 通用口径：单号前缀 SO/DN/PO/RN/QC/TK/TR + YYYYMMDD + 4 位当日序号，`next_doc_no(prefix, model, no_field)` 查含已删除记录防重号。名称/单位/换算系数一律存快照；金额服务端计算。
- 库存联动：销售发货扣、采购收货加、盘点按差异调、调拨两仓同事务增减。全部复用 `apply_stock_document` 或 `stockops_service._apply_delta`（行锁+StockLedger）；软删反向冲销、回收站恢复重新入账，库存不足回滚并提示余量。单据精确关联用 `DeliveryNoteItem.stock_doc_id` / `PurchaseReceiptItem.stock_doc_id`，不要靠备注模糊匹配。
- 成本核算：BOM 用量 × 最近采购价 × 数量；工时优先 WorkOrderStep.labor_hours，否则工序标准工时。薪资：出勤天数+已批准请假+工作日折算缺勤扣款，加班×1.5，实发为人工确认口径未含个税社保。质检：明细判定自动汇总（任一 fail→fail），不合格必须选不良原因。
- UI P0/P1/P2 全量落地：`app/static/app.css` design token、24 模板空状态宏、offcanvas 双容器共用菜单、防重复提交、Ctrl+K、打印样式、看板条形图、工作台重组、长表格治理、聊天体验。坑：base.html JS 注释文字会被测试扫描，不能出现「校验失败」等敏感文案；模板注释不能出现「搜索/筛选」（统一叫「查询」）。
- 坑：system.py recycle_restore 内不要重复 `from app.models.material import Material` 局部导入，否则同函数后续引用报 local variable referenced before assignment。

## 用户头像（2026-12-01）
- `users.avatar` 存 uuid+扩展名；文件在 `data/avatars/`（gitignored，`AVATAR_FOLDER` 可覆盖），读取走 `/auth/avatar/<filename>` 登录 + 文件名白名单；默认头像 `app/static/avatar-default.svg`。
- 统一 URL 口径 `app/utils/avatar.py::avatar_url/default_avatar_url`，无 request context 时返回站内相对路径（Flask 2.2 无 SERVER_NAME 时 `url_for` 会抛 RuntimeError）。
- 个人资料页用 `form_type` 区分改密/上传两张表单；聊天会话、同事列表、标题、消息气泡（含轮询/分页 JS）全展示头像；`ChatMessage.to_dict()` 带 `sender_avatar`。
- 迁移 `9c0d1e2f3a4b` 已应用 MySQL；头像功能交付时全量 563 passed。

## 全站分页（2026-12-01）
- 统一工具 `app/utils/pagination.py`：`get_page/get_per_page`（URL > cookie `factory_per_page` > 20，1~200）、`paginate_latest`（created_at DESC，无字段 id DESC）、`paginate_items`、`paginate_tree`、`paginate_tree_nodes`、`PageSlice`。
- 宏 `render_pagination(pagination, endpoint, page_param='page', per_page_param='per_page')` 支持每页下拉 10/20/50/100 + 自定义输入；base.html JS 联动并写 cookie；一页多列表必须用独立参数名。
- 全量 36 个数据页已接入；树按根节点分页并保留子树；聊天消息保留游标加载，首屏/API limit 走 `msg_per_page`，不再取 10 万条；看板图表全量、卡片当前页。
- 无 created_at 的模型（Material/Category/Department/Role/Warehouse/Inventory/SalaryProfile 等）统一用 id DESC 作创建顺序代理。
- 全量测试 **581 passed**（分页专项 15 项）。

## 批量删除（2026-12-01）
- 统一入口 `/system/bulk-delete`，`app/services/bulk_delete_service.py` 注册 33 类 handler（单条与批量共用）；模板宏 `_bulk_delete.html` + base.html 全选 JS。
- 口径：逐条执行、部分成功并汇总失败原因；handler 保留全部守卫/冲销/日志；回收站用 `type_key:id` 复合值；聊天会话只隐藏、消息仅本人撤回。
- 坑：列表加勾选列后所有 `colspan` 和按单元格索引断言的旧测试需同步 +1（`test_list_remark_columns`、`test_issue_unit_display`）。
- 行内单条按钮用 `form`/`formaction` 关联外层批量表单，禁止嵌套 form；chat 动态消息 checkbox 后要调用 `window.syncBulkForm()`。

## 验证命令
- 全量：`DB_ENGINE=sqlite venv/Scripts/python.exe -m pytest tests -q`（当前 829 passed；迁移 head `e6f7a8b9c0d1`）
- 冒烟：`venv/Scripts/python.exe scripts/smoke_test.py`（39 项，**须先删库重建再跑**，非幂等）

## 约定
- DB 环境变量驱动（DATABASE_URL 或 DB_* 分项），`DB_ENGINE=sqlite` 时用根目录 `factory_mgmt.db`；生产建议 MySQL。
- 种子：`scripts/seed.py`——admin/admin123（超管，首登改密），示例账号 leader1/keeper1/producer1/staff1/arch1 密码 123456。
- 测试：`tests/`（conftest 提供 client/login/get_csrf 夹具 + 7 模块 98 用例）+ `scripts/smoke_test.py`（39 项）。venv 已含 pytest。跑法：`venv/Scripts/python.exe -m pytest tests -q`。
- 文档：`docs/PRD.md`、`docs/ARCHITECTURE.md`（含类图/时序图 mermaid 文件）。
- 已知决策：无自助注册（管理员建号）；P0 出入库单物料/单；请假审批/群聊/BOM/节假日考勤规则均留 P1/P2。
