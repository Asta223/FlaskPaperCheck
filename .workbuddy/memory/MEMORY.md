# 项目长期记忆：小型工厂管理系统（原 FlaskPaperCheck 查重系统改造）

## 强制约定
- **每更新一个功能点必须同步 README.md**（功能清单/权限表/菜单/测试数/迁移 head/依赖/部署步骤），硬性要求。
- **新增页面/功能必须检查权限 + README**：守卫 `tests/test_feature_governance.py`（路由登录/权限装饰器、公开入口白名单、权限码在 PERMISSION_REGISTRY、README 权限表同步等 6 项）。README 有「新增页面/新功能的交付检查清单」6 条。
- **国际化边界**：系统配置类数据（角色/部门/分类/单位/仓库/工序/不良原因/文件分类/班次）用 `|ct`/`config_text()` 整条精确匹配翻译；业务数据（人名/客户/供应商/产品/物料/备注/文件名/FAQ）保持原文，禁止 `|tr` 片段翻译业务数据。

## 当前形态
- 单体 Flask 2.2.5 + Jinja2 + Bootstrap5 + Flask-Login/WTF/Migrate + Waitress，服务端渲染，中文界面，内网部署；原论文查重业务全删。
- 蓝图：auth/main/hr/rbac/attendance/production/material/warehouse/files/chat/system；模型/表单拆包 app/models、app/forms；服务 app/services；工具 app/utils。
- RBAC：PERMISSION_REGISTRY 唯一声明（模块.动作两级），superadmin 硬放行；MENU_REGISTRY 按权限过滤。当前 55 权限、10 内置角色（含 seller/buyer/accountant/quality）。
- 时间统一 Asia/Shanghai naive，走 utils/time_utils.now()。软删 SoftDeleteMixin + with_loader_criteria；删除=隐藏不物理删，回收站/归档/批量恢复。
- DB 环境变量驱动（DATABASE_URL 或 DB_*），sqlite 用根目录 factory_mgmt.db；开发机 MySQL 5.5 `FactoryManagementSystem`(root/123)。config.py 的 `_load_dotenv()` 自读 .env，无 DB 配置回退 sqlite。迁移 head `e6f7a8b9c0d1`（多班次）。
- 账号：admin/admin123（首登改密）；示例 leader1/keeper1/producer1/staff1/arch1／123456；无自助注册。
- 验证：`DB_ENGINE=sqlite venv/Scripts/python.exe -m pytest tests -q`（898 passed）；冒烟 `scripts/smoke_test.py` 39 项（须先删库重建，非幂等）。

## 关键能力
- 生产/P3 经营闭环：L1 倒排（工作日）+ L2 有限产能 + 按时段排产（白/夜多班次、跨天归上班日、跳休息、跳周末）；接单→采购→生产→质检→出入库→成本/薪资，非完整 ERP。
- 单据前缀 SO/DN/PO/RN/QC/TK/TR + 日期 + 4 位序号；名称/单位/系数存快照，金额服务端算；库存联动走 apply_stock_document / _apply_delta（行锁 + StockLedger）。
- 分页 utils/pagination.py + render_pagination 宏；批量删除 /system/bulk-delete（33 handler）；回收站彻底删除 purge_record。
- 头像 data/avatars/ + utils/avatar.py；License 机器码(HMAC) 永久/按月/只读降级；自定义报表；密码策略/登录失败锁定/会话标签页绑定；OverloadGuard + Waitress 32 线程；归档/批量恢复；200 并发 P95 4.048s。
- i18n 2410 词条、FAQ 80 条（业务数据不翻译）；四语字典 + config_i18n。

## 部署交付（2026-12-05）
- Windows 绿色包 `dist/factory-mgmt-portable-v1.1.0.zip`（38.5MB，嵌入式 Python 3.10.11 + SQLite + sourceless pyc + 全中文菜单/说明，零安装双击即用）。
- Linux 绿色包 `dist/factory-mgmt-linux-portable-v1.1.0.tar.gz`（66.5MB，自带 CPython 3.10.11 + manylinux wheel + 中文 .sh，x86_64/glibc≥2.17，`tar -xzf` 后 `bash 一键启动.sh`）；WSL Ubuntu 实测通过。Linux 机器码必须读 `/etc/machine-id`（uuid.getnode 在 WSL 每次变），Windows 算法不变。
- Docker 离线双镜像包 `dist/factory-mgmt-docker-v1.1.0.zip`（283MB，mysql:5.7 + app tar，断网 `--pull never` 实测通过）。
- 构建脚本 `scripts/build_portable.py`、`scripts/build_linux_portable.py`、`scripts/deploy_menu.py`；全量测试 910 passed（绿色包 11 + Linux 12）。文档 docs/PRD*.md、ARCHITECTURE*.md、部署操作手册第 20 节、非源码一体化部署方案第 10 节、许可文件签发说明；reports/接口对齐报告.md/html、reports/load_test_200.md。
- 坑：build 脚本临时目录清理可能被环境 safe-delete 钩子拦截（SystemExit），统一走 `_cleanup_quietly()` 忽略，否则全量测试会出现 E/F。

## 重要坑位（保留）
- MySQL 5.5 TEXT 列无 server_default；复合唯一索引被外键借用，删前补普通索引；QA 连 MySQL 时外层 REPEATABLE READ 快照看不到嵌套 context 新插入行；`alembic_version` 严禁手工 stamp/upgrade。
- `/warehouse/doc_list` 是 endpoint，真实 URL `/warehouse/docs`；base.html JS 注释文字会被测试扫描；recycle_restore 内不要重复局部 import Material（UnboundLocalError）。
- 分支污染事故靠 reflog 悬空提交 `00a6aa0` 救回 L1（已 commit 9742717）；后续交付用 git archive 干净检出验证（曾发生 .gitignore 误伤 app/models/）。
