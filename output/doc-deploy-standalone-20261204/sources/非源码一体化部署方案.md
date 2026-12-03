# 非源码一体化部署方案

目标：向客户交付**不含源码目录、不需要客户安装 Python 依赖**的一体化运行环境，客户只需一条命令即可启动应用与数据库。

本方案采用 Docker 镜像交付：构建阶段把源码、模板、静态资源、迁移与依赖打进镜像；客户拿到的是镜像与 `docker-compose.yml`，不再单独分发 Python 源码。业务数据保存在 Docker 卷中，升级镜像不会丢失数据。

## 1. 交付物

| 文件 | 用途 |
|---|---|
| `Dockerfile` | 构建应用镜像（Python 3.11 + 依赖 + Waitress） |
| `docker-compose.yml` | 同时启动应用与 MySQL 5.7，带健康检查和数据卷 |
| `docker/entrypoint.sh` | 容器启动时自动迁移、初始化系统数据、启动服务 |
| `dist/factory-mgmt-v1.1.0.zip` | 源码/文档/迁移发布包（内部备份与审计用，不交付客户） |

## 2. 构建镜像

在实施了本项目的构建机上执行：

```bash
docker compose build
docker save factorypapercheck-app:latest -o factory-mgmt-app.tar
```

把 `factory-mgmt-app.tar`、`docker-compose.yml`、`docker/entrypoint.sh` 和一份 `.env.example` 复制给客户。客户不需要 Python 源码。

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
