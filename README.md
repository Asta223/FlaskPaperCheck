# 工厂管理系统

基于 Flask 的内网单机小型工厂管理系统：人员/部门/权限(RBAC)/考勤/生产/物料/仓库/文件/站内聊天。

P0 为 9 大业务模块；P1 增量已交付：请假申请与审批、迟到早退判定、部门数据权限隔离、工单领料关联、库存变动流水与预警站内推送、文件部门级可见/检索/预览、聊天历史分页与精确未读、全局操作日志、CSV 导出。详见 `docs/PRD-P1.md` 与 `docs/ARCHITECTURE-P1.md`。
P2 增量已交付：工序档案独立维护（工单只能下拉引用）、工序消耗工时记录与修正、领料库存余量显示与强校验；仓库档案完整增删改查（可逆停用/软删除/搜索），物料档案记录仓位货位并在出入库带出提示；所有用户可新增的数据均支持软删除（页面隐藏、数据库保留，管理员可在「系统管理→回收站」恢复；出入库单删除反向冲销库存、恢复时重新入账）；文件管理支持图片/PDF 内联预览及 TXT/CSV/Word(docx)/Excel(xlsx/xls) 内容级在线预览（旧版 doc/ppt 提示下载或另存新版）；待开始工单锁定工序执行（只有进行中工单可流转工序/修工时），进行中/已完成工单可记录成品数量、良品/不良数量、良率、不良率与不良原因；不良原因独立主数据维护并支持软删除/回收站恢复；生产侧不引入审批流，人事请假审批保持。详见 `docs/PRD-P2.md`。

后续增量：L1 轻量排产（交期倒排与超期/开工预警）、工艺路线、产品档案与 BOM、客户/供应商独立档案、单位档案与换算（拆箱领用）、菜单搜索、操作日志中文化及前端查询文案统一、用户头像（个人资料上传 + 聊天全场景展示）。详见 `docs/PRD-L1-Scheduling.md`、`docs/ARCHITECTURE-L1-Scheduling.md` 与提交记录。

**P3 增量（已交付完成）**：补齐经营闭环六模块——销售订单/发货单、采购订单/收货单、简单成本核算、薪资核算、独立质检单（IQC/IPQC/OQC）、库存盘点与调拨；同期落地 UI 设计系统（设计 token、表格规范、空状态统一、移动端抽屉导航、看板增强、工作台重组、表单防重复提交、长表格治理、品牌识别、聊天体验、打印样式）。详见 `docs/PRD-P3.md` 与 `docs/ARCHITECTURE-P3.md`。

**帮助中心增量（已交付）**：新增「帮助中心 / 智能客服（本地检索）」——把用户操作手册整理成结构化 FAQ 条目，用户用大白话提问即可拿到答案卡片与相关推荐；检索采用标准库实现的中文 bigram 匹配，纯本地计算、不联网、不调用大模型、零新增依赖。管理员可在后台持续维护条目，删除与恢复沿用既有软删除/回收站体系。详见 `docs/PRD-FAQ-KnowledgeBase.md` 与 `docs/ARCHITECTURE-FAQ-KnowledgeBase.md`。

**项目文档**（面向售前/实施/开发/运维/最终用户）：

| 文档 | 读者 | 内容 |
|---|---|---|
| `docs/适用范围需求文档.md` | 售前、实施、客户方 | 系统定位与"非完整 ERP"边界、适用场景、角色、模块总览、业务闭环、不适用场景 |
| `docs/功能设计说明书.md` | 开发、实施 | 权限设计、逐模块功能与 URL/权限点/数据表、公共机制、关键业务口径 |
| `docs/数据库设计说明书.md` | 开发、DBA | 选型与迁移链、全部表结构、核心表字段详表、软删除约定、ER 图、备份恢复 |
| `docs/部署操作手册.md` | 实施、运维 | 环境准备、依赖安装、配置、初始化、启动、日常运维、常见问题排查、验证清单 |
| `docs/用户操作手册.md` | 各岗位最终用户 | 快速开始、通用操作、分角色指南、典型业务流程、常见问题 |

早期设计文档（`docs/PRD*.md`、`docs/ARCHITECTURE*.md` 及 mermaid 图）记录需求与架构演进；商用合规审计见 `docs/COMPLIANCE.md`。

**P3 已交付模块**：

