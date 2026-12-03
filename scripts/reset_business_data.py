# -*- coding: utf-8 -*-
"""清空业务数据，保留系统管理与基础配置数据（含回收站业务行一并清空）。

用法：
    python scripts/reset_business_data.py --dry-run
    python scripts/reset_business_data.py --yes

执行前自动用 mysqldump 备份 MySQL 库到 backups/；SQLite 则复制数据库文件。
"""
import argparse
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app, db  # noqa: E402
from sqlalchemy import text  # noqa: E402

# 保留：账号/RBAC、组织与系统配置、字典/FAQ、授权、审计与用户自定义报表/标签模板
KEEP_TABLES = {
    'users', 'roles', 'permissions', 'role_permissions', 'user_roles',
    'departments', 'shifts', 'attendance_configs', 'cost_configs',
    'units', 'material_categories', 'file_categories', 'defect_reasons',
    'warehouses', 'translation_entries', 'faq_items',
    'license_records', 'license_payments', 'operation_logs',
    'custom_reports', 'label_templates',
}

# 业务表按「子表 → 父表」顺序清空，避免外键约束；执行时仍临时关闭外键检查。
CLEAR_ORDER = [
    'work_order_steps', 'work_orders', 'process_route_items', 'process_routes',
    'bom_items', 'products', 'customers', 'suppliers', 'materials', 'processes',
    'stock_documents', 'stock_ledgers', 'stock_transfers',
    'stocktaking_items', 'stocktakings', 'stock_warning_states',
    'inventories', 'unit_conversions',
    'delivery_note_items', 'delivery_notes',
    'purchase_receipt_items', 'purchase_receipts',
    'purchase_order_items', 'purchase_orders',
    'sales_order_items', 'sales_orders',
    'cost_records', 'salary_records', 'salary_profiles',
    'inspection_items', 'inspection_orders',
    'attendance_records', 'leave_requests', 'overtime_requests',
    'file_department_visibility', 'file_role_visibility', 'factory_files',
    'conversation_reads', 'chat_messages', 'chat_conversations', 'notifications',
]


def counts():
    out = {}
    for table in sorted(db.metadata.tables):
        out[table] = db.session.execute(text('SELECT COUNT(*) FROM %s' % table)).scalar()
    return out


def backup(app):
    """备份当前库；返回备份文件路径。"""
    backups = ROOT / 'backups'
    backups.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    engine = db.engine.dialect.name
    if engine == 'mysql':
        exe = Path(r'C:\Program Files (x86)\MySQL\MySQL Server 5.5\bin\mysqldump.exe')
        if not exe.exists():
            exe = Path('mysqldump')
        target = backups / ('before_business_reset_%s.sql' % stamp)
        from sqlalchemy.engine.url import make_url
        url = make_url(str(app.config['SQLALCHEMY_DATABASE_URI']))
        cmd = [str(exe), '-h', str(url.host or '127.0.0.1'),
               '-P', str(url.port or 3306), '-u', str(url.username or 'root'),
               '--default-character-set=utf8mb4', '--single-transaction',
               '--routines', '--events', str(url.database)]
        env = dict(os.environ)
        if url.password:
            env['MYSQL_PWD'] = str(url.password)
        result = subprocess.run(cmd, stdout=open(target, 'wb'), stderr=subprocess.PIPE, env=env)
        if result.returncode != 0:
            target.unlink(missing_ok=True)
            raise RuntimeError('mysqldump 失败：%s' % result.stderr.decode('utf-8', 'ignore'))
    else:
        source = ROOT / 'factory_mgmt.db'
        target = backups / ('before_business_reset_%s.db' % stamp)
        shutil.copy2(source, target)
    return target


def clear_business(app):
    bind = db.engine
    if bind.dialect.name == 'mysql':
        db.session.execute(text('SET FOREIGN_KEY_CHECKS=0'))
    else:
        db.session.execute(text('PRAGMA foreign_keys=OFF'))
    removed = {}
    for table in CLEAR_ORDER:
        if table not in db.metadata.tables:
            continue
        removed[table] = db.session.execute(text('DELETE FROM %s' % table)).rowcount
    db.session.commit()
    if bind.dialect.name == 'mysql':
        db.session.execute(text('SET FOREIGN_KEY_CHECKS=1'))
    else:
        db.session.execute(text('PRAGMA foreign_keys=ON'))
    db.session.commit()
    return removed


def main():
    parser = argparse.ArgumentParser(description='清空业务数据并保留系统管理数据')
    parser.add_argument('--dry-run', action='store_true', help='只打印将清空的记录数')
    parser.add_argument('--yes', action='store_true', help='确认执行（会先备份数据库）')
    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        before = counts()
        target = [t for t in CLEAR_ORDER if t in db.metadata.tables]
        print('将清空的业务表：%d 张，现有记录：%d 行'
              % (len(target), sum(before[t] for t in target)))
        print('保留的系统管理表：%d 张，现有记录：%d 行'
              % (len(KEEP_TABLES), sum(before[t] for t in KEEP_TABLES if t in before)))
        if args.dry_run:
            for table in target:
                if before[table]:
                    print('  %-30s %s' % (table, before[table]))
            return
        if not args.yes:
            raise SystemExit('请显式传入 --yes 确认执行；建议先 --dry-run 查看。')
        path = backup(app)
        print('已备份：%s' % path)
        removed = clear_business(app)
        after = counts()
        changed = {t: c for t, c in after.items()
                   if t in KEEP_TABLES and before[t] != c}
        print('已清空业务表：%d 张 / %d 行' % (len(removed), sum(removed.values())))
        print('保留表中发生变化的表：%s' % (changed or '无'))
        leftovers = {t: after[t] for t in target if after[t]}
        if leftovers:
            raise SystemExit('业务表未清空：%r' % leftovers)


if __name__ == '__main__':
    main()
