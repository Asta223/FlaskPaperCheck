# 非源码一体化部署方案

目标：向客户交付**不含源码目录、不需要客户安装 Python 依赖**的一体化运行环境，客户只需一条命令即可启动应用与数据库。

本方案采用 Docker 镜像交付：构建阶段把源码、模板、静态资源、迁移与依赖打进镜像；客户拿到的是镜像与 `docker-compose.yml`，不再单独分发 Python 源码。业务数据保存在 Docker 卷中，升级镜像不会丢失数据。

## 1. 交付物

| 文件 | 用途 |
|---|---|
| `Dockerfile` | 构建应用镜像（Python 3.11 + 依赖 + Waitress） |
| `docker-compose.yml` | 同时启动应用与 MySQL 5.7，带健康检查和数据卷 |
| `docker/entrypoint.sh` | 容器启动时自动迁移、初始化系统数据、启动服务 |
| `.dockerignore` | 排除 venv、本地数据库、备份、密钥与测试代码，避免打进镜像 |
| `requirements.txt` | 依赖已锁定到已验证版本（Flask 2.2.5 / Werkzeug 2.3.3 等），禁止用浮动版本 |
| `dist/factory-mgmt-v1.1.0.zip` | 源码/文档/迁移发布包（内部备份与审计用，不交付客户） |

## 2. 构建镜像

镜像名已在 `docker-compose.yml` 中固定为 `factory-mgmt-app:latest`，不随项目目录名变化。

**方式 A（推荐，构建机已配置 Registry Mirrors）**：Docker Desktop 的 `~/.docker/daemon.json` 配好 `registry-mirrors` 后，`docker pull`/`docker compose build` 会自动走国内镜像源，拉到的仍是标准镜像名，无需手动打标签：

```bash
cd 项目目录
docker compose build
docker save factory-mgmt-app:latest -o factory-mgmt-app.tar
```

**方式 B（镜像源未配置时的兜底）**：直接拉取可能报 `failed to fetch oauth token: Bad Gateway`。从可用镜像源拉取基础镜像并打回标准标签，再构建（Dockerfile 与 compose 保持标准镜像名不变，客户侧不受影响）：

```bash
docker pull docker.1ms.run/library/python:3.11-slim
docker tag docker.1ms.run/library/python:3.11-slim python:3.11-slim
docker pull docker.1ms.run/library/mysql:5.7
docker tag docker.1ms.run/library/mysql:5.7 mysql:5.7

cd 项目目录
docker compose build
docker save factory-mgmt-app:latest -o factory-mgmt-app.tar
```

**注意**：Docker Desktop 的 `~/.docker/daemon.json` 中不要加 `proxies` 段（WSL2 引擎不接受，会导致启动失败报 "Cannot start server / access is denied"）。代理应在 Docker Desktop 设置界面的 Proxy 页配置；国内网络直接用 Registry Mirrors 即可，无需代理。

把 `factory-mgmt-app.tar`、`docker-compose.yml`、`docker/entrypoint.sh` 和一份 `.env.example` 复制给客户。客户不需要 Python 源码。也可直接使用交付包 `dist/factory-mgmt-docker-v1.1.0.zip`（含上述全部文件及客户启动步骤）。

## 3. 客户启动

在客户机上准备 `.env`（只需填写密钥与数据库口令）：

```env
SECRET_KEY=更换为随机长字符串
LICENSE_SIGNING_KEY=实施方保管的签名密钥
DB_PASSWORD=替换为强口令
APP_PORT=5000
SERVER_THREADS=32
LICENSE_ENFORCE=0
```

然后执行：

```bash
docker load -i factory-mgmt-app.tar
docker compose up -d
docker compose logs -f app
```

首次启动会自动：

1. 等待 MySQL 健康检查通过；
2. 执行 `flask db upgrade` 到迁移 head；
3. 执行 `scripts/seed_system.py` 写入权限、角色、管理员、班次、考勤配置、字典与 FAQ（幂等，不写业务数据）；
4. 以 Waitress 32 线程启动应用，监听 5000 端口。