- **销售管理**：销售订单（客户 + 产品明细、数量/单位/单价/金额服务端计算、交期、状态）+ 发货单（关联订单、仓库出库、可分批发货）。**客户名称**：选择客户档案时由服务端注入的 id→名称映射自动带出名称并置灰，清空客户后可手工填写；提交时即使绕过页面篡改名称框，也以客户档案名称为准落库（与生产工单口径一致）。订单明细自动带出产品档案计量单位并保存为快照，历史订单不随产品单位变更而漂移；单价按该单位计，金额仍按 数量×单价 服务端计算。**同一产品可以有多行**（不同单位/单价，如个/箱分别报价），明细按唯一行索引独立保存与回填，不会因产品 id 相同而互相覆盖、导致保存成功却丢行。发货单新建页选择销售订单即**自动带出该订单未发完的产品明细**（显示订单数/已发数/未发数），可勾选多行、一单多产品同时发货，也可不选订单手工追加独立明细行；出库物料默认取产品 BOM 首个物料、出库数量按「BOM 单件用量 × 本次产品发货数」预填，均可手工修正。单位一律从单位档案选择，默认按物料/产品基本单位带出（选基本单位无需另配换算关系，选换算单位按系数折算基本单位）。**产品口径数量与物料口径数量分离**：本次发货（产品）数用于回写销售订单已发数，出库数量按物料扣减库存，避免 BOM 一产品耗多物料时订单进度虚增；服务端校验明细归属订单且不得超过未发余量。确认发货时逐行扣减库存并写流水，精确记录出库单；库存不足整体回滚；删除已确认发货单自动冲销库存、回收站恢复重新出库并回写订单发货数/状态。权限 `sales.view`/`sales.manage`，菜单【销售管理】。
- **采购管理**：采购订单（供应商 + 物料明细、金额服务端计算、交期、状态）+ 收货单（关联订单、仓库入库、可分批收货）。订单明细在物料/数量/单价之外显示**单位**，自动带出物料档案的基本单位并在保存时作为快照留存，历史订单不随物料单位变更而漂移；单价按该单位计，订购数量仍按基本单位记账与累计收货。**同一物料可以有多行**（不同单位/单价），按唯一行索引独立保存与回填，不再互相覆盖。确认收货时逐行增加库存并写流水、入库单自动带供应商；删除已确认收货单冲销入库、回收站恢复重新入库并回写订单累计收货数/状态。权限 `purchase.view`/`purchase.manage`，菜单【采购管理】。
- **成本核算**：人工费率参数配置；按工单/产品核算成本——物料成本 = BOM 用量 × 物料最近采购价 × 数量，人工成本 = 工序工时（优先工单实际工时）× 费率，输出总成本/单位成本；缺采购价时按 0 计并提示。核算结果可作为成本快照留存，历史记录不受参数变化影响。权限 `cost.view`/`cost.manage`，菜单【成本核算】。
- **薪资管理**：员工薪资档案（月薪 + 小时费率）+ 月度薪资单；复用当月打卡记录（出勤天数）与已批准请假（请假天数），按应出勤工作日折算缺勤扣款，加班费 = 加班小时 × 小时费率 × 1.5，加补贴、减扣款得应发/实发。**实发为人工确认口径，未含个税/社保**，页面明确提示。权限 `payroll.view`/`payroll.manage`，菜单【薪资管理】。
- **独立质检**：质检单支持 IQC 来料检验 / IPQC 制程检验 / OQC 出货检验，可关联采购来料、工单、产品与供应商（名称存快照，不随主数据改名变动）；每条检验项目记录标准、实测值、判定与备注，最终判定由明细自动汇总（任一不合格 → 不合格；全部合格 → 合格），**存在不合格项目时必须选择不良原因**。支持编辑时整组替换检验项目、软删除与回收站恢复。权限 `quality.view`/`quality.manage`，菜单【质量管理→质检单】，内置角色 `quality` 质检员。
- **盘点与调拨**：盘点单按仓库录入实盘数量，账面数由服务端从库存读取，确认时按差异（实盘 − 账面）调整库存并写流水；调拨单在调出仓扣减、调入仓增加，确认时同事务完成并各写一条流水，可按单位换算拆箱录入。两种单据均为“先建单、后确认”，确认前可编辑；软删已确认单据自动反向冲销，回收站恢复时重新入账，库存不足会拒绝并提示可用余量。权限复用 `warehouse.view`（查看）/ `warehouse.stocktake`（操作），菜单【物料仓库→盘点单/调拨单】。

### 界面与设计系统（P3 UI）

