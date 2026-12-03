# -*- coding: utf-8 -*-
"""批量删除：统一入口、部分成功汇总、单条与批量共用 handler、全页面接入。"""
from conftest import get_csrf, login

from app import db
from app.models.chat import ChatMessage, ConversationRead
from app.models.payroll import SalaryProfile
from app.models.user import User
from app.services.bulk_delete_service import registered_types
from app.services.soft_delete_service import mark_deleted

BULK_PAGES = [
    '/hr/employees', '/hr/departments', '/attendance/records', '/attendance/leave/list',
    '/attendance/overtime/list',
    '/rbac/roles', '/payroll/profiles', '/payroll/records',
    '/production/processes', '/production/products', '/production/customers',
    '/production/process-routes', '/production/defect-reasons', '/production/orders',
    '/sales/orders', '/sales/deliveries', '/purchase/orders', '/purchase/receipts',
    '/stockops/takings', '/stockops/transfers',
    '/warehouse/suppliers', '/warehouse/units', '/warehouse/warehouses', '/warehouse/docs',
    '/material/categories', '/material/list', '/quality/inspections',
    '/files/', '/chat/', '/system/recycle',
]


def _bulk(client, target_type, ids, return_to='/', token=None):
    if token is None:
        token = get_csrf(client, return_to)
    return client.post('/system/bulk-delete', data={
        'csrf_token': token,
        'target_type': target_type,
        'return_to': return_to,
        'ids': [str(i) for i in ids],
    }, follow_redirects=True)


def test_all_delete_handlers_registered(app):
    """所有删除对象都注册了批量 handler（app  fixture 触发蓝图导入）。"""
    expected = {
        'employee', 'department', 'attendance_record', 'leave_request', 'overtime_request', 'role',
        'salary_profile', 'salary_record', 'process', 'product', 'customer',
        'process_route', 'defect_reason', 'order', 'step', 'sales_order', 'delivery_note',
        'purchase_order', 'purchase_receipt', 'taking', 'transfer', 'supplier', 'unit',
        'unit_conversion', 'warehouse', 'stock_document', 'material_category', 'material',
        'inspection', 'file', 'file_category', 'chat_conversation', 'chat_message', 'recycle',
    }
    assert expected.issubset(set(registered_types()))


def test_every_delete_page_has_bulk_controls(client):
    """每个有删除入口的页面都渲染了勾选框、全选与批量按钮。"""
    login(client, 'admin', 'admin123')
    for url in BULK_PAGES:
        html = client.get(url).get_data(as_text=True)
        assert 'data-bulk-form' in html, '%s 缺少批量删除表单' % url
        assert 'data-bulk-select-all' in html, '%s 缺少全选框' % url
        assert 'data-bulk-checkbox' in html, '%s 缺少行勾选框' % url
        assert 'data-bulk-submit' in html, '%s 缺少批量删除按钮' % url


def test_every_delete_page_has_visible_select_all_and_unified_label(client):
    """表头全选文字可见，且不再重复渲染独立的全选本页按钮；删除按钮统一文案。"""
    login(client, 'admin', 'admin123')
    for url in BULK_PAGES:
        html = client.get(url).get_data(as_text=True)
        assert '<span>全选</span>' in html, '%s 表头全选框缺少可见文字' % url
        assert 'data-bulk-select-all-button' not in html, '%s 仍存在冗余的全选本页按钮' % url
        assert '全选本页' not in html, '%s 仍存在全选本页文案' % url
        assert '批量删除销售订单' not in html and '批量删除分类' not in html, '%s 批量按钮文案未统一' % url


def test_bulk_soft_delete_all_success(client):
    """批量软删薪资档案：全部成功并汇总。"""
    login(client, 'admin', 'admin123')
    users = [User.query.filter_by(username=u).first() for u in ('leader1', 'keeper1')]
    profiles = [SalaryProfile(user_id=u.id, monthly_base=8000, hourly_rate=50) for u in users]
    db.session.add_all(profiles)
    db.session.commit()
    ids = [p.id for p in profiles]

    resp = _bulk(client, 'salary_profile', ids, '/payroll/profiles')
    assert '批量删除完成：成功 2 条，失败 0 条'.encode() in resp.data
    rows = (SalaryProfile.query.execution_options(include_deleted=True)
            .filter(SalaryProfile.id.in_(ids)).all())
    assert len(rows) == 2 and all(r.is_deleted for r in rows)


