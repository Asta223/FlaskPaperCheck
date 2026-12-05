# 工厂管理系统

基于 Flask 的内网单机小型工厂管理系统：人员/部门/权限(RBAC)/考勤/生产/物料/仓库/文件/站内聊天。

P0 为 9 大业务模块；P1 增量已交付：请假申请与审批、迟到早退判定、部门数据权限隔离、工单领料关联、库存变动流水与预警站内推送、文件部门级可见/检索/预览、聊天历史分页与精确未读、全局操作日志、CSV 导出。详见 `docs/PRD-P1.md` 与 `docs/ARCHITECTURE-P1.md`。
P2 增量已交付：工序档案独立维护（工单只能下拉引用）、工序消耗工时记录与修正、领料库存余量显示与强校验；仓库档案完整增删改查（可逆停用/软删除/搜索），物料档案记录仓位货位并在出入库带出提示；所有用户可新增的数据均支持软删除（页面隐藏、数据库保留，管理员可在「系统管理→回收站」恢复；出入库单删除反向冲销库存、恢复时重新入账）；文件管理支持图片/PDF 内联预览及 TXT/CSV/Word(docx)/Excel(xlsx/xls) 内容级在线预览（旧版 doc/ppt 提示下载或另存新版）；待开始工单锁定工序执行（只有进行中工单可流转工序/修工时），进行中/已完成工单可记录成品数量、良品/不良数量、良率、不良率与不良原因；不良原因独立主数据维护并支持软删除/回收站恢复；生产侧不引入审批流，人事请假审批保持。详见 `docs/PRD-P2.md`。

后续增量：L1 轻量排产（交期倒排与超期/开工预警）、工艺路线、产品档案与 BOM、客户/供应商独立档案、单位档案与换算（拆箱领用）、菜单搜索、操作日志中文化及前端查询文案统一、用户头像（个人资料上传 + 聊天全场景展示）、L2 有限产能排程（正排 + 甘特 + 人工确认回写）。详见 `docs/PRD-L1-Scheduling.md`、`docs/ARCHITECTURE-L1-Scheduling.md` 与提交记录。

**P3 增量（已交付完成）**：补齐经营闭环六模块——销售订单/发货单、采购订单/收货单、简单成本核算、薪资核算、独立质检单（IQC/IPQC/OQC）、库存盘点与调拨；同期落地 UI 设计系统（设计 token、表格规范、空状态统一、移动端抽屉导航、看板增强、工作台重组、表单防重复提交、长表格治理、品牌识别、聊天体验、打印样式）。详见 `docs/PRD-P3.md` 与 `docs/ARCHITECTURE-P3.md`。

**帮助中心增量（已交付）**：新增「帮助中心 / 智能客服（本地检索）」——把用户操作手册整理成结构化 FAQ 条目（内置 80 条、覆盖全系统 21 个业务分类的操作手册，后台可【一键导入】），用户用大白话提问即可拿到答案卡片与相关推荐；检索采用标准库实现的中文 bigram 匹配，纯本地计算、不联网、不调用大模型、零新增依赖。管理员可在后台持续维护条目，删除与恢复沿用既有软删除/回收站体系。详见 `docs/PRD-FAQ-KnowledgeBase.md` 与 `docs/ARCHITECTURE-FAQ-KnowledgeBase.md`。

**国际化增量（已交付）**：全系统支持中文 / English / 日本語 / 한국어 四种语言切换，入口在顶部状态栏右侧的地球图标下拉（未登录页同样可用），固定在按钮下方展开、不遮挡顶栏。翻译数据全部来自本地字典——内置 1691 条常用词条开箱即用，超管可在【系统管理 → 字典翻译】中维护中英日韩对照、采集页面中文、导入内置词条、**同步配置数据**；采用 Jinja 编译期自动包装中文文案，菜单/面包屑等动态文案与单据状态徽章也随语言切换，无需逐字改写模板。角色/部门/分类/单位/仓库/工序/不良原因等系统配置只需在中文界面维护一次，译文在字典里填一次即全语言共用。**纯本地查表，不联网、不调用任何外部翻译 API，零新增依赖**。详见下文「国际化」章节。

**项目文档**（面向售前/实施/开发/运维/最终用户）：

| 文档 | 读者 | 内容 |
|---|---|---|
| `docs/适用范围需求文档.md` | 售前、实施、客户方 | 系统定位与"非完整 ERP"边界、适用场景、角色、模块总览、业务闭环、不适用场景 |
| `docs/功能说明书.md` | 实施、客户方 | 按菜单分组的功能清单、关键业务口径、权限点与公共功能 |
| `docs/功能设计说明书.md` | 开发、实施 | 权限设计、逐模块功能与 URL/权限点/数据表、公共机制、关键业务口径 |
| `docs/数据库设计说明书.md` | 开发、DBA | 选型与迁移链、全部表结构、核心表字段详表、软删除约定、ER 图、备份恢复 |
| `docs/部署操作手册.md` | 实施、运维 | 环境准备、依赖安装、配置、初始化、启动、日常运维、常见问题排查、验证清单 |
| `docs/用户操作手册.md` | 各岗位最终用户 | 快速开始、通用操作、分角色指南、典型业务流程、常见问题 |
| `docs/项目交付与授权方案.md` | 售前、实施、运维 | License 方案（永久买断/按月授权）、干净发布包（表结构+系统管理初始化数据，不含业务数据）、系统组织架构分析、FAQ 操作 SOP 同步清单 |
| `docs/许可文件签发说明.md` | 实施、客户 | 导入许可文件的来源、机器码获取、离线签发/续期命令、结清换永久与常见问题 |
| `docs/非源码一体化部署方案.md` | 实施、运维 | Docker 离线镜像交付、Linux 免安装绿色包、一条命令启动应用与 MySQL、升级回滚、备份与 License 启用 |

上述交付文档的 Word 版位于 `docs/word/`（数据库设计说明书、功能说明书、功能设计说明书、适用范围需求文档、项目交付与授权方案、用户操作手册、许可文件签发说明、非源码一体化部署方案，共 8 份 .docx），与 Markdown 版同步生成。早期设计文档（`docs/PRD*.md`、`docs/ARCHITECTURE*.md` 及 mermaid 图）记录需求与架构演进；商用合规审计见 `docs/COMPLIANCE.md`。

**P3 已交付模块**：

- **销售管理**：销售订单（客户 + 产品明细、数量/单位/单价/金额服务端计算、交期、状态）+ 发货单（关联订单、仓库出库、可分批发货）。**客户名称**：选择客户档案时由服务端注入的 id→名称映射自动带出名称并置灰，清空客户后可手工填写；提交时即使绕过页面篡改名称框，也以客户档案名称为准落库（与生产工单口径一致）。订单明细自动带出产品档案计量单位并保存为快照，历史订单不随产品单位变更而漂移；单价按该单位计，金额仍按 数量×单价 服务端计算。**同一产品可以有多行**（不同单位/单价，如个/箱分别报价），明细按唯一行索引独立保存与回填，不会因产品 id 相同而互相覆盖、导致保存成功却丢行。发货单新建页选择销售订单即**自动带出该订单未发完的产品明细**（显示订单数/已发数/未发数），可勾选多行、一单多产品同时发货，也可不选订单手工追加独立明细行；出库物料默认取产品 BOM 首个物料、出库数量按「BOM 单件用量 × 本次产品发货数」预填，均可手工修正。单位一律从单位档案选择，默认按物料/产品基本单位带出（选基本单位无需另配换算关系，选换算单位按系数折算基本单位）。**产品口径数量与物料口径数量分离**：本次发货（产品）数用于回写销售订单已发数，出库数量按物料扣减库存，避免 BOM 一产品耗多物料时订单进度虚增；服务端校验明细归属订单且不得超过未发余量。确认发货时逐行扣减库存并写流水，精确记录出库单；库存不足整体回滚；删除已确认发货单自动冲销库存、回收站恢复重新出库并回写订单发货数/状态。权限 `sales.view`/`sales.manage`，菜单【销售管理】。
- **采购管理**：采购订单（供应商 + 物料明细、金额服务端计算、交期、状态）+ 收货单（关联订单、仓库入库、可分批收货）。订单明细在物料/数量/单价之外显示**单位**，自动带出物料档案的基本单位并在保存时作为快照留存，历史订单不随物料单位变更而漂移；单价按该单位计，订购数量仍按基本单位记账与累计收货。**同一物料可以有多行**（不同单位/单价），按唯一行索引独立保存与回填，不再互相覆盖。确认收货时逐行增加库存并写流水、入库单自动带供应商；删除已确认收货单冲销入库、回收站恢复重新入库并回写订单累计收货数/状态。权限 `purchase.view`/`purchase.manage`，菜单【采购管理】。
- **成本核算**：人工费率参数配置；按工单/产品核算成本——物料成本 = BOM 用量 × 物料最近采购价 × 数量，人工成本 = 工序工时（优先工单实际工时）× 费率，输出总成本/单位成本；缺采购价时按 0 计并提示。核算结果可作为成本快照留存，历史记录不受参数变化影响。权限 `cost.view`/`cost.manage`，菜单【成本核算】。保存采用「先预览、再保存」两步流程：预览结果由服务端计算（金额不经前端传递），保存时按提交的目标 id 重新核算后落库；目标不在工单下拉前 200 条时会自动补入校验选项，校验失败也保留预览结果供重试，避免误判为"未保存"。
- **薪资管理**：员工薪资档案（月薪 + 小时费率）+ 月度薪资单；复用当月打卡记录（出勤天数）、已批准请假（请假天数）与已批准加班申请单，按应出勤工作日折算缺勤扣款，加班费 = 加班小时 × 小时费率 × 1.5，加补贴、减扣款得应发/实发。**实发为人工确认口径，未含个税/社保**，页面明确提示。薪资单走「生成预览 → 确认保存」两步：保存信号放在隐藏字段（不依赖提交按钮的 name/value，避免全局防重复提交禁用按钮后信号丢失），服务端按提交参数重新计算，表单校验失败仍保留预览；同员工同月曾有软删单据时自动复用并恢复，不会因唯一约束保存失败。权限 `payroll.view`/`payroll.manage`，菜单【薪资管理】。
- **独立质检**：质检单支持 IQC 来料检验 / IPQC 制程检验 / OQC 出货检验，可关联采购来料、工单、产品与供应商（名称存快照，不随主数据改名变动）；**被检物料与被检产品严格二选一**：页面选择其中一个后另一个自动置灰并禁用且清空原值，清空当前选择后另一个恢复可选，编辑页与校验失败重渲染时同样按当前值保持禁用状态，服务端仍拒绝同时提交两个对象。每条检验项目记录标准、实测值、判定与备注，最终判定由明细自动汇总（任一不合格 → 不合格；全部合格 → 合格），**存在不合格项目时必须选择不良原因**。支持编辑时整组替换检验项目、软删除与回收站恢复。权限 `quality.view`/`quality.manage`，菜单【质量管理→质检单】，内置角色 `quality` 质检员。
- **盘点与调拨**：盘点单按仓库录入实盘数量，账面数由服务端从库存读取，确认时按差异（实盘 − 账面）调整库存并写流水；调拨单在调出仓扣减、调入仓增加，确认时同事务完成并各写一条流水，可按单位换算拆箱录入。两种单据均为“先建单、后确认”，确认前可编辑；软删已确认单据自动反向冲销，回收站恢复时重新入账，库存不足会拒绝并提示可用余量。权限复用 `warehouse.view`（查看）/ `warehouse.stocktake`（操作），菜单【物料仓库→盘点单/调拨单】。