- 设计 token：`app/static/app.css` 统一 `--factory-*` 颜色/间距变量，并覆盖 Bootstrap `--bs-primary` / `--bs-body-bg`，全站样式从这里派生；模板不再散落硬编码颜色。
- **视觉改版 v2（宽屏桌面肉眼可见）**：顶部与左侧改为**同色深蓝导航区**——顶栏从左距 240px 起、与贯穿全高的侧栏连成一体，侧栏顶部放品牌位，避免白顶栏与深蓝侧栏的水平割裂；顶栏面包屑与右侧通知/用户为浅色文字。侧栏分组标题浅色小字 + 分隔线，当前菜单项为品牌蓝实底 + 白点；页面主标题左侧 4px 品牌竖条；卡片统一 12px 圆角与浅边框，指标卡顶部 3px 状态色；表格改为明显斑马纹（4.5%）、蓝灰粘性表头、hover 高亮、数字列等宽；侧栏宽 240px、顶栏高 60px。改版只动 CSS 与 `base.html` 结构类，不改任何业务路由与模板语义。静态快照见 `docs/ui-preview.html`。
- **布局范式 v3（对标主流后台）**：全站自动面包屑放在顶栏左侧（`base.html` 按当前 endpoint 从菜单注册表反查「首页 / 模块 / 页面」，各页面无需维护）；`page_header` 宏统一为「标题 + 副标题 + 右侧操作按钮组」；所有列表页的 GET 查询表单自动收敛为浅灰查询面板（控件、按钮尺寸统一）；`render_pagination` 改为「共 N 条记录 · 第 x/y 页 + 居右胶囊页码」。工作台重做为欢迎横幅 + 彩色图标指标卡 + 规范卡片区。上述改动集中在 CSS 与两个全局宏，72 个模板无需逐一改结构。
- 表格：细斑马纹、粘性表头、数字列等宽对齐（`tabular-nums`）、状态徽章宏 `status_badge`；统一空状态宏 `empty_state`（区分真空引导新建、查询无结果提示改条件），约 30 处表格空提示已收敛。
- **单据列表备注列**：销售订单/发货单、采购订单/收货单、质检单、盘点单、调拨单、生产工单、出入库单等列表统一增加「备注」列（多数位于「操作」列左侧，生产工单/出入库单按原列序就近插入），方便区分同客户、同金额、同日期的相似单据；长备注显示前 24 字 + 省略号，`title` 悬浮可查看全文，特殊字符由 Jinja 自动转义。渲染统一收敛到 `_macros.html` 的 `remark_cell` 宏，空状态 `colspan` 同步更新；备注字段原本已存在，本次不新增字段、不做数据库迁移。
- **单据列表备注查询**：上述单据列表的关键词查询框已把「备注」纳入搜索范围，提示同步更新为「订单号 / 客户名称 / 备注」等；生产工单、出入库单据原本只有状态/类型筛选，已补关键词查询框（工单号/产品/备注、单据号/物料/备注）。输入备注片段即可筛出对应单据，方便按区分标记快速定位。
- 导航：桌面固定侧栏 + 移动端 offcanvas 抽屉共用同一份菜单（`_sidebar_menu.html`），查询/折叠用 class 事件委托兼容双容器、折叠状态 localStorage 共享；侧栏滚动位置同样写入 localStorage，切换页面后恢复到上次位置，不再每次点击菜单都回到顶部；支持 `Ctrl+K` 或 `/` 快捷聚焦页面查询；侧栏分组主色竖条 + 当前项左边框。
- **菜单按业务流转顺序排列**（`app/utils/menu.py` 的 `MENU_REGISTRY`）：工作台 → 站内聊天（常用入口前置）→ 帮助中心（咨询问答 / FAQ维护）→ 销售（接单/发货）→ 采购（订货/收货）→ 物料仓库（基础档案/出入库/库存/盘点调拨）→ 生产（产品与工艺档案/工单/看板）→ 质量（IQC/IPQC/OQC）→ 成本（参数/重算/记录）→ 组织人事 → 考勤 → 薪资 → 文件资料 → 系统管理。组内同样按「基础档案 → 业务单据 → 查询统计」排列；新增菜单请按此口径插入。
- 表单：错误字段红框（`render_field_errors`）+ 全局提交防重复（按钮置灰并显示“提交中…”）。
- **档案页弹窗录入**：部门、单位、仓库、供应商、物料分类、客户、产品、工序、工艺路线、不良原因、薪资档案等维护页改为「列表页 + 居中 Modal 弹窗」——进入页面只看到查询区与列表，点「新增」或「编辑」才弹出录入表单，避免表单与列表平铺显得杂乱。机制：`base.html` 的 `{% block scripts %}`（位于 bootstrap 之后）通用脚本按 URL 参数 `?new=<key>` / `?edit_id=x` / `?conv_edit_id=x` 自动打开带 `data-form-modal` 的弹窗；表单仍在 DOM 中（CSRF 可抓取、服务端零路由改动），校验失败 redirect 后弹窗自然关闭并显示 flash。部门管理页右侧只保留只读详情，树节点名称本身即详情入口（`?dept_id=x`），不再重复渲染独立的「详情」按钮，行内仅保留编辑/子部门/删除；`新增根部门`/`+子部门` 走 `?new=department&parent_id=x`，编辑走 `?edit_id=x`；薪资档案无 `edit_id` 路由，由行按钮 JS 填表并切换 action；物料分类「+子分类」走 `?new=category&parent_id=x` 整页重载预选父级。新增档案页请沿用同一约定。
- **树形结构美化**：部门树（含人员管理页左侧的部门筛选树）、文件分类树、物料分类树统一使用 `app.css` 的 `.factory-tree` 通用样式——节点行卡片化、层级缩进虚线引导、文件夹/部门/标签图标、选中态左侧品牌色竖条 + 浅底高亮；维护型树另有行内操作按钮组悬停显现（触屏常显），人员管理筛选树显示人数并高亮当前部门。沿用 `--factory-*` 设计 token，模板不写死颜色。新增树形页面请复用该样式类。
- **用户头像**：个人资料页（`个人资料` 菜单 → 右上角用户）支持上传头像，图片限 PNG/JPG/JPEG/GIF/WebP、最大 2MB；上传后写操作日志，再次上传自动删除旧文件。头像文件单独存 `data/avatars/`（与文件管理的 `data/uploads/` 隔离），数据库 `users.avatar` 只存 `uuid + 扩展名`；读取走 `/auth/avatar/<filename>`，仅登录用户可访问且文件名严格白名单，阻断路径穿越与非图片文件。未上传或历史脏数据由 `app/utils/avatar.py` 统一回退到本地静态默认头像 `app/static/avatar-default.svg`（无外部 CDN）。**聊天页展示头像**：最近会话列表、同事列表、会话标题与每条消息气泡均显示发送人头像；消息轮询 API 的 `sender_avatar` 字段由服务端给出，动态加载消息同样带头像。顶栏右上角用户区及展开的下拉菜单头部也展示当前登录用户的头像（大头像 + 姓名 + 部门），无头像时同样显示本地默认头像。迁移 `9c0d1e2f3a4b` 只加一个可空列；`AVATAR_FOLDER` 可由 `.env` 覆盖，默认 `data/avatars`。
- **全量批量删除**：所有原本提供行级删除的页面（人员/部门/考勤/请假/角色/薪资档案与薪资单/生产档案/工单与工序/销售/采购/盘点调拨/仓库与出入库/物料与分类/质检/文件与分类/聊天会话与消息/回收站）都增加勾选框、全选框与「批量删除」按钮。统一入口 `/system/bulk-delete` 由 `app/services/bulk_delete_service.py` 管理 33 类注册 handler：**单条与批量共用同一 handler**，因此引用守卫、库存冲销、订单回写、日志与软删除语义完全一致；批量逐条执行、**部分成功并汇总**（成功 N 条/失败 M 条，失败原因逐条 danger 提示），不会因一条失败中断整批。回收站「彻底删除」为物理删除，批量值用 `type_key:id` 复合格式并二次确认；聊天会话批量移除仅隐藏本端入口，消息批量撤回仅发送人本人有效。模板统一使用 `_bulk_delete.html` 宏与 base.html 的全选/勾选 JS：表头提供带「全选」文字的全选框（不再重复渲染独立的「全选本页」按钮），与行勾选状态实时同步且按批量表单独立生效；批量按钮文案统一为「批量删除」（聊天场景保留「批量移除会话」「批量撤回」语义）；行内单条按钮通过 `form`/`formaction` 关联外层批量表单，避免嵌套 form。
- **全站数据页统一分页**：所有以表格、卡片、树或会话列表展示数据的页面均改为服务端分页，排序统一为「创建时间倒序」——有 `created_at` 的模型按 `created_at DESC`，没有该字段的主数据按 `id DESC` 作为创建顺序代理，并以 `id DESC` 兜底保证稳定。统一入口为 `app/utils/pagination.py`：`paginate_latest()` / `paginate()` 接 Query，`paginate_items()` 接内存聚合结果（回收站、报表明细、聊天会话与同事），`paginate_tree()` / `paginate_tree_nodes()` 对树按根节点分页并保留当前页节点的完整子树。分页条由 `_macros.html` 的 `render_pagination()` 统一渲染，**总数说明、每页条数控件、页码在同一行整体居中**（窄屏自动换行居中）；除页码外还提供**每页条数下拉（10/20/50/100）+ 自定义输入（1~200）**；下拉切换立即生效，自定义值点「应用」生效，选择写入 cookie `factory_per_page`，下次进入未带 `per_page` 的页面自动沿用。分页控件用 `div` + JS 构造 URL 跳转（**不使用 form**，避免与批量删除表单嵌套导致「应用」误触发批量删除），跳转时通过 `data-query` 保留现有查询条件并重置页码。一页多列表（单位档案的单位/换算、聊天会话/同事、月度考勤明细、树与详情）使用独立 `page_param` / `per_page_param`，互不干扰；聊天消息继续使用游标加载并复用同一每页条数口径，不再先取 10 万条再内存切片。固定摘要卡片、下拉选项、单条详情与导出接口不分页。
- **数量字段单位口径统一（所有单位都取自单位档案）**：所有涉及计量单位的录入点都从【单位档案】启用单位中选择，不再有自由文本单位。产品档案与物料档案为单位名称下拉（新增默认「个」）；**销售订单、采购订单明细的单位列也改为下拉**，默认带出产品/物料档案单位、可改选档案其他单位，保存为名称快照，服务端拒绝档案外单位；**生产工单数量旁改为只读下拉**，选择产品后自动带出；发货单、收货单、调拨单、出入库单、领料单按物料基本单位自动选中，可选已维护的换算单位；盘点明细显示物料基本单位。历史自由文本单位（如「卷」「打」）在相关编辑页作为「历史单位」兼容项保留，可随时改回档案单位。单位选项由 `app/forms/unit.py` 的 `unit_name_choices()` 统一提供并注入模板上下文，新增单位录入点必须复用该函数。库存记账口径不变，始终折算为基本单位。**物料换算关系**：口径为「1 换算单位 = 系数 × 物料基本单位」，换算单位不能与物料基本单位相同（如基本单位已是「盒」，再建「1盒=N盒」属无意义换算，页面给出反向换算提示）；删除换算为软删，之后对同物料/单位重新新增时**自动恢复并更新原软删行**，不会因数据库唯一键 `uq_unit_conversion_mat_unit` 仍被占用而报 500；极端并发冲突兜底为友好提示而非错误页。**换算录入联动**：新增/编辑换算时选中物料即自动带出该物料的基本单位（取物料档案的「单位」字段，以徽章显示），并随换算单位/系数实时预览「1 换算单位 = 系数 基本单位」，选中与基本单位相同的单位即时给出无效提示，无需跳回物料档案翻查。
- **工单优先级分色**：生产看板、工单列表的优先级徽章按 `high` / `normal` / `low` 分别使用红 / 蓝 / 绿字体色与同色系浅底边框，工单详情页优先级文本同步分色；颜色统一定义在 `app.css` 的 `--priority-*` token，模板不写死颜色。
- 其他：顶栏品牌位（`block brand`）、看板/工作台信息层级增强、打印友好样式（`@media print` 隐藏导航与按钮、跨页表头重复、A4 页边距）。
- **进度看板双图表统计**：看板顶部「工单进度统计」区左右并排——**左栏为按交期的并列柱状图**：横轴=交期（`due_date`，升序）、纵轴=工单数量，同一交期内四种状态各占一根细柱并排显示（待开始/进行中/已完成/已验收），无交期工单归入「未设交期」组；柱高按「该状态该交期工单数 ÷ 全局最大单状态工单数」换算，纵轴刻度统一且自下而上由 0 递增（顶部为最大值），数量为 0 的状态保留空位便于横向对比，交期多时绘图区可横向滚动，总数 0 时显示空提示。**右栏为状态占比饼图**：环形中心显示总工单数，配状态名/数量/占比图例；占比口径为「该状态数量 ÷ 工单总数」，服务端按 0.1% 精度用最大余数法分配，图例合计恒为 100.0%，扇区角度与图例数字一致；数量为 0 的状态不画扇区但保留图例，总数为 0 时显示友好空提示。两图与看板卡片共用同一份 `base_order_query` 结果，口径一致。宽屏（≥lg）左 7 / 右 5 并排，窄屏自动上下堆叠。四状态色（secondary/primary/success/dark）定义在 `app.css` 的 `--board-pie-*` token 中；柱状图用 CSS flex 并排、饼图用 `conic-gradient`，扇区/柱数据均由 `board()` 路由计算后传入模板，**未引入任何前端依赖**，内网离线可用。
- 未引入任何新前端依赖，沿用本地 Bootstrap 5 + Bootstrap Icons，内网离线可用。
- 静态样式带自动版本号：`app.css` 的 URL 会附加上文件修改时间（`?v=...`），样式升级后浏览器自动取新文件；业务页面统一返回 `Cache-Control: no-store, must-revalidate`（静态资源不受影响），模板/权限改动后刷新即生效。若仍看到旧界面，按 `Ctrl+F5`（Mac 为 `Cmd+Shift+R`）强制刷新即可。
- 布局快照：`python scripts/generate_ui_preview.py` 会用 admin 账号登录并生成 `docs/ui-preview.html`（工作台）、`docs/ui-preview-order-list.html`（工单列表）、`docs/ui-preview-board.html`（进度看板）、`docs/ui-preview-sales-order-form.html`（销售订单）、`docs/ui-preview-purchase-order-form.html`（采购订单）、`docs/ui-preview-workorder-form.html`（工单）、`docs/ui-preview-delivery-form.html`（发货单）、`docs/ui-preview-product-form.html`（产品档案）、`docs/ui-preview-material-form.html`（物料档案）与 `docs/ui-preview-material-edit.html`（编辑物料），样式已内联，可离线打开查看真实布局效果。