浏览器访问 `http://{服务器IP}:5000`，用 `admin/admin123` 首次登录并修改密码。

## 4. 升级与回滚

```bash
# 升级：载入新镜像后重建 app 容器，数据卷保持不变
docker load -i factory-mgmt-app-new.tar
docker compose up -d --no-deps --force-recreate app

# 回滚：载入旧镜像后重复上面命令；数据库迁移是单线增量，回滚镜像前先备份数据库卷
docker compose exec db mysqldump -uroot -p"$DB_PASSWORD" FactoryManagementSystem > backup.sql
```

应用镜像内不含数据库文件；业务数据与上传文件分别在 `mysql_data`、`app_data`、`app_backups` 三个卷中。

## 5. 与 License 的关系

发布镜像**不含任何许可文件**。首次启动默认 `LICENSE_ENFORCE=0`，便于实施与导入许可；正式启用授权时：

1. 客户在【系统管理 → 授权管理】下载机器码；
2. 实施方按 `docs/许可文件签发说明.md` 签发 JSON 许可文件；
3. 客户导入许可；
4. 把 `.env` 中 `LICENSE_ENFORCE` 改为 `1` 并重启 app 容器。

到期只进入只读模式，不会删除业务数据。

## 6. 备份与恢复

```bash
# 备份
docker compose exec db mysqldump -uroot -p"$DB_PASSWORD" --single-transaction FactoryManagementSystem > backup.sql
docker compose cp app:/app/data ./data-backup

# 恢复
docker compose exec -T db mysql -uroot -p"$DB_PASSWORD" FactoryManagementSystem < backup.sql
```

建议把备份命令加入宿主机定时任务，并保留最近 30 天副本。

## 7. 容量与并发

默认 `SERVER_THREADS=32`，连接池 `pool_size=20`、`max_overflow=40`，配合 13 个高频查询索引、IP 限流和并发闸门，目标支持 200 并发用户。压测脚本：

```bash
python scripts/load_test.py --url http://127.0.0.1:5000 --users 200 --rounds 3
```

生产环境必须使用 MySQL 数据卷，SQLite 仅用于开发测试。

## 8. 本机实测记录

在一台已安装 Docker Desktop 的 Windows 机器上完成端到端验证，结果如下：

- 基础镜像从国内源拉取并打回标准标签后，`docker compose build` 成功，应用镜像约 589 MB。
- `docker compose up -d` 后 db 健康检查通过，app 自动执行 20 余个增量迁移到 head `e2f3a4b5c6d7`，并初始化系统数据：权限 54、角色 10、词条 2410、FAQ 80、管理员 1。
- Waitress 以 32 线程监听 5000 端口；匿名访问登录页 200、未登录访问工作台 302、登录后工作台 200，登录页中英文均 200。
- 应用镜像约 589 MB，业务数据位于 `mysql_data`、`app_data`、`app_backups` 三个卷，重建镜像不丢数据。

**依赖版本必须锁定**：早期 `requirements.txt` 使用 `Flask>=2.2.5`，容器内装到 Flask 3.1.3，导致 Flask-WTF 1.1.1 从 `flask` 导入已被移除的 `Markup` 而启动失败。现已固定为 Flask 2.2.5 + Werkzeug 2.3.3（与本机 887 项测试通过的环境一致），重建镜像后正常。修改依赖时不得把这两个约束改回浮动版本。

**离线交付包重建**：在 Registry Mirrors 生效的环境下重新 `docker compose build`，`docker save factory-mgmt-app:latest -o factory-mgmt-app.tar` 导出 141 MB 镜像 tar；连同 compose、entrypoint、`.env.example`、客户启动步骤与部署/授权文档打包为 `dist/factory-mgmt-docker-v1.1.0.zip`（约 146 MB，7 个文件）。已用 `docker load` 验证镜像可独立载入，并用新镜像重建 app 容器后页面仍正常（登录页中英文 200、未登录根路径 302）。