### 界面与设计系统（P3 UI）

- 设计 token：`app/static/app.css` 统一 `--factory-*` 颜色/间距变量，并覆盖 Bootstrap `--bs-primary` / `--bs-body-bg`，全站样式从这里派生；模板不再散落硬编码颜色。
- **视觉改版 v2（宽屏桌面肉眼可见）**：顶部与左侧改为**同色深蓝导航区**——顶栏从左距 240px 起、与贯穿全高的侧栏连成一体，侧栏顶部放品牌位，避免白顶栏与深蓝侧栏的水平割裂；顶栏面包屑与右侧通知/用户为浅色文字。侧栏分组标题浅色小字 + 分隔线，当前菜单项为品牌蓝实底 + 白点；页面主标题左侧 4px 品牌竖条；卡片统一 12px 圆角与浅边框，指标卡顶部 3px 状态色；表格改为明显斑马纹（4.5%）、蓝灰粘性表头、hover 高亮、数字列等宽；侧栏宽 240px、顶栏高 60px。改版只动 CSS 与 `base.html` 结构类，不改任何业务路由与模板语义。静态快照见 `docs/ui-preview.html`。
- **布局范式 v3（对标主流后台）**：全站自动面包屑放在顶栏左侧（`base.html` 按当前 endpoint 从菜单注册表反查「首页 / 模块 / 页面」，各页面无需维护）；`page_header` 宏统一为「标题 + 副标题 + 右侧操作按钮组」；所有列表页的 GET 查询表单自动收敛为浅灰查询面板（控件、按钮尺寸统一）；`render_pagination` 改为「共 N 条记录 · 第 x/y 页 + 居右胶囊页码」。工作台重做为欢迎横幅 + 彩色图标指标卡 + 规范卡片区；欢迎横幅只保留欢迎文案，进度看板入口统一放在「最新待办工单」卡片标题右侧（不再在横幅上重复放置同一入口）。上述改动集中在 CSS 与两个全局宏，72 个模板无需逐一改结构。
- 表格：细斑马纹、粘性表头、数字列等宽对齐（`tabular-nums`）、状态徽章宏 `status_badge`；统一空状态宏 `empty_state`（区分真空引导新建、查询无结果提示改条件），约 30 处表格空提示已收敛。
- **单据列表备注列**：销售订单/发货单、采购订单/收货单、质检单、盘点单、调拨单、生产工单、出入库单等列表统一增加「备注」列（多数位于「操作」列左侧，生产工单/出入库单按原列序就近插入），方便区分同客户、同金额、同日期的相似单据；长备注显示前 24 字 + 省略号，`title` 悬浮可查看全文，特殊字符由 Jinja 自动转义。渲染统一收敛到 `_macros.html` 的 `remark_cell` 宏，空状态 `colspan` 同步更新；备注字段原本已存在，本次不新增字段、不做数据库迁移。
- **单据列表备注查询**：上述单据列表的关键词查询框已把「备注」纳入搜索范围，提示同步更新为「订单号 / 客户名称 / 备注」等；生产工单、出入库单据原本只有状态/类型筛选，已补关键词查询框（工单号/产品/备注、单据号/物料/备注）。输入备注片段即可筛出对应单据，方便按区分标记快速定位。
- 导航：桌面固定侧栏 + 移动端 offcanvas 抽屉共用同一份菜单（`_sidebar_menu.html`），查询/折叠用 class 事件委托兼容双容器、折叠状态 localStorage 共享；侧栏滚动位置同样写入 localStorage，切换页面后恢复到上次位置，不再每次点击菜单都回到顶部；支持 `Ctrl+K` 或 `/` 快捷聚焦页面查询；侧栏分组主色竖条 + 当前项左边框。
- **菜单按业务流转顺序排列**（`app/utils/menu.py` 的 `MENU_REGISTRY`）：工作台 → 销售（接单/发货）→ 采购（订货/收货）→ 物料仓库（基础档案/出入库/库存/盘点调拨）→ **生产资料**（产品档案/客户档案/工序档案/工艺路线/不良原因）→ **生产管理**（生产工单/产能排程/进度看板）→ 质量（IQC/IPQC/OQC）→ 成本（参数/重算/记录）→ 组织人事 → 考勤（打卡/记录/月度/请假申请/我的单据/加班申请单/待我审批）→ 薪资 → 文件资料 → 系统管理（含字典翻译、班次设置）→ 帮助中心（咨询问答 / FAQ维护，全员工具入口固定置于最底部）。组内同样按「基础档案 → 业务单据 → 查询统计」排列；新增菜单请按此口径插入。
- **生产资料与生产管理分组拆分**：原【生产管理】中的五项基础档案（产品档案、客户档案、工序档案、工艺路线、不良原因）移入新增的【生产资料】分组（图标 `bi-collection`，位于物料仓库与生产管理之间）；【生产管理】只保留生产工单、产能排程、进度看板三项执行与跟踪入口。**只调整菜单分组，不改路由、URL、权限码与权限点归属**：上述页面仍为 `production.view` 系列权限，`production.schedule` 仍在生产管理；内置角色授权、收藏链接、面包屑与操作日志均不受影响。分组名已加入内置国际化词条（Production Master Data / 生産マスタ / 생산 기준데이터），四种语言下均可切换；菜单搜索索引与移动端抽屉共用同一份注册表，自动同步。守卫测试 `tests/test_menu_search.py` 校验分组归属与顺序。
- **站内聊天不占侧栏菜单**：顶部铃铛图标已直达聊天页（带未读角标），位置固定在语言切换下拉的左侧、用户头像右侧区域之前；侧栏不再重复放置入口，聊天页面包屑由 `base.html` 单独兜底。功能本身保留（`/chat/`）。
- 表单：错误字段红框（`render_field_errors`）+ 全局提交防重复（按钮置灰并显示“提交中…”）。
- **全站输入框回车流转**：`base.html` 无条件脚本块中的 document 级 `keydown` 事件委托统一处理回车。**GET 查询栏**：光标停在文本输入框时按 `Enter` 即提交查询，执行服务端模糊匹配（各模块关键词一律 `like('%关键词%')`，姓名/单号/备注等输入片段即可命中）。**POST 录入表单**：单行输入/下拉框按 `Enter` **跳到下一字段**（跳转后自动全选，便于直接覆盖输入），到**末字段按 `Enter` 即提交表单**（走 `requestSubmit()` 保留防重复提交拦截）。多行文本框（textarea）保留换行语义，**`Ctrl+Enter` / `Meta+Enter` 才提交**；输入法组字（`isComposing`）及 Ctrl/Shift/Alt/Meta 组合键不触发，避免误操作。以下元素保持各自既有语义、不被全局逻辑干预：查询栏的 select 下拉（保持原生选择）、聊天输入框（Enter 发送 / Ctrl+Enter 换行）、帮助中心提问框与悬浮咨询框、分页每页条数输入框，以及已 `preventDefault` 的局部 handler（用 `e.defaultPrevented` 守卫防止双提交）。逻辑以 `SKIP_TYPES` 排除 hidden/submit/button/file/checkbox/radio 等非文本控件。测试见 `tests/test_global_enter.py`（10 项）与 `tests/test_query_enter.py`（4 项）。
- **档案页弹窗录入**：部门、单位、仓库、供应商、物料分类、客户、产品、工序、工艺路线、不良原因、薪资档案等维护页改为「列表页 + 居中 Modal 弹窗」——进入页面只看到查询区与列表，点「新增」或「编辑」才弹出录入表单，避免表单与列表平铺显得杂乱。机制：`base.html` 的 `{% block scripts %}`（位于 bootstrap 之后）通用脚本按 URL 参数 `?new=<key>` / `?edit_id=x` / `?conv_edit_id=x` 自动打开带 `data-form-modal` 的弹窗；表单仍在 DOM 中（CSRF 可抓取、服务端零路由改动），校验失败 redirect 后弹窗自然关闭并显示 flash。部门管理页右侧只保留只读详情，树节点名称本身即详情入口（`?dept_id=x`），不再重复渲染独立的「详情」按钮，行内仅保留编辑/子部门/删除；`新增根部门`/`+子部门` 走 `?new=department&parent_id=x`，编辑走 `?edit_id=x`；薪资档案无 `edit_id` 路由，由行按钮 JS 填表并切换 action；物料分类「+子分类」走 `?new=category&parent_id=x` 整页重载预选父级。新增档案页请沿用同一约定。
- **树形结构美化**：部门树（含人员管理页左侧的部门筛选树）、文件分类树、物料分类树统一使用 `app.css` 的 `.factory-tree` 通用样式——节点行卡片化、层级缩进虚线引导、文件夹/部门/标签图标、选中态左侧品牌色竖条 + 浅底高亮；维护型树另有行内操作按钮组悬停显现（触屏常显），人员管理筛选树显示人数并高亮当前部门。沿用 `--factory-*` 设计 token，模板不写死颜色。新增树形页面请复用该样式类。
- **用户头像**：个人资料页（`个人资料` 菜单 → 右上角用户）支持上传头像，图片限 PNG/JPG/JPEG/GIF/WebP、最大 2MB；上传后写操作日志，再次上传自动删除旧文件。头像文件单独存 `data/avatars/`（与文件管理的 `data/uploads/` 隔离），数据库 `users.avatar` 只存 `uuid + 扩展名`；读取走 `/auth/avatar/<filename>`，仅登录用户可访问且文件名严格白名单，阻断路径穿越与非图片文件。未上传或历史脏数据由 `app/utils/avatar.py` 统一回退到本地静态默认头像 `app/static/avatar-default.svg`（无外部 CDN）。**聊天页展示头像**：最近会话列表、同事列表、会话标题与每条消息气泡均显示发送人头像；消息轮询 API 的 `sender_avatar` 字段由服务端给出，动态加载消息同样带头像。顶栏右上角用户区及展开的下拉菜单头部也展示当前登录用户的头像（大头像 + 姓名 + 部门），无头像时同样显示本地默认头像。迁移 `9c0d1e2f3a4b` 只加一个可空列；`AVATAR_FOLDER` 可由 `.env` 覆盖，默认 `data/avatars`。
- **聊天选中态置灰**：最近会话与同事列表的当前选中项使用 `app.css` 的 `.chat-selected`（浅灰 `--factory-bg` 底色 + 深色文字），不再用 Bootstrap 蓝底 `active`，避免与蓝色勾选框撞色、提升勾选项与选中项的区分度；批量按钮精简为「批量移除」。
- **全量批量删除**：所有原本提供行级删除的页面（人员/部门/考勤/请假/角色/薪资档案与薪资单/生产档案/工单与工序/销售/采购/盘点调拨/仓库与出入库/物料与分类/质检/文件与分类/聊天会话与消息/回收站）都增加勾选框、全选框与「批量删除」按钮。统一入口 `/system/bulk-delete` 由 `app/services/bulk_delete_service.py` 管理 34 类注册 handler：**单条与批量共用同一 handler**，因此引用守卫、库存冲销、订单回写、日志与软删除语义完全一致；批量逐条执行、**部分成功并汇总**（成功 N 条/失败 M 条，失败原因逐条 danger 提示），不会因一条失败中断整批。回收站「彻底删除」为物理删除，批量值用 `type_key:id` 复合格式并二次确认；聊天会话批量移除仅隐藏本端入口，消息批量撤回仅发送人本人有效。模板统一使用 `_bulk_delete.html` 宏与 base.html 的全选/勾选 JS：表头提供带「全选」文字的全选框（不再重复渲染独立的「全选本页」按钮），与行勾选状态实时同步且按批量表单独立生效；批量按钮文案统一为「批量删除」（聊天场景为「批量移除」「批量撤回」）；行内单条按钮通过 `form`/`formaction` 关联外层批量表单，避免嵌套 form。
- **全站数据页统一分页**：所有以表格、卡片、树或会话列表展示数据的页面均改为服务端分页，排序统一为「创建时间倒序」——有 `created_at` 的模型按 `created_at DESC`，没有该字段的主数据按 `id DESC` 作为创建顺序代理，并以 `id DESC` 兜底保证稳定。统一入口为 `app/utils/pagination.py`：`paginate_latest()` / `paginate()` 接 Query，`paginate_items()` 接内存聚合结果（回收站、报表明细、聊天会话与同事），`paginate_tree()` / `paginate_tree_nodes()` 对树按根节点分页并保留当前页节点的完整子树。分页条由 `_macros.html` 的 `render_pagination()` 统一渲染，**总数说明、每页条数控件、页码在同一行整体居中**（窄屏自动换行居中）；除页码外还提供**每页条数下拉（10/20/50/100）+ 自定义输入（1~200）**；下拉切换立即生效，自定义值点「应用」生效，选择写入 cookie `factory_per_page`，下次进入未带 `per_page` 的页面自动沿用。分页控件用 `div` + JS 构造 URL 跳转（**不使用 form**，避免与批量删除表单嵌套导致「应用」误触发批量删除），跳转时通过 `data-query` 保留现有查询条件并重置页码。一页多列表（单位档案的单位/换算、聊天会话/同事、月度考勤明细、树与详情）使用独立 `page_param` / `per_page_param`，互不干扰；聊天消息继续使用游标加载并复用同一每页条数口径，不再先取 10 万条再内存切片。固定摘要卡片、下拉选项、单条详情与导出接口不分页。
- **数量字段单位口径统一（所有单位都取自单位档案）**：所有涉及计量单位的录入点都从【单位档案】启用单位中选择，不再有自由文本单位。产品档案与物料档案为单位名称下拉（新增默认「个」）；**销售订单、采购订单明细的单位列也改为下拉**，默认带出产品/物料档案单位、可改选档案其他单位，保存为名称快照，服务端拒绝档案外单位；**生产工单数量旁改为只读下拉**，选择产品后自动带出；发货单、收货单、调拨单、出入库单、领料单按物料基本单位自动选中，可选已维护的换算单位；盘点明细显示物料基本单位。历史自由文本单位（如「卷」「打」）在相关编辑页作为「历史单位」兼容项保留，可随时改回档案单位。单位选项由 `app/forms/unit.py` 的 `unit_name_choices()` 统一提供并注入模板上下文，新增单位录入点必须复用该函数。库存记账口径不变，始终折算为基本单位。**物料换算关系**：口径为「1 换算单位 = 系数 × 物料基本单位」，换算单位不能与物料基本单位相同（如基本单位已是「盒」，再建「1盒=N盒」属无意义换算，页面给出反向换算提示）；删除换算为软删，之后对同物料/单位重新新增时**自动恢复并更新原软删行**，不会因数据库唯一键 `uq_unit_conversion_mat_unit` 仍被占用而报 500；极端并发冲突兜底为友好提示而非错误页。**换算录入联动**：新增/编辑换算时选中物料即自动带出该物料的基本单位（取物料档案的「单位」字段，以徽章显示），并随换算单位/系数实时预览「1 换算单位 = 系数 基本单位」，选中与基本单位相同的单位即时给出无效提示，无需跳回物料档案翻查。
- **工单优先级分色**：生产看板、工单列表的优先级徽章按 `high` / `normal` / `low` 分别使用红 / 蓝 / 绿字体色与同色系浅底边框，工单详情页优先级文本同步分色；颜色统一定义在 `app.css` 的 `--priority-*` token，模板不写死颜色。
- 其他：顶栏品牌位（`block brand`）、看板/工作台信息层级增强、打印友好样式（`@media print` 隐藏导航与按钮、跨页表头重复、A4 页边距）。
- **进度看板双图表统计**：看板顶部「工单进度统计」区左右并排——**左栏为按交期的并列柱状图**：横轴=交期（`due_date`，升序）、纵轴=工单数量，同一交期内四种状态各占一根细柱并排显示（待开始/进行中/已完成/已验收），无交期工单归入「未设交期」组；柱高按「该状态该交期工单数 ÷ 全局最大单状态工单数」换算，纵轴刻度统一且自下而上由 0 递增（顶部为最大值），数量为 0 的状态保留空位便于横向对比，交期多时绘图区可横向滚动，总数 0 时显示空提示。**右栏为状态占比饼图**：环形中心显示总工单数，配状态名/数量/占比图例；占比口径为「该状态数量 ÷ 工单总数」，服务端按 0.1% 精度用最大余数法分配，图例合计恒为 100.0%，扇区角度与图例数字一致；数量为 0 的状态不画扇区但保留图例，总数为 0 时显示友好空提示。两图与看板卡片共用同一份 `base_order_query` 结果，口径一致。宽屏（≥lg）左 7 / 右 5 并排，窄屏自动上下堆叠。四状态色（secondary/primary/success/dark）定义在 `app.css` 的 `--board-pie-*` token 中；柱状图用 CSS flex 并排、饼图用 `conic-gradient`，扇区/柱数据均由 `board()` 路由计算后传入模板，**未引入任何前端依赖**，内网离线可用。
- 未引入任何新前端依赖，沿用本地 Bootstrap 5 + Bootstrap Icons，内网离线可用。
- 静态样式带自动版本号：`app.css` 的 URL 会附加上文件修改时间（`?v=...`），样式升级后浏览器自动取新文件；业务页面统一返回 `Cache-Control: no-store, must-revalidate`（静态资源不受影响），模板/权限改动后刷新即生效。若仍看到旧界面，按 `Ctrl+F5`（Mac 为 `Cmd+Shift+R`）强制刷新即可。
- 布局快照：`python scripts/generate_ui_preview.py` 会用 admin 账号登录并生成 `docs/ui-preview.html`（工作台）、`docs/ui-preview-order-list.html`（工单列表）、`docs/ui-preview-board.html`（进度看板）、`docs/ui-preview-sales-order-form.html`（销售订单）、`docs/ui-preview-purchase-order-form.html`（采购订单）、`docs/ui-preview-workorder-form.html`（工单）、`docs/ui-preview-delivery-form.html`（发货单）、`docs/ui-preview-product-form.html`（产品档案）、`docs/ui-preview-material-form.html`（物料档案）与 `docs/ui-preview-material-edit.html`（编辑物料），样式已内联，可离线打开查看真实布局效果。