## 数据导入（CSV / Excel）

原来支持 CSV 导出的 3 个页面现在都支持导入：**人员管理**、**月度考勤**、**库存查询**。导入模板直接复用各自导出文件的字段（字段顺序可不同，必须包含全部列，多余列忽略），可从导入页面一键下载导出 CSV 作为模板。

| 页面 | 导入唯一键 | 处理口径 |
|---|---|---|
| 人员管理 | 工号 | 已存在更新，不存在新建；新建账号登录名=工号，初始密码取 `IMPORT_DEFAULT_PASSWORD`（默认 `123456`） |
| 月度考勤 | 部门 + 姓名 + 日期 | 已存在更新，不存在新建；按文件值落库，不重算迟到/早退 |
| 库存查询 | 仓库 + 物料编码 | 已存在更新，不存在新建；规格/存放位置同步回物料档案；状态须与数量/阈值一致；导入为库存快照覆盖，不生成出入库单据 |

支持 `.csv`（UTF-8/UTF-8 BOM/GBK）、`.xlsx`、`.xls`。导入先全量校验再单事务写库，任一行失败则整份文件不落库，页面一次性列出所有错误行。需要同时具备对应模块管理权限和 `system.import`（数据导入）权限；部门主管仍受部门数据权限限制。

**部署影响说明**：

