#!/bin/sh
set -e

cd /app

echo "[entrypoint] 应用数据库迁移..."
python -m flask db upgrade

echo "[entrypoint] 初始化系统管理数据（幂等）..."
python scripts/seed_system.py

echo "[entrypoint] 启动 Waitress（线程 ${SERVER_THREADS:-32}）..."
exec python start_server.py