## 登录与访问控制

系统默认要求登录：`app/__init__.py` 的 `create_app` 注册全局 `before_request` 拦截器，除登录页 `/auth/login`、语言切换 `/lang/<lang>`、静态资源与 `/favicon.ico` 外，未登录访问任意页面（含聊天 API）都会 flash 提示并重定向到登录页，登录后按 `next` 回到原地址。语言解析在该拦截器之前执行，未登录时登录页的 `?lang=en|ja|ko|zh` 切换照常生效；403/404 错误页照常渲染。各业务路由原有的 `@login_required` / `@permission_required` 保留，全局拦截是统一兜底，新增路由不必再逐个补登录守卫。

登录默认不记住登录态：不再写入有效期一年的 remember cookie，关闭网站后需重新登录；当前版本没有可选的「记住我」勾选框。历史版本遗留的 `remember_token` 已彻底失效：配置里改用专用 cookie 名 `factory_no_remember`，旧凭证不再被 Flask-Login 读取；任意请求若携带旧 `remember_token`，响应会主动删除该 Cookie，且不会自动登录（即使签名有效）——避免浏览器残留凭证绕过全局拦截。

**关闭网站即失效（会话安全加固）**：登录凭证只写浏览器**会话级 Cookie** `factory_session`——`SESSION_PERMANENT=False`，响应不含 `Expires/Max-Age`，关闭浏览器即由浏览器丢弃；同时带 `HttpOnly`（JS 不可读）与 `SameSite=Lax`（跨站请求不带）。服务端的 `PERMANENT_SESSION_LIFETIME=8h` 仅作误开永久会话时的兜底上限；`SESSION_COOKIE_SECURE=1` 可在 HTTPS 生产环境开启。为覆盖「只关标签页没关浏览器、浏览器恢复会话」的场景，`base.html` 还用 `sessionStorage` 做**标签页级会话标记**：登录表单提交时写入 `factory_tab_session`，已登录页面加载时若本标签找不到该标记即跳 `/auth/logout?reason=tab` 主动登出并提示「会话已结束，请重新登录」（兼容 `sessionStorage` 不可用的隐私模式，退回会话级 Cookie 保护）。因此**关闭标签页或浏览器后重新进入，必须重新登录**；同一标签页刷新不受影响。登出路由会 `session.clear()` 清空全部会话数据并强制重新签发 CSRF token，避免跨会话复用。总开关 `SESSION_TAB_BINDING=0` 可关闭前端强制重登（嵌入式/自动化测试场景）；`SESSION_COOKIE_NAME` 改为专用名后，升级时原有登录态自然失效、全员重新登录一次。测试见 `tests/test_login_guard.py::TestBrowserCloseRequiresRelogin`（6 项）。

