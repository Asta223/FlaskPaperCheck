# -*- coding: utf-8 -*-
"""发布包专用：只播种「系统管理」初始化数据，不写入任何业务数据。

与 ``scripts/seed.py`` 的区别：
- seed.py 面向开发演示，除权限/角色/超管外还会建示例部门、员工、物料、仓库、
  工单、考勤等业务数据；
- seed_system.py 面向新客户首次部署，只建立系统运行所必需的管理数据。

初始化范围（全部幂等，可重复执行）：
1. 权限点（来自 PERMISSION_REGISTRY，当前 55 项）
2. 内置角色与角色—权限矩阵（10 个角色）
3. 超管账号 admin / admin123（首次登录后必须改密）
4. 班次档案（白班 / 夜班）
5. 考勤规则单例配置（按 config.py 默认值建行）
6. 国际化字典（内置词条 + 页面采集词条）
7. 帮助中心操作手册 FAQ（按问题幂等，不覆盖管理员编辑）

不包含：部门、员工（admin 除外）、产品/物料/客户/供应商、仓库/库存、工单、
考勤记录、请假/加班申请、销售/采购/成本/薪资/质检单据、文件与聊天消息。

用法：
    python scripts/seed_system.py
    python scripts/seed_system.py --verify   # 同时断言库中无业务数据
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db  # noqa: E402
from app.services.attendance_config_service import get_config  # noqa: E402
from scripts.seed import seed_admin, seed_permissions, seed_roles, seed_shifts  # noqa: E402
from scripts.seed_faq import seed_faq_items  # noqa: E402
from scripts.seed_i18n import seed_i18n_items  # noqa: E402

# 业务数据表：发布包初始化后这些表必须为空。
# 系统管理/基础配置（账号、RBAC、部门/班次、单位/分类/仓库/不良原因、字典/FAQ、
# 授权、审计、报表与标签模板）不属于业务数据，由 seed_system_data() 初始化并保留。
BUSINESS_TABLES = (
    'attendance_records', 'bom_items', 'chat_messages', 'conversation_reads',
    'cost_records', 'customers', 'delivery_note_items', 'delivery_notes',
    'factory_files', 'file_department_visibility', 'file_role_visibility',
    'inspection_items', 'inspection_orders', 'inventories', 'leave_requests',
    'materials', 'notifications', 'overtime_requests', 'process_route_items',
    'process_routes', 'processes', 'products', 'purchase_order_items',
    'purchase_orders', 'purchase_receipt_items', 'purchase_receipts',
    'salary_profiles', 'salary_records', 'sales_order_items', 'sales_orders',
    'stock_documents', 'stock_ledgers', 'stock_transfers', 'stock_warning_states',
    'stocktaking_items', 'stocktakings', 'suppliers', 'unit_conversions',
    'work_order_steps', 'work_orders',
)


def seed_system_data() -> dict:
    """执行全部系统管理种子步骤，返回各步骤新增数量（幂等）。"""
    result = {}
    result['permissions'] = seed_permissions()
    db.session.commit()
    result['roles'] = seed_roles()
    db.session.commit()
    result['shifts'] = seed_shifts()
    db.session.commit()
    had_config = get_config() is not None
    get_config(create=True)
    result['attendance_config'] = int(not had_config)
    result['admin'] = int(seed_admin())
    db.session.commit()
    result['i18n'], result['i18n_total'] = seed_i18n_items()
    created, skipped = seed_faq_items()
    result['faq'], result['faq_skipped'] = created, skipped
    return result


def business_row_counts() -> dict:
    """返回业务数据表的非空行数（用于发布包自检）。"""
    from sqlalchemy import text
    counts = {}
    for table in BUSINESS_TABLES:
        if table in db.metadata.tables:
            counts[table] = db.session.execute(
                text('SELECT COUNT(*) FROM %s' % table)).scalar()
    return {name: count for name, count in counts.items() if count}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description='初始化系统管理数据（不含业务数据）')
    parser.add_argument('--verify', action='store_true', help='初始化后校验业务表为空')
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        result = seed_system_data()
        print('系统管理数据初始化完成：')
        for key, value in result.items():
            print('  %-18s %s' % (key, value))
        if args.verify:
            leftovers = business_row_counts()
            if leftovers:
                raise SystemExit('发布包自检失败，发现业务数据：%r' % leftovers)
            print('发布包自检通过：全部业务数据表为空')


if __name__ == '__main__':
    main()