- **依赖无新增**：Excel 导入所需的 `openpyxl`（读 `.xlsx`）、`xlrd`（读 `.xls`）已在 `requirements.txt`（P2 文件预览阶段引入），部署脚本安装依赖时一并装好，无需额外操作。
- **无新数据库迁移**：导入不新增表或字段（Alembic head 随后续 P3 模块推进，与本功能无关）。新增的 `system.import` 权限点由 `scripts/seed.py` 幂等写入 `permissions` 表并绑定到内置角色；部署脚本（Windows `deploy_env.bat` / Linux `deploy.sh`）第 6 步已执行 `seed.py`，全新部署和已上线环境重新执行 seed 后均会自动获得该权限，无需手工改库。
- **可选配置**：新建账号初始密码可通过 `.env` 的 `IMPORT_DEFAULT_PASSWORD` 覆盖（默认 `123456`），未配置时不改变默认行为。

## 帮助中心 / 智能客服（本地检索）

系统内嵌一套 FAQ 知识库，把 `docs/用户操作手册.md` 提炼成结构化条目（内置 28 条种子）。用户用自然语言提问，系统从已审核条目中返回答案，不生成内容、不编造操作路径。检索核心是标准库实现的中文 bigram 匹配（NFKC 归一化 + 相邻两字词组 + 英文/数字整词），按问题 0.5 / 关键词 0.3 / 答案 0.2 计算相关度，进程内缓存词条 token。**纯本地计算，不联网、不调用 LLM / 向量库 / 分词库，零新增依赖**；`requirements.txt`、`app/static/vendor/`、`docs/COMPLIANCE.md` 零变更。

### 权限点

| 权限点 | 中文名 | 授予范围 | 说明 |
|---|---|---|---|
| `help.faq.view` | 帮助中心访问 | 全员（内置角色在 `scripts/seed.py` 中统一预置） | 可进入咨询页、使用悬浮面板与两个查询接口 |
| `help.faq.manage` | FAQ知识库维护 | 仅 `superadmin`，由角色体系硬放行 | 内置角色不授予该权限，普通账号直接访问管理页返回 403 |

菜单分组为【帮助中心】，下设【咨询问答】（`help.faq.view`）与【FAQ维护】（`help.faq.manage`），按权限自动过滤；位置紧跟【站内聊天】。

### 使用说明