### 权限点总表

> 权限点唯一声明在 `app/utils/permissions.py` 的 `PERMISSION_REGISTRY`，共 55 项。新增权限点必须同步本表和 `scripts/seed.py`，守卫测试 `tests/test_feature_governance.py` 会自动校验一致性。

| 分组 | 权限点 | 名称 |
|---|---|---|
| 人员管理 | `hr.view` | 员工查看 |
| 人员管理 | `hr.manage` | 员工管理 |
| 部门管理 | `dept.manage` | 部门管理 |
| 角色权限 | `rbac.manage` | 角色权限管理 |
| 考勤管理 | `attendance.clock` | 考勤打卡 |
| 考勤管理 | `attendance.view` | 考勤查看 |
| 考勤管理 | `attendance.view_all` | 考勤查看全部 |
| 考勤管理 | `attendance.leave.apply` | 请假申请 |
| 考勤管理 | `attendance.leave.approve` | 请假审批 |
| 考勤管理 | `attendance.overtime.apply` | 加班申请 |
| 考勤管理 | `attendance.overtime.approve` | 加班审批 |
| 考勤管理 | `attendance.summary.view` | 部门考勤汇总 |
| 生产管理 | `production.view` | 工单查看 |
| 生产管理 | `production.manage` | 工单管理 |
| 生产管理 | `production.schedule` | 生产排程 |
| 生产管理 | `production.issue` | 工单领料 |
| 生产管理 | `production.product.manage` | 产品档案与BOM维护 |
| 生产管理 | `production.process.manage` | 工序档案维护 |
| 生产管理 | `production.route.manage` | 工艺路线维护 |
| 生产管理 | `production.defect_reason.manage` | 不良原因维护 |
| 生产管理 | `production.customer.manage` | 客户档案维护 |
| 物料管理 | `material.manage` | 物料管理 |
| 物料管理 | `material.unit.manage` | 单位档案与换算维护 |
| 仓库管理 | `warehouse.view` | 库存查看 |
| 仓库管理 | `warehouse.manage` | 出入库管理 |
| 仓库管理 | `warehouse.ledger.view` | 库存流水查询 |
| 仓库管理 | `warehouse.supplier.manage` | 供应商档案维护 |
| 仓库管理 | `warehouse.stocktake` | 盘点与调拨操作 |
| 文件管理 | `files.view` | 文件查看 |
| 文件管理 | `files.manage` | 文件管理 |
| 销售管理 | `sales.view` | 销售订单查看 |
| 销售管理 | `sales.manage` | 销售订单与发货维护 |
| 采购管理 | `purchase.view` | 采购订单查看 |
| 采购管理 | `purchase.manage` | 采购订单与收货维护 |
| 成本核算 | `cost.view` | 成本核算查看 |
| 成本核算 | `cost.manage` | 成本参数维护与重算 |
| 薪资管理 | `payroll.view` | 薪资查看 |
| 薪资管理 | `payroll.manage` | 薪资档案与薪资单维护 |
| 质量管理 | `quality.view` | 质检单查看 |
| 质量管理 | `quality.manage` | 质检单维护 |
| 系统管理 | `system.log.view` | 操作日志查看 |
| 系统管理 | `system.export` | 数据导出 |
| 系统管理 | `system.import` | 数据导入 |
| 系统管理 | `system.recycle` | 回收站管理 |
| 系统管理 | `system.i18n.manage` | 字典翻译管理 |
| 系统管理 | `system.attendance.manage` | 考勤班次设置 |
| 系统管理 | `system.license.view` | 授权状态查看 |
| 系统管理 | `system.license.manage` | 授权许可导入与结清 |
| 系统管理 | `system.archive.manage` | 数据归档与恢复 |
| 自定义报表 | `report.view` | 报表查看与执行 |
| 自定义报表 | `report.manage` | 报表定义维护 |
| 标签打印 | `label.view` | 标签打印 |
| 标签打印 | `label.manage` | 标签模板维护 |
| 帮助中心 | `help.faq.view` | 帮助中心访问 |
| 帮助中心 | `help.faq.manage` | FAQ知识库维护 |

### 新增页面 / 新功能的交付检查清单（强制）

每交付一个页面或功能，必须完成以下检查，缺一不可。守卫测试 `tests/test_feature_governance.py` 自动兜底前两项，其余靠人工确认：

1. **权限守卫（自动检查）**：每个路由必须带 `@login_required` 或 `@permission_required`；确需匿名的公开入口在 `tests/test_feature_governance.py` 的 `PUBLIC_ENDPOINTS` 白名单显式登记并注明理由，不允许裸奔路由。
2. **权限注册与 README 同步（自动检查）**：`@permission_required` 与菜单引用的权限码必须在 `PERMISSION_REGISTRY` 声明；新增权限点必须同步 README「权限点总表」和 `scripts/seed.py` 的播种，守卫测试会校验三者一致。
3. **菜单登记（人工）**：有新入口的页面在 `app/utils/menu.py` 的 `MENU_REGISTRY` 按业务流转顺序登记权限与图标（帮助中心固定置底、站内聊天不占菜单）。
4. **README 功能清单（人工）**：在 README 对应模块补功能描述（含业务口径、权限点、菜单入口）；新增数据库表/字段补迁移链与目录结构；新种子数据补部署步骤；依赖变更同步 `docs/COMPLIANCE.md`。
5. **国际化（人工）**：界面静态文案走 `tr`/`|tr`，系统配置数据走 `ct`/`|ct`，业务数据保持原文；新增模板后用【字典翻译 → 采集页面中文】补齐词条。
6. **测试（人工）**：为核心逻辑与权限边界补 pytest 用例，跑全量测试确认无回归。

## L2 有限产能排程（产能排程）

在 L1「交期倒排 + 超期/开工预警」之上新增 L2 正排排程，入口【生产管理 → 产能排程】(`/production/schedule`，权限 `production.schedule`)。计划员勾选未完结工单、设定起点日（默认今天，非工作日自动锚定到下一工作日）后生成建议：按 `priority`(高→普通→低) → 交期升序（无交期置后）→ 工单号全序排序，按「工序标准工时 × 工单数量」逐工作日填充**全局日产能池**（沿用 `DAILY_CAPACITY_HOURS`，默认 8 小时，环境变量可覆盖），工序可跨天续排、跳过周末，自动排程**不会超载**。甘特图按工作日展示每道工序色块、同工单同色系、交期竖线标记，超载日与色块标红；同源列表展示建议起止、占用工时与预警标签，可按超载/预计超期筛选。可行内调整单工序日期（钉到已排满日会制造超载并预警，调整仍生效），【重置建议】回到原始正排。确认回写是唯一写库动作：先生成只读建议，**确认后才写**工单 `plan_start_date` / `plan_end_date` 并置 `plan_manual=False`；人工锁定（`plan_manual=True`）工单默认跳过，显式勾选覆盖需二次确认并写审计。建议 30 分钟过期、带快照签名防陈旧（生成后工单数据变动即中止并提示重新生成），重复确认幂等。单次 100 单软提示 / 200 单硬拒绝、最多 40 条调整、session 3800 字节守卫，超限提示分批。

实现全部集中在服务层与路由/模板：`app/services/scheduling_service.py` 追加 `order_sort_key` / `step_hours` / `build_suggestion` / `snapshot_signature` / `apply_schedule_plan` 等纯函数（L1 七函数语义不变，L2 回写**不调用** L1 `apply_plan`，否则倒排会覆盖正排结果）；`app/templates/production/schedule.html` 为甘特与工作台。**工序级计划日期不落库**：建议只在 session 存小参数（批次号/工单 id/调整映射/时间戳/签名），每次请求无状态重算，**L2 本身无新增表/字段/迁移**（head 后由多班次、加班申请功能推进到 `e6f7a8b9c0d1`）。权限点 `production.schedule` 由 `scripts/seed.py` 幂等同步，leader/producer 角色已授予；升级已有环境需重跑一次 `seed.py`（superadmin 代码放行不受影响）。国际化三语词条已补齐，业务数据（工单号/产品/工序名）不翻译。详见 `docs/PRD-L2-Scheduling.md`、`docs/ARCHITECTURE-L2-Scheduling.md`。

## 多班次管理与按时段排产

