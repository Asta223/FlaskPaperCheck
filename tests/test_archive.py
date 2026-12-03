# -*- coding: utf-8 -*-
"""数据归档专项测试：默认排除、归档条件、恢复与后台权限。"""
from datetime import datetime, timedelta

from app import db
from app.models.production import WorkOrder
from app.services import archive_service
from conftest import get_csrf, login


def _old_order(app_ctx, status='accepted'):
    with app_ctx.app_context():
        order = WorkOrder.query.first()
        order.status = status
        order.created_at = datetime.now() - timedelta(days=400)
        db.session.commit()
        return order.id


def _two_old_orders(app_ctx):
    """准备两条已验收的旧工单，返回其编号。"""
    with app_ctx.app_context():
        orders = WorkOrder.query.limit(1).all()
        if not orders:
            orders = []
        first = orders[0] if orders else WorkOrder(
            order_no='WO-BATCH-1', product_name='测试产品', created_by=1)
        if first not in orders:
            db.session.add(first)
        second = WorkOrder(order_no='WO-BATCH-2', product_name='测试产品', created_by=1)
        db.session.add(second)
        old = datetime.now() - timedelta(days=400)
        for order in (first, second):
            order.status = 'accepted'
            order.created_at = old
        db.session.commit()
        return [first.id, second.id]


def test_default_query_excludes_archived(app_ctx):
    order_id = _old_order(app_ctx)
    with app_ctx.app_context():
        order = db.session.get(WorkOrder, order_id)
        order.archive()
        db.session.commit()
        assert WorkOrder.query.filter_by(id=order_id).first() is None
        found = (WorkOrder.query.execution_options(include_archived=True)
                 .filter_by(id=order_id).first())
        assert found is not None and found.archived_at is not None


def test_only_terminal_and_old_records_archived(app_ctx):
    old_id = _old_order(app_ctx, 'accepted')
    with app_ctx.app_context():
        active = WorkOrder.query.filter(WorkOrder.id != old_id).first()
        if active:
            active.status = 'in_progress'
            active.created_at = datetime.now() - timedelta(days=400)
            db.session.commit()
            active_id = active.id
        else:
            active_id = None
        rows = archive_service.overview(180)
        work = next(row for row in rows if row['key'] == 'work_order')
        assert work['candidates'] >= 1
        assert work['archived'] == 0
        count = archive_service.apply_archive('work_order', days=180, operator_id=1)
        assert count >= 1
        with_archived = WorkOrder.query.execution_options(include_archived=True)
        assert with_archived.filter_by(id=old_id).first().archived_at is not None
        if active_id:
            assert with_archived.filter_by(id=active_id).first().archived_at is None


def test_restore_from_archive(app_ctx):
    order_id = _old_order(app_ctx)
    with app_ctx.app_context():
        archive_service.apply_archive('work_order', days=180, operator_id=1)
        assert WorkOrder.query.filter_by(id=order_id).first() is None
        assert archive_service.restore('work_order', order_id, operator_id=1) is True
        assert WorkOrder.query.filter_by(id=order_id).first() is not None
        assert archive_service.restore('work_order', order_id, operator_id=1) is False


def test_restore_many_from_archive(app_ctx):
    ids = _two_old_orders(app_ctx)
    with app_ctx.app_context():
        assert archive_service.apply_archive('work_order', ids=ids,
                                             days=180, operator_id=1) == 2
        restored, failed = archive_service.restore_many(
            'work_order', ids + [999999, 'bad'], operator_id=1)
        assert (restored, failed) == (2, 2)
        assert WorkOrder.query.filter(WorkOrder.id.in_(ids)).count() == 2


def test_batch_restore_page_and_permission(app_ctx, client):
    ids = _two_old_orders(app_ctx)
    with app_ctx.app_context():
        archive_service.apply_archive('work_order', ids=ids, days=180, operator_id=1)

    login(client, 'staff1', '123456')
    token = get_csrf(client, '/auth/profile')
    denied = client.post('/system/archive/restore-batch', data={
        'csrf_token': token, 'key': 'work_order', 'days': '180',
        'ids': [str(value) for value in ids],
    }, follow_redirects=True)
    assert denied.status_code == 403

    login(client, 'admin', 'admin123')
    html = client.get('/system/archive?key=work_order').get_data(as_text=True)
    assert '批量恢复' in html
    assert 'name="ids"' in html
    token = get_csrf(client, '/system/archive?key=work_order')
    resp = client.post('/system/archive/restore-batch', data={
        'csrf_token': token, 'key': 'work_order', 'days': '180',
        'ids': [str(value) for value in ids],
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert '已批量恢复 2 条归档记录' in resp.get_data(as_text=True)
    with app_ctx.app_context():
        assert WorkOrder.query.filter(WorkOrder.id.in_(ids)).count() == 2


def test_archive_pages_and_permission(app_ctx, client):
    _old_order(app_ctx)
    login(client, 'staff1', '123456')
    assert client.get('/system/archive').status_code == 403
    login(client, 'admin', 'admin123')
    html = client.get('/system/archive').get_data(as_text=True)
    assert '数据归档' in html
    assert '生产工单' in html
    token = get_csrf(client, '/system/archive')
    resp = client.post('/system/archive/apply', data={
        'csrf_token': token, 'key': 'work_order', 'days': '180',
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert '已归档' in resp.get_data(as_text=True)