1. **提问**：【帮助中心 → 咨询问答】(`/help/`) 顶部输入问题后点【提问】，也可按 `Enter` 或 `Ctrl+Enter` 提交；输入法组字时按 `Enter` 不会误提交。答案卡片展示问题、分类、纯文本正文（保留换行）、相似度百分比与命中理由，下方列出相关推荐。
2. **热门与分类**：左侧按排序权重列出热门问题 Top-8，并提供按分类浏览；点热门问题或分类徽章即可直达对应内容。
3. **悬浮入口**：登录后任意页面右下角有圆形咨询按钮，点击展开轻量面板，内含提问框、热门 3 条与【打开帮助中心】链接；面板内提问展示 Top-1 摘要与相似度，点【查看完整解答】跳转完整卡片。未登录页面不显示该入口。
4. **无命中兜底**：知识库没有收录时展示固定话术与热门问题，不会空白，也不会发起任何外部请求或生成答案。

### FAQ 维护

1. 超级管理员进入【帮助中心 → FAQ维护】(`/help/admin/faqs`)，可按分类与启用状态查询，列表按创建时间倒序分页。
2. 点【新增】或行内【编辑】打开弹窗表单，维护问题、答案、分类、关键词、排序权重和启用状态；问题不能重复，同一问题已存在时会给出提示。停用条目不进入检索与热门列表。
3. 单条删除与勾选后的【批量删除】走同一套软删除处理：页面立即隐藏，数据库保留，操作写入操作日志；批量删除逐条执行并汇总“成功 N 条 / 失败 M 条”。
4. 误删条目到【系统管理 → 回收站】(`/system/recycle`) 按“FAQ条目”类型查找并恢复；恢复后管理列表与帮助中心检索同时生效。

### 种子脚本

首次部署并迁移完成后执行一次：

```bash
venv\Scripts\python.exe scripts\seed_faq.py
```

脚本按问题判重：已存在的条目直接跳过，**不会覆盖管理员后续编辑过的答案、分类或权重**；重复执行不产生重复数据。时间字段由模型默认值提供，无需手工填写。示例账号执行 `scripts/seed.py` 后已具备帮助中心访问权限，FAQ 维护权限只给超级管理员。

## 技术栈

- Flask 2.2+ 应用工厂 + Flask-SQLAlchemy + Flask-Login + Flask-WTF + Flask-Migrate
- Bootstrap5（**本地托管**，非 CDN）+ Jinja2 服务端渲染，中文界面
- 数据库：MySQL（当前项目库 `FactoryManagementSystem`，见根目录 `.env`）/ SQLite（开发验证，`DB_ENGINE=sqlite`）

## 第三方组件与商用合规

- **合规结论**：全部依赖为 MIT / BSD / Apache / CC0 / ZPL 等宽松协议，**明确允许商用闭源与接单交付**，无 GPL/AGPL/LGPL 传染性协议、无 GLM/大模型组件。完整审计清单见 `docs/COMPLIANCE.md`。
- **前端**：Bootstrap 5.3.0 + Bootstrap Icons（MIT / SIL OFL），本地放在 `app/static/vendor/`，无 CDN 外链、无数据外传。
- **已清理**：旧论文查重系统遗留的 ML 技术栈（43 个包，含 LGPL-2.1 的 gensim、torch、transformers 等），源码早已不引用，已全部从 venv 卸载；另清除了论文库脚本 `setup.sql`、旧 DB 备份、2378 个孤立上传文件（保留数据库在用的 5 个）、空 `services/` 包与 Python 缓存；清理后全量测试仍通过，当前基线 614 passed。
- **帮助中心合规口径**：FAQ 检索只用 Python 标准库（`unicodedata` / `re`），`requirements.txt`、`app/static/vendor/` 与 `docs/COMPLIANCE.md` 全部零变更；无外网请求、无大模型或向量库调用，内网离线可用。
- **维护约定**：新增依赖只允许宽松协议，禁止 GPL/AGPL/SSPL 及大模型 SDK；改动依赖或前端 vendor 时必须同步更新 `docs/COMPLIANCE.md` 与本段。
- **代码注释规范**：注释只描述"是什么/为什么"，不写开发阶段编号（`P0/P1/P2/P3`）、架构章节号或验收项编号；不保留纯装饰性分隔线，业务约束并入对应函数/类的 docstring；数据库字段的 `comment=` 文本是入库数据，按正常业务描述维护。已对全量源码做统一清理。

## 部署与运行（Windows / Linux / macOS）

项目把“部署”和“运行”拆开，同时保留一键入口。Windows 用 bat，Linux/macOS 用 shell 脚本：

| 平台 | 文件 | 用途 |
|---|---|---|
| 通用 | `部署命令.txt` | 手工顺序执行的命令清单（含 Windows 与 Linux 两套） |
| Windows | `deploy_env.bat` | 双击部署，不启动服务 |
| Windows | `run_system.bat` | 双击运行并打开默认浏览器 |
| Windows | `启动系统.bat` | 双击先部署再运行 |
| Linux/macOS | `deploy.sh` | 部署，不启动服务 |
| Linux/macOS | `run_system.sh` | 运行并尝试打开默认浏览器 |
| Linux/macOS | `start.sh` | 先部署再运行 |

### 1. 部署环境（一次性）

双击 `deploy_env.bat`，或按 `部署命令.txt` 中的顺序手工执行。脚本会自动：

- 没有 `venv` 时创建虚拟环境；
- 安装/更新 `requirements.txt` 依赖（含 Waitress）；
- 没有 `.env` 时从 `.env.example` 复制；
- 调用 `scripts/ensure_database.py` 确保 MySQL 库存在（SQLite 配置自动跳过）；
- 执行 `flask db upgrade`；
- 执行 `scripts/seed.py` 写入权限点、角色和账号（幂等）。