管理员在【系统管理 → 班次设置】(`/system/shifts`，权限 `system.attendance.manage`) 维护班次档案：**可自定义任意多个班次**（内置白班 09:00–18:00 午休 12:00–13:00、夜班 22:00–06:00 夜休 00:00–00:30），每班含上下班时间、迟到/早退宽限（0–240 分钟）、休息时段列表（多个 `HH:MM-HH:MM`）、跨天标记。班次被员工引用时禁止删除（先改派），走回收站可恢复。管理员在【组织人事 → 人员管理】编辑员工时指定「上班班次」，留空按默认白班。

**打卡按员工所属班次判定**：签到晚于「班次上班 + 迟到宽限」记迟到，签退早于「班次下班 - 早退宽限」记早退，工作日仍按周一~周五。**跨天夜班按上班日归集**：22:00 签到记当天一条记录，次日凌晨签退（时刻早于上班时间且不晚于下班时间）补到同一条的 `work_date`，分钟差用完整 datetime 计算（跨天退到次日）避免负数；历史记录判定不回改。旧【系统管理 → 班次设置】旧版入口 (`/system/attendance-config`) 保留为"默认白班快捷设置"，保存时同步白班档案与 FAQ 文案。

**排程按时段**：【生产管理 → 产能排程】生成建议时可选"排产班次"（默认白班），工序工时（`标准工时 × 数量`）填入该班次的真实工作时段（白班 09–12/13–18、夜班 22–24/00:30–06），**休息时段不排产**，产能按实际可工作小时（白班 8h、夜班 7.5h）计算，周末跳过。甘特与工序表显示具体起止时刻（`HH:MM`），超载仍标红；回写仍只写工单日期 `plan_start_date`/`plan_end_date`，时段级计划不落库（无状态重算口径不变）。新增 `app/services/scheduling_windows_service.py`（纯函数、与 L2 按天粗排并列），原 `build_suggestion` 保持不变。详见 `docs/PRD-ShiftScheduling.md`、`docs/ARCHITECTURE-ShiftScheduling.md`。

帮助中心 FAQ 的班次答案用 `{SHIFT_START}` / `{NIGHT_SHIFT_START}` 等占位符入库，展示时按当前白班/夜班配置渲染，改班次后知识库自动同步。**数据**：新增 `shifts` 表（软删除）、`users.shift_id` 列，迁移 head 推进到 `d5e6f7a8b9c0`（旧单例 `attendance_configs` 表保留兼容）。

## 加班申请单与统一待我审批

原【我的请假】已升级为【考勤管理 → 我的单据】(`/attendance/leave/list`)，页面内页签顺序为**我的请假 → 我的加班 → 待我审批**；顶部同时提供【+请假申请】和【+加班申请】两个按钮，后者跳到【加班申请单】(`/attendance/overtime/new`，权限 `attendance.overtime.apply`)。加班申请提交加班日期、类型（工作日/周末/法定节假日）、起止时间与事由；**结束时间不晚于开始时间视为跨天到次日**（夜班 22:00–06:00 记 8 小时），时长由服务端计算，初始状态 `pending`。【我的加班】页签(`/attendance/leave/list?kind=overtime`) 展示本人全部申请及累计已批准小时数，支持软删除与回收站恢复、勾选批量删除；原独立入口 `/attendance/overtime/list` 保留兼容。页签按权限分别校验 `attendance.leave.apply` / `attendance.overtime.apply`，`leave_list` 路由本身只要求登录。

单据提交后**自动流转到【待我审批】**(`/attendance/leave/approvals`)：该页分为「请假审批」与「加班审批」两栏（`?kind=leave|overtime`），主管按本部门（含子部门）数据权限查看并处理，审批动作分别写审计，已处理单据不可重复审批。工作台原【待我审批请假】入口已统一改为【待我审批】，点击直接打开该页签。权限：请假审批 `attendance.leave.approve`、加班审批 `attendance.overtime.approve`；任一审批权限即可进入待办页，只有加班审批权限时自动落到加班栏，无审批权限访问返回 403。内置角色中「加班申请」随「请假申请」授予、「加班审批」随「请假审批」授予（现有角色升级需重跑一次 `scripts/seed.py`）。

**薪资联动**：生成【月度薪资】时，若表单「加班小时数」留空，系统自动带入该员工当月**已批准**加班小时数（按小时费率 ×1.5 计加班费），手工填写可覆盖；跨月不串账。FAQ 同步新增「怎么申请加班？加班时长怎么算工资？」。数据：新增 `overtime_requests` 表（软删除、已注册回收站），迁移 head 推进到 `e6f7a8b9c0d1`；无新配置项，国际化词条按整句维护，加班事由等业务数据保持原文。

## 数据导入（CSV / Excel）

原来支持 CSV 导出的 3 个页面现在都支持导入：**人员管理**、**月度考勤**、**库存查询**。导入模板沿用各自导出文件的字段（字段顺序可不同，必须包含全部列，多余列忽略），但模板文件**只含列名、不包含任何现有业务数据**，可从导入页面一键下载空白 CSV 模板；正常列表页的「导出 CSV」仍导出当前筛选数据，两者互不干扰。模板下载走独立入口 `/import/template/<kind>`，需登录并具备 `system.import` 权限（与导入页一致），不再依赖 `system.export`。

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

系统内嵌一套 FAQ 知识库，把 `docs/用户操作手册.md` 提炼成结构化条目，内置 **80 条操作手册问答，覆盖 21 个分类**（登录账号、个人资料、工作台、组织人事、角色权限、考勤、生产工单、工艺路线、领料质量、仓库库存、销售采购、成本、薪资、质量、文件、聊天、系统管理、帮助中心）。用户用自然语言提问，系统从已审核条目中返回答案，不生成内容、不编造操作路径。检索核心是标准库实现的中文 bigram 匹配（NFKC 归一化 + 相邻两字词组 + 英文/数字整词），按问题 0.5 / 关键词 0.3 / 答案 0.2 计算相关度，进程内缓存词条 token。涉及考勤班次的答案用 `{SHIFT_START}` 等占位符入库，展示时按【系统管理 → 班次设置】的当前值渲染，改参数后知识库自动同步。**纯本地计算，不联网、不调用 LLM / 向量库 / 分词库，零新增依赖**；`requirements.txt`、`app/static/vendor/`、`docs/COMPLIANCE.md` 零变更。

### 权限点

| 权限点 | 中文名 | 授予范围 | 说明 |
|---|---|---|---|
| `help.faq.view` | 帮助中心访问 | 全员（内置角色在 `scripts/seed.py` 中统一预置） | 可进入咨询页、使用悬浮面板与两个查询接口 |
| `help.faq.manage` | FAQ知识库维护 | 仅 `superadmin`，由角色体系硬放行 | 内置角色不授予该权限，普通账号直接访问管理页返回 403 |

菜单分组为【帮助中心】，下设【咨询问答】（`help.faq.view`）与【FAQ维护】（`help.faq.manage`），按权限自动过滤；作为全员工具入口固定置于左侧菜单最底部（【系统管理】之后）。右下角悬浮咨询按钮在全站任意页面均可用，不必进入该菜单。

### 使用说明

1. **提问**：【帮助中心 → 咨询问答】(`/help/`) 顶部输入问题后点【提问】，也可按 `Enter` 或 `Ctrl+Enter` 提交；输入法组字时按 `Enter` 不会误提交。答案卡片展示问题、分类、纯文本正文（保留换行）、相似度百分比与命中理由，下方列出相关推荐。
2. **热门与分类**：左侧按排序权重列出热门问题 Top-8；卡片顶部有【按分类浏览】自定义下拉框（Bootstrap dropdown，含各分类条目数），选择分类即时过滤热门问题与检索范围，选【全部分类】恢复。下拉固定在按钮下方展开、限高滚动（`max-height: min(320px, calc(100vh - 180px))`），不会向上弹出或超出浏览器视口；点热门问题即可直达对应问答。
3. **悬浮入口**：登录后任意页面右下角有圆形咨询按钮，点击展开轻量面板，内含提问框、热门 3 条与【打开帮助中心】链接；面板内提问展示 Top-1 摘要与相似度，点【查看完整解答】跳转完整卡片。未登录页面不显示该入口。
4. **无命中兜底**：知识库没有收录时展示固定话术与热门问题，不会空白，也不会发起任何外部请求或生成答案。

### FAQ 维护

1. 超级管理员进入【帮助中心 → FAQ维护】(`/help/admin/faqs`)，可按分类与启用状态查询，列表按创建时间倒序分页。
2. **一键导入操作手册**：点右上角【一键导入操作手册】即批量导入 80 条覆盖全系统 SOP 的问答（首次部署知识库为空时优先用此入口）。导入按问题判重，**不会覆盖管理员已修改过的答案**，可重复点击；导入结果写入操作日志。
3. 点【新增FAQ】或行内【编辑】打开弹窗表单，逐条维护问题、答案、分类、关键词、排序权重和启用状态；问题不能重复，同一问题已存在时会给出提示。停用条目不进入检索与热门列表。
4. 单条删除与勾选后的【批量删除】走同一套软删除处理：页面立即隐藏，数据库保留，操作写入操作日志；批量删除逐条执行并汇总“成功 N 条 / 失败 M 条”。
5. 误删条目到【系统管理 → 回收站】(`/system/recycle`) 按“FAQ条目”类型查找并恢复；恢复后管理列表与帮助中心检索同时生效。

### 种子脚本 / 操作手册数据

手册数据统一放在 `app/services/faq_handbook.py`（`HANDBOOK_ITEMS` + `import_handbook()`），命令行种子脚本与后台【一键导入操作手册】共用同一份数据，避免两处维护。首次部署并迁移完成后可执行一次：

```bash
venv\Scripts\python.exe scripts\seed_faq.py
```

脚本按问题判重：已存在的条目直接跳过，**不会覆盖管理员后续编辑过的答案、分类或权重**；重复执行不产生重复数据。时间字段由模型默认值提供，无需手工填写。示例账号执行 `scripts/seed.py` 后已具备帮助中心访问权限，FAQ 维护权限只给超级管理员。后台导入与脚本导入行为完全一致（含操作日志）。

## 国际化（中 / 英 / 日 / 韩）

