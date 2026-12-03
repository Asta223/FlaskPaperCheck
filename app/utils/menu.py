"""左侧导航菜单注册表 + 按权限过滤。

约定：新增菜单项只改 MENU_REGISTRY，不改 base.html。
"""
from flask import current_app

from app.utils.permissions import has_permission


def _endpoint_available(endpoint: str) -> bool:
    """endpoint 是否已注册（防止分阶段上线/蓝图缺失导致 url_for 断链）。"""
    return bool(endpoint) and endpoint in current_app.view_functions

# 菜单结构：{'name','icon','endpoint','permission'} 或 {'name','icon','children':[...]}
# 排序口径（业务流转顺序）：
#   工作台 → 销售（接单/发货）→ 采购（订货/收货）→ 物料仓库（基础档案/出入库/库存/盘点调拨）
#   → 生产资料（产品/客户/工序/工艺路线/不良原因）→ 生产管理（工单/产能排程/进度看板）
#   → 质量（IQC/IPQC/OQC）→ 成本（参数/重算/记录）
#   → 组织人事 → 考勤 → 薪资 → 文件资料 → 系统管理 → 帮助中心（咨询问答/FAQ维护）。
# 站内聊天不占菜单位：顶部铃铛图标已直达（带未读角标），避免侧栏冗余。
# 帮助中心为全员可用的工具入口，固定置于最底部。
# 每组内部同样按「基础档案 → 业务单据 → 查询统计」排列，新增菜单请按此口径插入。
MENU_REGISTRY = [
    {
        'name': '工作台',
        'icon': 'bi-speedometer2',
        'endpoint': 'main.index',
        'permission': None,
    },
    {
        'name': '销售管理',
        'icon': 'bi-cart',
        'children': [
            {'name': '销售订单', 'endpoint': 'sales.order_list', 'permission': 'sales.view'},
            {'name': '发货单', 'endpoint': 'sales.delivery_list', 'permission': 'sales.view'},
        ],
    },
    {
        'name': '采购管理',
        'icon': 'bi-truck',
        'children': [
            {'name': '采购订单', 'endpoint': 'purchase.order_list', 'permission': 'purchase.view'},
            {'name': '收货单', 'endpoint': 'purchase.receipt_list', 'permission': 'purchase.view'},
        ],
    },
    {
        'name': '物料仓库',
        'icon': 'bi-box-seam',
        'children': [
            {'name': '物料分类', 'endpoint': 'material.category_list', 'permission': 'material.manage'},
            {'name': '物料档案', 'endpoint': 'material.material_list', 'permission': 'material.manage'},
            {'name': '单位档案', 'endpoint': 'warehouse.unit_list', 'permission': 'material.unit.manage'},
            {'name': '仓库档案', 'endpoint': 'warehouse.warehouse_list', 'permission': 'warehouse.manage'},
            {'name': '供应商档案', 'endpoint': 'warehouse.supplier_list', 'permission': 'warehouse.view'},
            {'name': '出入库单据', 'endpoint': 'warehouse.doc_list', 'permission': 'warehouse.manage'},
            {'name': '库存查询', 'endpoint': 'warehouse.inventory', 'permission': 'warehouse.view'},
            {'name': '库存流水', 'endpoint': 'warehouse.ledger', 'permission': 'warehouse.ledger.view'},
            {'name': '盘点单', 'endpoint': 'stockops.taking_list', 'permission': 'warehouse.view'},
            {'name': '调拨单', 'endpoint': 'stockops.transfer_list', 'permission': 'warehouse.view'},
        ],
    },
    {
        'name': '生产资料',
        'icon': 'bi-collection',
        'children': [
            {'name': '产品档案', 'endpoint': 'production.product_list', 'permission': 'production.view'},
            {'name': '客户档案', 'endpoint': 'production.customer_list', 'permission': 'production.view'},
            {'name': '工序档案', 'endpoint': 'production.process_list', 'permission': 'production.view'},
            {'name': '工艺路线', 'endpoint': 'production.process_route_list', 'permission': 'production.view'},
            {'name': '不良原因', 'endpoint': 'production.defect_reason_list', 'permission': 'production.view'},
        ],
    },
    {
        'name': '生产管理',
        'icon': 'bi-diagram-3',
        'children': [
            {'name': '生产工单', 'endpoint': 'production.order_list', 'permission': 'production.view'},
            {'name': '产能排程', 'endpoint': 'production.schedule', 'permission': 'production.schedule'},
            {'name': '进度看板', 'endpoint': 'production.board', 'permission': 'production.view'},
        ],
    },
    {
        'name': '质量管理',
        'icon': 'bi-shield-check',
        'children': [
            {'name': '质检单', 'endpoint': 'quality.inspection_list', 'permission': 'quality.view'},
        ],
    },
    {
        'name': '成本核算',
        'icon': 'bi-calculator',
        'children': [
            {'name': '成本参数', 'endpoint': 'cost.config', 'permission': 'cost.manage'},
            {'name': '成本重算', 'endpoint': 'cost.calculate', 'permission': 'cost.manage'},
            {'name': '成本记录', 'endpoint': 'cost.record_list', 'permission': 'cost.view'},
        ],
    },
    {
        'name': '组织人事',
        'icon': 'bi-people',
        'children': [
            {'name': '部门管理', 'endpoint': 'hr.departments', 'permission': 'dept.manage'},
            {'name': '人员管理', 'endpoint': 'hr.employee_list', 'permission': 'hr.view'},
        ],
    },
    {
        'name': '考勤管理',
        'icon': 'bi-clock-history',
        'children': [
            {'name': '考勤打卡', 'endpoint': 'attendance.clock', 'permission': 'attendance.clock'},
            {'name': '打卡记录', 'endpoint': 'attendance.records', 'permission': 'attendance.view'},
            {'name': '月度统计', 'endpoint': 'attendance.monthly', 'permission': 'attendance.view'},
            {'name': '请假申请', 'endpoint': 'attendance.leave_new', 'permission': 'attendance.leave.apply'},
            {'name': '我的单据', 'endpoint': 'attendance.leave_list', 'permission': 'attendance.leave.apply'},
            {'name': '加班申请单', 'endpoint': 'attendance.overtime_list', 'permission': 'attendance.overtime.apply'},
            {'name': '待我审批', 'endpoint': 'attendance.leave_approvals', 'permission': 'attendance.leave.approve'},
        ],
    },
    {
        'name': '薪资管理',
        'icon': 'bi-cash-coin',
        'children': [
            {'name': '薪资档案', 'endpoint': 'payroll.profile_list', 'permission': 'payroll.view'},
            {'name': '月度薪资', 'endpoint': 'payroll.record_list', 'permission': 'payroll.view'},
        ],
    },
    {
        'name': '文件管理',
        'icon': 'bi-folder2',
        'children': [
            {'name': '文件资料', 'endpoint': 'files.index', 'permission': 'files.view'},
        ],
    },
    {
        'name': '标签打印',
        'icon': 'bi-upc-scan',
        'children': [
            {'name': '打印标签', 'endpoint': 'label.print_labels', 'permission': 'label.view'},
            {'name': '标签模板', 'endpoint': 'label.template_list', 'permission': 'label.view'},
        ],
    },
    {
        'name': '自定义报表',
        'icon': 'bi-table',
        'children': [
            {'name': '报表管理', 'endpoint': 'report.report_list', 'permission': 'report.view'},
        ],
    },
    {
        'name': '系统管理',
        'icon': 'bi-gear',
        'children': [
            {'name': '角色权限', 'endpoint': 'rbac.role_list', 'permission': 'rbac.manage'},
            {'name': '权限点总览', 'endpoint': 'rbac.permission_list', 'permission': 'rbac.manage'},
            {'name': '操作日志', 'endpoint': 'system.operation_logs', 'permission': 'system.log.view'},
            {'name': '字典翻译', 'endpoint': 'i18n.admin_list', 'permission': 'system.i18n.manage'},
            {'name': '班次设置', 'endpoint': 'system.shift_list',
             'permission': 'system.attendance.manage'},
            {'name': '回收站', 'endpoint': 'system.recycle', 'permission': 'system.recycle'},
            {'name': '授权管理', 'endpoint': 'license.status', 'permission': 'system.license.view'},
            {'name': '数据归档', 'endpoint': 'system.archive_index',
             'permission': 'system.archive.manage'},
        ],
    },
    {
        'name': '帮助中心',
        'icon': 'bi-question-circle',
        'children': [
            {'name': '咨询问答', 'endpoint': 'help.index', 'permission': 'help.faq.view'},
            {'name': 'FAQ维护', 'endpoint': 'help.admin_list', 'permission': 'help.faq.manage'},
        ],
    },
]


def get_current_menu(user) -> list:
    """按用户权限过滤 MENU_REGISTRY，剔除可见子项为空的分组。"""
    result = []
    for item in MENU_REGISTRY:
        children = item.get('children')
        if children is not None:
            visible = [
                dict(sub) for sub in children
                if _endpoint_available(sub.get('endpoint'))
                and (not sub.get('permission') or has_permission(user, sub['permission']))
            ]
            if visible:
                entry = {k: v for k, v in item.items() if k != 'children'}
                entry['children'] = visible
                result.append(entry)
        else:
            perm = item.get('permission')
            if _endpoint_available(item.get('endpoint')) and (
                    not perm or has_permission(user, perm)):
                result.append(dict(item))
    return result