def test_bulk_delete_partial_success_reports_reason(client):
    """部分成功：当前登录账号不可删，另一员工成功软删并汇总原因。"""
    login(client, 'admin', 'admin123')
    admin = User.query.filter_by(username='admin').first()
    target = User(username='bulkdel1', employee_no='BULK001', name='批量删除测试')
    target.set_password('123456')
    db.session.add(target)
    db.session.commit()

    resp = _bulk(client, 'employee', [target.id, admin.id], '/hr/employees')
    html = resp.get_data(as_text=True)
    assert '批量删除完成：成功 1 条，失败 1 条' in html
    assert '不能删除当前登录账号' in html
    deleted = (User.query.execution_options(include_deleted=True)
               .filter_by(username='bulkdel1').first())
    assert deleted is not None and deleted.is_deleted


def test_bulk_delete_requires_permission(client):
    """无管理权限的用户不能走批量入口。"""
    login(client, 'staff1', '123456')
    token = get_csrf(client, '/chat/')
    resp = client.post('/system/bulk-delete', data={
        'csrf_token': token, 'target_type': 'salary_profile',
        'ids': ['1'], 'return_to': '/'})
    assert resp.status_code == 403


def test_bulk_delete_rejects_unknown_target(client):
    """未注册的 target_type 返回 400。"""
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/hr/employees')
    resp = client.post('/system/bulk-delete', data={
        'csrf_token': token, 'target_type': 'not_registered',
        'ids': ['1'], 'return_to': '/'})
    assert resp.status_code == 400


def test_bulk_hide_conversations(client):
    """聊天会话批量移除：只隐藏本端入口，消息保留。"""
    login(client, 'admin', 'admin123')
    admin = User.query.filter_by(username='admin').first()
    peers = [User.query.filter_by(username=u).first() for u in ('leader1', 'keeper1')]
    for peer in peers:
        db.session.add(ChatMessage(sender_id=peer.id, receiver_id=admin.id, content='批量会话'))
    db.session.commit()

    resp = _bulk(client, 'chat_conversation', [p.id for p in peers], '/chat/')
    assert '批量删除完成：成功 2 条，失败 0 条'.encode() in resp.data
    for peer in peers:
        row = ConversationRead.query.filter_by(user_id=admin.id, peer_id=peer.id).first()
        assert row is not None and row.is_hidden
    assert ChatMessage.query.count() == 2


def test_bulk_retract_messages_only_own(client):
    """批量撤回消息：自己的成功，对方消息给出失败原因。"""
    login(client, 'admin', 'admin123')
    admin = User.query.filter_by(username='admin').first()
    leader = User.query.filter_by(username='leader1').first()
    mine = ChatMessage(sender_id=admin.id, receiver_id=leader.id, content='我的消息')
    other = ChatMessage(sender_id=leader.id, receiver_id=admin.id, content='对方消息')
    db.session.add_all([mine, other])
    db.session.commit()

    resp = _bulk(client, 'chat_message', [mine.id, other.id], '/chat/')
    html = resp.get_data(as_text=True)
    assert '批量删除完成：成功 1 条，失败 1 条' in html
    assert '只有发送人本人可以撤回该消息' in html
    db.session.expire_all()
    assert db.session.get(ChatMessage, mine.id).is_deleted
    assert not db.session.get(ChatMessage, other.id).is_deleted


def test_bulk_purge_recycle_uses_composite_ids(client):
    """回收站批量彻底删除：复合 type_key:id 生效，物理记录消失。"""
    login(client, 'admin', 'admin123')
    users = [User.query.filter_by(username=u).first() for u in ('leader1', 'keeper1')]
    profiles = [SalaryProfile(user_id=u.id, monthly_base=7000, hourly_rate=40) for u in users]
    db.session.add_all(profiles)
    db.session.commit()
    for profile in profiles:
        mark_deleted(profile, module='payroll', target_type='salary_profile',
                     summary='批量回收站测试')
    ids = [p.id for p in profiles]

    resp = _bulk(client, 'recycle', ['salary_profile:%d' % i for i in ids], '/system/recycle')
    assert '批量删除完成：成功 2 条，失败 0 条'.encode() in resp.data
    remained = (SalaryProfile.query.execution_options(include_deleted=True)
                .filter(SalaryProfile.id.in_(ids)).count())
    assert remained == 0