系统支持四种界面语言，默认中文。切换入口在顶部状态栏右侧的地球图标下拉，位于站内消息铃铛右侧（未登录的登录页同样可用），选择后写入会话并刷新当前页；也可在 URL 追加 `?lang=en|ja|ko|zh` 临时切换。`<html lang>` 随当前语言更新。

### 实现方式

- **Jinja 编译期包装**：`app/utils/i18n_jinja.py` 的 `I18nEnvironment` 在编译期把模板里的中文文本（HTML 文本、属性、script 字符串、Jinja 字符串字面量）自动包成 `tr('中文')`；77 个模板无需逐字改写。模板全局函数名用 `tr`，避免与循环中常见的 `t` 变量冲突。
- **动态文案**：菜单名来自 Python 注册表、状态徽章来自模型字典，模板编译期包装不到；`app/utils/i18n_context.py::localize_menu()` 在上下文注入时翻译侧栏与面包屑（保留 `name_zh` 供折叠键与中英双语检索），状态/类型/量纲等变量输出在模板中以 `|tr` 过滤器翻译（权限总览、回收站类型、角色名与备注、操作日志标签、质检判定、看板状态等均已接入）。Flash 提示同样经 `tr()` 输出。
- **整句词条防拼接**：短词（如「工单」「打卡」「管理」）会在长句中被最大匹配切中，产生「Leave管理」「采购Receipt Notes号」「Total 1 recordsRecords」这类中英拼接。`app/services/i18n_entries_ui.py` 集中维护 650+ 条整句 UI 词条，按整句优先命中，彻底消除拼接；扫描全部模板可见文案确认仅语言名「中文」外无残留静态中文。
- **表单校验提示国际化**：`app/utils/i18n_wtforms.py` 在 `Field.gettext` 层把 WTForms 内置英文消息（This field is required. / Number must be between… 等）映射成中文源文案再按当前语言翻译，并在 `Field.validate` 出口翻译自定义中文 message——中文界面显示中文提示，切到英/日/韩自动跟随，全站表单通用，无需逐模板改写。数字范围提示的 `%(min)s` 等占位符保留给 WTForms 格式化。
- **运行时本地查表**：`app/services/i18n_service.py` 按当前语言从「内置词条 + 数据库词条」查译文，长句按词条最大匹配逐片段翻译，未收录的片段保留中文。数据库词条优先于内置词条；采集时尚未翻译的空词条不参与匹配，不会遮挡短词。
- **WTForms 文案**：`app/utils/i18n_wtforms.py` 把 `Label.text` 改成读取时翻译的 property，并 patch `Label.__call__`、`SubmitInput.__call__`、`Select.__call__`，覆盖 `{{ form.x.label.text }}` 直接读属性、提交按钮、下拉框选项（请假类型/单位/仓库等枚举）三类运行时文案；validator 错误文案保持中文（不影响业务语义）。
- **配置数据国际化**：角色/部门/物料分类/计量单位/仓库/工序/不良原因/文件分类，以及权限点、回收站类型、操作日志标签等系统配置，采用独立的 `|ct` 过滤器和 `app/services/config_i18n.py`，**只做整条精确匹配**（数据库词条 → 内置配置词条 → 通用整句词条 → 原文），不会被短词拆成中英拼接；管理员在中文界面配置一次，译文在字典里填一次，各语言页面与下拉框共用。详见下文「配置数据国际化」。
- **刻意不翻译的内容**：人名、产品名、物料名、客户/供应商名、具体仓位描述、备注、文件名、操作日志摘要、FAQ 问答内容等属于用户维护的业务数据，保持原文——界面语言切换不改变业务数据，避免机器片段翻译产生语义错乱。
- **零外部依赖**：不联网、不调用任何翻译 API、不新增 pip 包；`requirements.txt` 未变化。

### 字典翻译维护

超级管理员进入【系统管理 → 字典翻译】(`/system/translations`，权限 `system.i18n.manage`)：

1. 列表按创建时间倒序分页，展示中文原文与英/日/韩四列对照，支持按原文或译文查询、按分类筛选。
2. 【导入内置词条】把 1691 条常用文案写入字典（幂等，可重复点击），随后可逐条修改四种译文；已采集但译文为空的词条会被自动回填内置译文。
3. 【采集页面中文】自动扫描 95 个模板里尚未收录的中文文案入库（首次约新增 2200+ 条），未翻译的自动保留中文，按需维护即可。
4. 【同步配置数据】把角色/部门/分类/单位/仓库/工序/不良原因/文件分类的名称与备注，以及权限点、回收站类型、操作日志标签、字典分类等系统配置收进字典，类别标记为「配置数据」；幂等、只补缺失项，不覆盖已填译文。新增配置项后重新点击即可。
5. 点【新增词条】或行内【编辑】打开弹窗表单，维护中文原文与三种译文、分类、启用状态；原文不能重复。停用词条不参与翻译。
6. 单条删除与勾选后的【批量删除】走统一软删除流程，可在【系统管理 → 回收站】按“字典词条”类型恢复；恢复后翻译立即生效。
7. 字典变更后自动清除进程内翻译缓存，无需重启服务。

### 配置数据国际化（配置一次，多语言共用）

- **适用范围**：`app/services/config_i18n.py::CONFIG_MODELS` 声明的角色、部门、物料分类、计量单位、仓库（含位置）、工序、不良原因、文件分类，以及 `PERMISSION_REGISTRY`、回收站类型、操作日志模块/动作、语言名、字典分类等系统标签。业务数据（客户/供应商/员工/产品/物料、单据备注、文件名、FAQ 问答）不在范围内。
- **翻译口径**：模板用 `|ct`、Python 侧用 `config_text()`；优先级为「数据库词条（类别=配置数据）→ 内置配置词条 → 通用整句词条 → 中文原文」。全程整条精确匹配，不像 `|tr` 那样按片段最大匹配，因此「生产部主管」这类未收录组合不会被拆成半中半英。
- **内置开箱即用**：示例部门（生产部/仓储部/综合部）、分类（五金件/包装耗材）、单位（个/盒/箱/千克/米）、仓库（原材料仓/成品仓）、工序（下料/机加工/组装/质检/包装）、内置角色名与备注等已有四语内置译文；管理员自定义项在【字典翻译 → 同步配置数据】后填写译文即可。
- **已有接入**：角色权限、权限点总览、操作日志、回收站、字典翻译页，以及部门树/员工列表、物料分类与单位档案、仓库档案、工序与不良原因、工艺路线、文件分类的下拉与列表；WTForms `SelectField` 选项优先走配置精确匹配，班次设置页的规则预览也随界面语言输出。

### 种子脚本

首次部署并迁移完成后执行一次（幂等）：

```bash
venv\Scripts\python.exe scripts\seed_i18n.py
```

脚本导入内置词条并采集模板中文，重复执行不产生重复数据、不覆盖已有译文。后台【导入内置词条】与【采集页面中文】共用同一套服务逻辑。

## 软件授权、发布包与组织架构