部署成功后窗口提示 `Environment is ready`，**不会启动服务**。

### 2. 日常运行

双击 `run_system.bat`。它会打开一个命令行窗口，用 Waitress 启动服务，并自动用默认浏览器打开：

- 本机：`http://127.0.0.1:5000`
- 局域网其他电脑：`http://<命令行打印的本机IP>:5000`

停止服务：在该窗口按 `Ctrl+C`，或直接关闭窗口。

### 3. 一键入口

双击 `启动系统.bat` 等价于先运行 `deploy_env.bat`，再运行 `run_system.bat`。服务由 **Waitress** 提供，不是 Flask 调试服务器；`run.py` 仅用于开发调试。

### 4. Linux / macOS

先赋予脚本执行权限（一次即可）：

```bash
chmod +x deploy.sh run_system.sh start.sh
```

然后：

```bash
./start.sh        # 先部署再运行
# 或
./deploy.sh       # 只部署
./run_system.sh   # 只运行，按 Ctrl+C 停止
```

前置条件：已安装 Python 3（Debian/Ubuntu 可能还需 `sudo apt install python3-venv`）；若使用 MySQL，先启动数据库服务（例如 `sudo systemctl start mysql` 或 `mariadb`），并确认 `.env` 中的 `DB_*` 与实际一致。

手工命令清单见 `部署命令.txt` 第七节。纯服务器/SSH 无图形界面时，`run_system.sh` 会自动设置 `OPEN_BROWSER=0`，只在终端打印访问地址；有桌面的环境会打开默认浏览器。

### 5. 端口与浏览器配置

编辑根目录 `.env`：

```ini
SERVER_HOST=0.0.0.0
SERVER_PORT=5000
SERVER_THREADS=8
OPEN_BROWSER=1
```

若只允许本机访问，把 `SERVER_HOST` 改成 `127.0.0.1`；把 `OPEN_BROWSER` 改成 `0` 则不自动打开浏览器。

## 环境准备与启动

以下命令均**在项目根目录执行**。已激活虚拟环境时可直接用 `python` / `flask`；未激活时统一用 `venv\Scripts\python.exe -m ...` 形式（下文给出两种写法）。

### 全新安装（最短顺序）

```bash
# Windows：创建虚拟环境
python -m venv venv

# 安装依赖
venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
venv\Scripts\python.exe -m pip install -r requirements.txt

# 复制配置并按需修改数据库类型（Git Bash / macOS / Linux；CMD 用 copy .env.example .env）
cp .env.example .env

# 确保数据库存在（SQLite 自动跳过）
venv\Scripts\python.exe scripts\ensure_database.py

# 执行数据库迁移（仓库已含全部迁移脚本，直接 upgrade）
venv\Scripts\python.exe -m flask db upgrade
venv\Scripts\python.exe -m flask db current

# 写入基础种子数据（幂等）
venv\Scripts\python.exe scripts\seed.py

# 首次部署再写入帮助中心 FAQ 种子（幂等，不覆盖管理员编辑；重复执行可跳过）
venv\Scripts\python.exe scripts\seed_faq.py

# 启动服务（Waitress，与双击 run_system.bat 一致）
venv\Scripts\python.exe start_server.py
```

### 1. 创建并激活虚拟环境

Windows PowerShell：

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

若 PowerShell 禁止运行脚本，可先执行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Windows CMD：

```bat
python -m venv venv
venv\Scripts\activate.bat
```

Git Bash：

```bash
python -m venv venv
source venv/Scripts/activate
```

macOS / Linux：

```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. 安装 pip 依赖

已激活虚拟环境时：

```bash
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
```

未激活虚拟环境时（Windows，推荐）：

```bash
venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` 已包含 Flask、Flask-SQLAlchemy、Flask-Login、Flask-WTF、Flask-Migrate、PyMySQL、邮件校验，以及 `openpyxl` / `xlrd`（Word/Excel 在线预览与 CSV/Excel 数据导入共用）、`python-docx`（Word 预览）。其中 `xlwt` 仅用于测试生成 `.xls` 样本，不作为运行依赖。

可选依赖（不是启动必需）：

```bash
python -m pip install pytest
python -m pip install python-dotenv
```

说明：`config.py` 已用标准库自动读取 `.env`，Flask CLI 提示安装 `python-dotenv` 可以忽略；装了只是为了消除提示。

### 3. 配置数据库

项目启动时自动读取根目录 `.env`；真实环境变量优先级高于 `.env`。

```bash
cp .env.example .env
```

MySQL 模式（当前项目正式库）：

```ini
DB_ENGINE=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=123
DB_NAME=FactoryManagementSystem
```

首次部署 MySQL 时，先创建空库（进入 `mysql -uroot -p` 后执行）：

```sql
CREATE DATABASE IF NOT EXISTS FactoryManagementSystem
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

SQLite 模式（开发/验证）：把 `.env` 改为：

```ini
DB_ENGINE=sqlite
```

SQLite 文件为项目根目录 `factory_mgmt.db`。完全不配置任何 `DB_*` 时也会回退到 SQLite。也可使用完整连接串 `DATABASE_URL`，其优先级最高：

```ini
DATABASE_URL=mysql+pymysql://root:123@127.0.0.1:3306/FactoryManagementSystem?charset=utf8mb4
```

### 4. 数据库迁移

迁移脚本已全部入库，仓库中是**一条线性迁移链**，当前 head 为 `a2b3c4d5e6f7`。日常部署只需 `upgrade`，**不要重复执行 `flask db migrate` 生成新脚本**。