- **License 已落地**：支持两种商务口径——**一次性结清 → 永久授权**（无到期日），**分期付款 → 按月授权**（到期前用续期码延长，结清后在【系统管理 → 授权管理】点「结清，换发永久授权」）。许可文件为带 HMAC-SHA256 签名的离线 JSON，绑定服务器机器码，含 `max_seen_date` 防时钟回拨；`scripts/license_tool.py` 提供 `machine-code / issue / renew / verify` 四个子命令。强制开关 `LICENSE_ENFORCE=1` 开启后，到期或校验失败只降级为**只读**（可查、可导出、可打印，禁止写入），不锁业务数据；授权后台始终可访问以便现场修复。权限 `system.license.view` / `system.license.manage`。详见 `docs/项目交付与授权方案.md` 第 1 章。
- **密码与登录安全**：新密码至少 10 位、需含大写/小写/数字/特殊字符中至少 3 类，禁用 123456/admin123 等常见弱口令及与登录名/姓名/工号相关的密码；scrypt 加盐哈希存储，旧 PBKDF2 哈希在下次登录透明升级，默认 90 天有效期到期强制改密。连续失败 5 次锁定 15 分钟（环境变量 `LOGIN_MAX_ATTEMPTS` / `LOGIN_LOCK_MINUTES` 可配），成功登录清零并记录时间与 IP，每次失败写操作日志。
- **自定义报表**：【自定义报表 → 报表管理】按数据库表白名单自由选主表、关联表与关联字段、展示字段、筛选条件（等于/包含/区间/属于/空值）与排序，保存后可预览执行并导出带 BOM 的 UTF-8 CSV。定义只存表名/字段名不含 SQL 片段，条件值全部参数绑定；密码哈希、签名等敏感字段不开放，单次最多 5000 行。权限 `report.view` / `report.manage`。
- **标签打印**：【标签打印】支持物料、产品、货架/库位、仓库四类对象的标签模板，编码类型可选 CODE128 条形码或 QR 二维码，服务端生成 SVG，无外网与字体依赖；按模板尺寸批量排版，`@media print` 只输出标签。货架/库位取自物料档案的存放位置并自动去重。权限 `label.view` / `label.manage`。依赖新增 `segno` 与 `python-barcode`（均为宽松协议）。
- **并发与过载**：目标 200 并发用户。Waitress 工作线程默认 32（`SERVER_THREADS`），MySQL 连接池 20 + 溢出 40（`DB_POOL_SIZE` / `DB_MAX_OVERFLOW`），开启 `pool_pre_ping` 与 3600s 回收；高频查询字段补索引。过载闸门默认限制同时 180 个请求（超出 503），按 IP 限流普通 300 次/分、登录 20 次/分、报表导出打印 30 次/分（超出 429）。`/system/health` 供管理员查看并发与限流计数；`scripts/load_test.py --users 200 --rounds 3` 可复现实测。
- **数据归档**：终态且超过保留天数（默认 180 天，`ARCHIVE_AFTER_DAYS` 可配）的工单、订单、质检、请假/加班、薪资与考勤记录标记为 `archived_at`，全局 ORM 过滤使业务页面**默认不查归档数据**；【系统管理 → 数据归档】查看数量、批量归档、单条恢复与勾选后的【批量恢复】，批量恢复会在同一事务内逐条判定并汇总失败项；进行中单据不会被归档，归档不等于删除。权限 `system.archive.manage`。
- **干净发布包**：`scripts/build_release.py` 生成 `dist/factory-mgmt-<version>/` 与 zip，只含完整源码、全部迁移脚本（head `e2f3a4b5c6d7`）、配置模板、部署脚本与项目文档；**不含 `.env`、数据库文件、备份、上传/头像、测试资产与任何业务数据**。`scripts/seed_system.py --verify` 在现场只写入权限点、内置角色、admin 超管、班次、考勤配置、国际化字典与 FAQ，并断言业务表为空；`scripts/seed.py` 是开发演示脚本，生产环境不要执行。实测：干净库初始化 55 权限 / 10 角色 / 1 超管 / 2 班次 / 1 考勤配置 / 2397 词条 / 80 FAQ，重复执行全为 0，业务表为空。
- **前端全量翻译**：`scripts/complete_frontend_i18n.py` 与 `tests/test_i18n.py` 对 `app/templates`、`app/static` 中所有页面可见中文逐条收录四语词条；静态文案/系统配置随语言切换，业务数据（人名、客户、产品、物料、备注等）保持原文。单字词条不参与长句切分，避免未知文本被切碎。
- **许可文件来源**：【授权管理 → 导入许可文件】的 JSON 由实施方用 `scripts/license_tool.py` 离线签发，客户先在授权页下载机器码交给实施方；签发工具、命令、文件格式与结清换永久流程见 `docs/许可文件签发说明.md`。
- **非源码一体化部署**：提供 `Dockerfile`、`docker-compose.yml`、`docker/entrypoint.sh` 与 `.dockerignore`，镜像名固定为 `factory-mgmt-app:latest`；客户只需载入镜像并执行 `docker compose up -d`，由容器自动迁移到 head `e2f3a4b5c6d7`、初始化系统数据并以 32 线程启动。依赖已锁定为 Flask 2.2.5 + Werkzeug 2.3.3（浮动版本会装到 Flask 3.x 导致 Flask-WTF 无法导入 `Markup`）；国内网络拉取基础镜像报 `Bad Gateway` 时先从镜像源拉取并打回标准标签。本机实测：迁移与初始化成功、登录页中英文均 200、登录后工作台 200；详见 `docs/非源码一体化部署方案.md`。交付包自带应用与 MySQL 双离线镜像，断网环境可直接 `docker load`，compose 为纯镜像部署不含 build。
- **业务数据清理**：`scripts/reset_business_data.py --dry-run/--yes` 在备份后清空 40 张业务表（含回收站中的软删业务行），保留账号、RBAC、部门/班次/单位/分类/仓库/不良原因、字典/FAQ、授权、审计、报表与标签模板；执行后 `seed_system.py --verify` 通过。
- **接口对齐与验收报告**：`scripts/generate_acceptance_report.py` 运行全量 pytest 并输出 `reports/接口对齐报告.md/html`，列出 52 个菜单入口对应的 endpoint、URL、方法与权限；`tests/test_route_acceptance.py` 对所有无参数 GET 页面断言无 500。200 并发压测结果见 `reports/load_test_200.md`。
- **组织架构**：23 个蓝图、61 张表、16 个菜单分组（52 个入口）、55 个权限点、10 个内置角色；用户单部门多角色、部门树负责人自动获得本部门及子部门数据权限、superadmin 硬放行；商务授权与系统 RBAC 相互独立。详见 `docs/项目交付与授权方案.md` 第 3 章。
- **FAQ 操作 SOP**：`app/services/faq_handbook.py` 是唯一内容源（当前 80 条 / 21 分类），本轮新增授权买断与按月、自定义报表、标签打印、密码与登录锁定、并发过载、数据归档等 SOP；命令行与后台【一键导入操作手册】共用，按问题幂等、不覆盖管理员编辑。

## 技术栈

- Flask 2.2+ 应用工厂 + Flask-SQLAlchemy + Flask-Login + Flask-WTF + Flask-Migrate
- Bootstrap5（**本地托管**，非 CDN）+ Jinja2 服务端渲染，中文界面
- 数据库：MySQL（当前项目库 `FactoryManagementSystem`，见根目录 `.env`）/ SQLite（开发验证，`DB_ENGINE=sqlite`）

## 第三方组件与商用合规

- **合规结论**：全部依赖为 MIT / BSD / Apache / CC0 / ZPL 等宽松协议，**明确允许商用闭源与接单交付**，无 GPL/AGPL/LGPL 传染性协议、无 GLM/大模型组件。完整审计清单见 `docs/COMPLIANCE.md`。
- **前端**：Bootstrap 5.3.0 + Bootstrap Icons（MIT / SIL OFL），本地放在 `app/static/vendor/`，无 CDN 外链、无数据外传。
- **已清理**：旧论文查重系统遗留的 ML 技术栈（43 个包，含 LGPL-2.1 的 gensim、torch、transformers 等），源码早已不引用，已全部从 venv 卸载；另清除了论文库脚本 `setup.sql`、旧 DB 备份、2378 个孤立上传文件（保留数据库在用的 5 个）、空 `services/` 包与 Python 缓存；清理后全量测试仍通过，当前基线 910 passed。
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
- 执行 `scripts/seed.py` 写入权限点、角色和账号（幂等，同时写入演示业务数据，适合开发验证）。

**正式交付请用干净发布包**：`python scripts/build_release.py` 生成 zip，现场按 `RELEASE_NOTES.md` 执行 `flask db upgrade` 后用 `python scripts/seed_system.py --verify` 初始化，只建系统管理数据且断言业务表为空；不要在生产环境执行 `seed.py`。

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

## 免 Docker 一键绿色包（Windows，开箱即用）

针对「Docker 配置复杂、全英文不友好、陌生电脑什么都不装」的场景提供**第二种交付方式**，与 Docker 方案**二选一**：Docker 适合实施方统一管理容器；一键绿色包把 **Python 运行时与全部依赖都打进包里**，客户只需解压并双击 `一键启动.bat`，无需安装 Python、pip、MySQL 或任何软件，也无需联网。两者使用同一套业务代码与数据库迁移链，功能一致。

**实施方构建**（构建机需联网，客户机全程离线）：

```bat
venv\Scripts\python.exe scripts\build_portable.py
venv\Scripts\python.exe scripts\build_portable.py --output D:\交付\factory.zip
venv\Scripts\python.exe scripts\build_portable.py --skip-runtime   :: 调试用，产物不可交付客户
```

产物 `dist/factory-mgmt-portable-v1.1.0.zip`（约 38 MB，zip 顶层即部署内容）。构建脚本会：下载官方 `python-3.10.11-embed-amd64.zip` 到 `runtime/`（python.org 不通时自动切换华为云/清华镜像）；修改 `python310._pth` 启用 `site` 与 `site-packages`，并加入 `..` 让包根目录可导入；用 get-pip.py 引导 pip；下载全部 wheel（含 python-docx 源码包所需的 setuptools/wheel）并**离线预装进 `runtime/Lib/site-packages`**；最后用内置运行时自检 `import flask, waitress, sqlalchemy, alembic`。`app/`、`scripts/`、`config.py`、`start_server.py`、`deploy_menu.py` 编译为同目录 `.pyc`（业务源码为零），保留 Jinja2 模板、静态资源、Alembic 迁移 `.py`、`requirements.txt`、`.env.example` 与全中文说明。

**客户只需一步**：解压 → 双击 `一键启动.bat`。首次运行自动生成最小 `.env`（随机密钥 + 自动开浏览器，**不写任何 DB_***，config.py 自动回退根目录 SQLite）→ 建表并标记迁移版本（幂等）→ 初始化系统管理数据 → 启动 Waitress → 打开浏览器；以后双击只启动服务。默认管理员 admin / admin123。停止服务用 `部署助手.bat` 菜单 8 或直接关闭服务窗口。

**部署助手**（高级操作，同样全中文）：`1` 环境信息（内置 Python/依赖/数据库连通性）、`2` 依赖自检（已内置，无需安装/联网）、`3` 配置外部 MySQL（可选，客户已有 MySQL 时）、`4` 初始化数据库与系统数据、`5` 查看机器码、`6` 导入许可并可选 `LICENSE_ENFORCE=1`、`7` 启动、`8` 停止、`0` 退出。异常只显示中文原因，原始输出写入 `部署日志/`。许可流程：`5` → 发给实施方 → `6`；默认 `LICENSE_ENFORCE=0` 演示模式，`=1` 时无效/到期只读降级，不锁业务数据。

**版本约定**：业务 `.pyc` 与包内 Python 3.10.11 强绑定，**必须用包内 runtime，不要用客户系统 Python 替换或执行**；换平台/换 Python 版本须在构建机重新打包。SQLite 空库采用直接建表+标记迁移版本（历史迁移含 SQLite 不支持的约束变更），已有库与 MySQL 走正常迁移。SQLite 适合单机/演示，生产可选外部 MySQL。

**约定**：部署助手是独立 Python 运维脚本、非 Web 页面，文案**不进入 i18n 字典**、不新增权限点、不改 `PERMISSION_REGISTRY`，也不往前端模板加中文。测试 `tests/test_portable_deploy.py` 用 `--skip-runtime`（tmp_path、不下载）验证 pyc 编译、zip 结构、业务 `.py` 为零、bat 中文与包内 runtime 路径、默认 SQLite 配置、许可导入；详见包内「使用说明.txt」与 `docs/部署操作手册.md` 第 19 节。

## Linux 服务器一键绿色包（免 Docker / 免安装）

上面的 zip 绿色包面向 Windows；**Linux 服务器另有原生 tar.gz 绿色包**，同样把运行时与全部依赖打进包里，适用于「不能装 Docker、服务器没有 Python/MySQL、希望离线一键启动」的环境。三种交付路线功能完全一致，按需二选一：

| 路线 | 适用 | 目标机前置条件 | 交付物 |
|---|---|---|---|
| 源码部署 | 开发、有运维能力 | Python 3 + 依赖 + 可选 MySQL | `scripts/build_release.py` 干净发布包 |
| Docker 离线包 | 有 Docker、统一容器管理 | Docker Engine | `factory-mgmt-docker-v1.1.0.zip`（双镜像） |
| 一键绿色包 | 陌生电脑/服务器开箱即用 | **无**（仅 x86_64 + glibc 2.17+） | Windows zip / Linux tar.gz |