已激活虚拟环境时：

```bash
flask db upgrade
flask db current
flask db heads
flask db history
```

未激活虚拟环境时：

```bash
venv\Scripts\python.exe -m flask db upgrade
venv\Scripts\python.exe -m flask db current
venv\Scripts\python.exe -m flask db heads
venv\Scripts\python.exe -m flask db history
```

版本链（从旧到新）：

```text
<base>
  → d220c1496af3  初始建表
  → a1b2c3d4e5f6  P1 增量
  → b2c3d4e5f6a7  生产工序档案
  → c3d4e5f6a7b8  物料库位
  → d4e5f6a7b8c9  软删除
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
  → a2b3c4d5e6f7  FAQ 条目表 faq_items（head）
```

回滚（仅排障时使用，先备份数据库）：

```bash
flask db downgrade <目标 revision>
```

注意：已有数据库的 `alembic_version` 与表结构一致时，直接 `upgrade` 即可；不要手动修改 `alembic_version`，也不要对已应用的 revision 重新生成/替换脚本。

### 5. 启动服务

日常使用：Windows 双击 `run_system.bat`（只启动）或 `启动系统.bat`（先部署再启动）；Linux/macOS 执行 `./run_system.sh` 或 `./start.sh`。详见上方“部署与运行”。

开发调试时也可以手动启动：

```bash
# Waitress（与双击脚本一致，推荐长期运行）
venv\Scripts\python.exe start_server.py

# Flask 自带开发服务器（仅调试，带热重载，不要用于正式使用）
venv\Scripts\python.exe run.py

# 已激活虚拟环境时
python start_server.py
python run.py
```

## 测试

```bash
# 全量 pytest（当前 614 项，约 3 分钟；未安装 pytest 时先执行 python -m pip install pytest）
venv\Scripts\python.exe -m pytest tests -q

# 端到端冒烟（39 项）：脚本按"单次/新库"设计，运行前须从零建库，
# 否则第二次运行会因数据累积（签到已存在、库存累计、消息重复）出现失败。
# 从零建库：删除根目录 factory_mgmt.db → flask db upgrade → scripts\seed.py
venv\Scripts\python.exe scripts\smoke_test.py
```

## 种子账号

| 登录名 | 密码 | 角色 | 说明 |
|---|---|---|---|
| admin | admin123 | 超级管理员 | **首次登录后请立即修改密码！** |
| leader1 | 123456 | 部门主管 | 示例账号，上线前修改 |
| keeper1 | 123456 | 仓管员 | 示例账号 |
| producer1 | 123456 | 生产管理员 | 示例账号 |
| staff1 | 123456 | 普通员工 | 示例账号 |
| arch1 | 123456 | 档案管理员 | 示例账号 |

> 经营闭环新增内置角色：`seller` 销售员、`buyer` 采购员、`accountant` 财务/成本、`quality` 质检员。由 `scripts/seed.py` 幂等创建，可按业务需要分配给员工。

## 时间约定

所有时间字段统一存本地时间（Asia/Shanghai，naive datetime），
统一走 `app/utils/time_utils.py` 的 `now()`。

## 目录结构

```
app/
  __init__.py        # 应用工厂：蓝图注册、上下文注入、错误页
  models/            # SQLAlchemy 模型（含 user/rbac/org/attendance/production/material/warehouse/partner/unit/file/chat/system/help 等）
  forms/             # Flask-WTF 表单
  routes/            # 蓝图（auth/main/hr/rbac/attendance/production/material/warehouse/files/chat/system/data_import/sales/purchase/cost/payroll/quality/stockops/help）
  services/          # 业务事务（库存/考勤/聊天/日志/通知/导出/CSV-Excel 导入/批量删除注册服务/FAQ 本地检索）
  utils/             # 权限与菜单注册表/时间工具/数据权限范围/头像 URL 口径/统一分页与排序
  templates/         # Jinja2 模板（全部继承 base.html，含 help/ 帮助中心模板）
data/avatars/       # 用户头像文件（uuid+扩展名，默认目录，可由 AVATAR_FOLDER 覆盖）
部署命令.txt        # 手工部署命令清单（Windows + Linux 两套，按顺序复制执行）
deploy_env.bat      # Windows 双击部署：venv/依赖/.env/建库/迁移/种子，不启动服务
run_system.bat      # Windows 双击运行：启动 Waitress 并打开默认浏览器
启动系统.bat        # Windows 双击一键：先部署再运行
deploy.sh           # Linux/macOS 部署，不启动服务
run_system.sh       # Linux/macOS 运行并尝试打开浏览器
start.sh            # Linux/macOS 一键：先部署再运行
start_server.py     # Waitress 服务入口（端口等参数见 .env）
scripts/ensure_database.py  # 按 .env 确保数据库存在（SQLite 跳过）
scripts/seed.py      # 基础种子数据（幂等）
scripts/seed_faq.py  # 帮助中心 FAQ 种子数据（按问题幂等，不覆盖编辑）
migrations/          # 单一线性 Alembic 迁移链，head=a2b3c4d5e6f7
tests/               # pytest 套件（当前 614 项，含看板相关验证 25 项、列表备注列验证 12 项、备注查询验证 10 项、头像验证 14 项、树形样式验证 4 项、弹窗录入验证 24 项、批量删除验证 10 项、分页基础设施 8 项、全站分页接入 8 项、FAQ/帮助中心验证 28 项（检索单测 12 + Web 集成 16））
docs/                # PRD / 架构设计 / 类图与时序图
```