**实施方构建**（构建机需联网，客户机全程离线）：

```bat
venv\Scripts\python.exe scripts\build_linux_portable.py
venv\Scripts\python.exe scripts\build_linux_portable.py --output D:\交付\factory-linux.tar.gz
venv\Scripts\python.exe scripts\build_linux_portable.py --skip-runtime   :: 调试用，产物不可交付客户
```

产物 `dist/factory-mgmt-linux-portable-v1.1.0.tar.gz`（约 66 MB）。构建脚本下载 `python-build-standalone` 的 CPython 3.10.11（x86_64、glibc 2.17+，缓存在 `dist/cache/`，支持断点续传），把 `requirements.txt` 全部依赖下载为 **manylinux2014/cp310** wheel 并离线装入包内 `runtime/lib/python3.10/site-packages`（含 SQLAlchemy/lxml/greenlet 的 C 扩展）；`app/`、`scripts/`、`config.py`、`start_server.py`、`deploy_menu.py` 编译为 `.pyc`（业务源码零泄漏），保留模板、静态资源、Alembic 迁移源码与全中文说明；三个 `.sh` 脚本 LF 换行并保留 755 可执行位。

**客户只需两条命令**：

```bash
mkdir -p /opt/factory && cd /opt/factory
tar -xzf factory-mgmt-linux-portable-v1.1.0.tar.gz
bash 一键启动.sh
```

首次运行自动生成最小 `.env`（随机密钥、`OPEN_BROWSER=0` 适配无图形界面服务器、**不写任何 DB_***，自动回退根目录 SQLite）→ 建表并标记迁移版本（幂等）→ 初始化系统管理数据 → 启动 Waitress 并在终端打印本机/局域网访问地址。默认管理员 admin / admin123。以后执行 `bash 一键启动.sh` 只启动服务；`Ctrl+C` 或 `bash 停止服务.sh` 停止。

**部署助手**（`bash 部署助手.sh`）：菜单与 Windows 版一致（环境信息/依赖自检/数据库配置/初始化/机器码/导入许可/启动/停止），异常只显示中文原因，原始输出写 `部署日志/`。许可流程相同：菜单 5 取 16 位机器码 → 实施方离线签发 → 菜单 6 导入并可启用 `LICENSE_ENFORCE=1`，无效/到期只读。SQLite 数据文件 `factory_mgmt.db` 位于部署目录，备份直接复制该文件与 `data/`；生产可选外部 MySQL（菜单 3 配置，助手会自动建空库并走迁移链）。

**开机自启**（可选 systemd）：`ExecStart=/opt/factory/runtime/bin/python3.10 /opt/factory/start_server.pyc`，`WorkingDirectory=/opt/factory`。**版本约定**：业务 `.pyc` 与包内 Python 3.10 强绑定，必须用包内 runtime，勿换成系统 Python；换平台/换 Python 版本须在构建机重新打包。

**Linux 机器码稳定性**：Linux 上 `uuid.getnode()` 在 WSL 等环境每次进程启动都可能返回随机 MAC，导致机器码漂移、许可失效；现改为优先读 `/etc/machine-id`（回退网卡 MAC / Windows 仍用 MAC），且 Linux 平台标识不含内核版本，内核升级不影响既有许可。部署助手的兜底算法同步一致。

**测试与验证**：`tests/test_linux_portable.py` 12 项用 `--skip-runtime` 离线验证 tar.gz 结构、脚本 LF/执行位、字节码魔数、业务 `.py` 为零、服务器默认不开浏览器、包内 runtime 优先、机器码稳定性与中文说明；正式包再校验自带 Linux ELF 运行时与离线依赖。全量测试 **910 项**（898 + Linux 方案 12）。已在 WSL Ubuntu（x86_64）按陌生机器流程实测：解压即用、SQLite 初始化、登录页 200/首页未登录 302、机器码稳定且永久许可导入生效。详见包内「使用说明-Linux.txt」与 `docs/非源码一体化部署方案.md` 第 10 节。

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

# 首次部署再写入帮助中心 FAQ 种子（80 条操作手册，幂等，不覆盖管理员编辑；也可登录后台点【一键导入操作手册】）
venv\Scripts\python.exe scripts\seed_faq.py

# 首次部署写入国际化字典（内置词条 + 采集模板中文，幂等；也可登录后台【字典翻译】页导入）
venv\Scripts\python.exe scripts\seed_i18n.py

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

迁移脚本已全部入库，仓库中是**一条线性迁移链**，当前 head 为 `d5e6f7a8b9c0`。日常部署只需 `upgrade`，**不要重复执行 `flask db migrate` 生成新脚本**。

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
  → a2b3c4d5e6f7  FAQ 条目表 faq_items
  → b3c4d5e6f7a8  国际化字典表 translation_entries
  → c4d5e6f7a8b9  考勤班次配置表 attendance_configs + 班次设置权限
  → d5e6f7a8b9c0  多班次 shifts 表 + users.shift_id + 白班/夜班种子
  → e6f7a8b9c0d1  加班申请单 overtime_requests
  → f7a8b9c0d1e2  密码安全与登录失败字段
  → a8b9c0d1e2f3  软件授权 license_records / license_payments
  → b9c0d1e2f3a4  自定义报表 custom_reports
  → c0d1e2f3a4b5  标签模板 label_templates
  → d1e2f3a4b5c6  并发查询索引
  → e2f3a4b5c6d7  数据归档 archived_at（head）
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
# 全量 pytest（当前 910 项，约 3 分钟；未安装 pytest 时先执行 python -m pip install pytest）
venv\Scripts\python.exe -m pytest tests -q

# 端到端冒烟（39 项）：脚本按"单次/新库"设计，运行前须从零建库，
# 否则第二次运行会因数据累积（签到已存在、库存累计、消息重复）出现失败。
# 从零建库：删除根目录 factory_mgmt.db → flask db upgrade → scripts\seed.py
venv\Scripts\python.exe scripts\smoke_test.py

# 自动生成接口对齐 + 全量测试报告（Markdown/HTML）
venv\Scripts\python.exe scripts\generate_acceptance_report.py

# 200 并发压测（压测环境执行，必要时临时放宽单 IP 限流）
venv\Scripts\python.exe scripts\load_test.py --url http://127.0.0.1:5000 --users 200 --rounds 3

# 清空业务数据（先自动备份，保留系统管理数据；务必先看 --dry-run）
venv\Scripts\python.exe scripts\reset_business_data.py --dry-run
venv\Scripts\python.exe scripts\reset_business_data.py --yes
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
  models/            # SQLAlchemy 模型（含 user/rbac/org/attendance/production/material/warehouse/partner/unit/file/chat/system/help/i18n 等）
  forms/             # Flask-WTF 表单（含 i18n 字典翻译表单）
  routes/            # 蓝图（auth/main/hr/rbac/attendance/production/material/warehouse/files/chat/system/data_import/sales/purchase/cost/payroll/quality/stockops/help/i18n）
  services/          # 业务事务（库存/考勤与班次配置/聊天/日志/通知/导出/CSV-Excel 导入/批量删除注册服务/FAQ 本地检索与动态答案渲染/操作手册数据与导入/国际化本地查表 i18n_service + 整句 UI 词条 i18n_entries_ui + 配置数据国际化 config_i18n）
  utils/             # 权限与菜单注册表/时间工具/数据权限范围/头像 URL 口径/统一分页与排序/Jinja 国际化环境/WTForms 翻译补丁
  templates/         # Jinja2 模板（全部继承 base.html，含 help/ 帮助中心与 i18n/ 字典翻译模板）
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
scripts/seed.py      # 基础种子数据（幂等；含演示业务数据，仅开发验证用）
scripts/seed_system.py  # 发布包专用：只播种系统管理数据，--verify 断言业务表为空
scripts/build_release.py  # 构建干净发布包（源码+迁移+系统管理初始化，无业务数据）
app/services/faq_handbook.py  # 操作手册 80 条问答数据 + 幂等导入服务（脚本与后台共用）
scripts/seed_faq.py  # 帮助中心 FAQ 种子脚本（调用 faq_handbook，按问题幂等；同步旧考勤口径为动态占位符，不覆盖其他编辑）
scripts/seed_i18n.py  # 国际化字典种子脚本（内置词条 + 采集模板中文，幂等）
migrations/          # 单一线性 Alembic 迁移链，head=e2f3a4b5c6d7
tests/               # pytest 套件（当前 910 项，含 Linux 绿色包 12 项、我的单据页签与工作台审批入口 3 项、导入模板空白化 3 项、质检单被检对象互斥 3 项、功能交付守卫 6 项、看板相关验证 25 项、列表备注列验证 12 项、备注查询验证 10 项、头像验证 14 项、树形样式验证 4 项、弹窗录入验证 24 项、批量删除验证 10 项、分页基础设施 8 项、全站分页接入 8 项、FAQ/帮助中心验证 33 项（检索单测 12 + Web 集成 21，含操作手册导入与幂等、分类下拉框）、全站回车交互验证 14 项（全局回车 10 + 查询栏回车与模糊查询 4）、菜单分组与排序锁定 3 项、聊天 UI 约定 2 项、国际化验证 33 项（含打卡/请假/月度整句翻译、系统标签页、WTForms label/选项、状态标签、新模块四语、运行时消息与前端中文全量词条）、配置数据国际化 6 项、考勤班次配置 8 项、登录拦截验证 45 项（含历史 remember_token 失效与清除、关闭网站重新登录 6 项）、表单校验提示国际化 4 项、L2 有限产能排程 73 项（实现 44 + QA 独立验证 29）、多班次与按时段排程 17 项、加班申请与统一待我审批 9 项、成本核算两步流程 2 项、薪资单两步保存 3 项、密码安全 6 项、软件授权 8 项、自定义报表 5 项、标签打印 3 项、过载保护 5 项、数据归档 6 项、路由可达性验收 1 项））
docs/                # PRD / 架构设计 / 类图与时序图
```
