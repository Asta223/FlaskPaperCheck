# -*- coding: utf-8 -*-
"""所有计量单位录入点都必须取自单位档案，不再有自由文本单位。"""
import re

from conftest import get_csrf, login

from app import db
from app.models.material import Material
from app.models.partner import Supplier
from app.models.production import Product
from app.models.purchase import PurchaseOrder, PurchaseOrderItem
from app.models.sales import SalesOrder, SalesOrderItem


UNIT_NAMES = ('个', '盒', '箱', '千克', '米')


def test_purchase_order_unit_is_archive_dropdown(client):
    """采购订单明细的单位列改为下拉，选项来自单位档案。"""
    login(client, 'admin', 'admin123')
    html = client.get('/purchase/orders/new').get_data(as_text=True)
    assert 'var unitChoices = [' in html
    assert 'name="unit_name_\' + i + \'"' in html, '新增行应生成按行索引命名的单位下拉'
    choices_js = html.split('var unitChoices = [', 1)[1].split('];', 1)[0]
    assert choices_js.count('value:') >= len(UNIT_NAMES), '单位选项应来自单位档案'
    assert '\\u4e2a' in choices_js, '应包含单位档案里的「个」'
    assert '取自单位档案' in html


def test_purchase_order_rejects_unit_outside_archive(app_ctx, client):
    """绕过页面提交档案外的单位时整单拒绝，明细不落库。"""
    with app_ctx.app_context():
        s = Supplier(code='SUPBADU', name='非法单位供应商')
        m = Material(code='MATBADU', name='非法单位物料', unit='个', is_active=True)
        db.session.add_all([s, m]); db.session.flush()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/purchase/orders/new')
        resp = client.post('/purchase/orders/new', data={
            'csrf_token': token, 'supplier_id': str(s.id), 'supplier_name': '',
            'order_date': '2026-11-25', 'delivery_date': '2026-11-30',
            'material_ids': str(m.id), 'qty_%d' % m.id: '2',
            'unit_name_%d' % m.id: '自造单位', 'price_%d' % m.id: '1', 'remark': '',
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert '单位必须取自单位档案' in resp.get_data(as_text=True)
        assert PurchaseOrderItem.query.filter_by(material_id=m.id).count() == 0


def test_purchase_order_keeps_legacy_unit_option(app_ctx, client):
    """历史明细单位不在档案时保留兼容选项，不强制改成档案单位。"""
    with app_ctx.app_context():
        m = Material(code='MATLEGACYU', name='历史单位物料', unit='盒', is_active=True)
        order = PurchaseOrder(order_no='PO-LEGACY-U', supplier_name='历史单位供应商',
                              status='pending', total_amount=1, created_by=1)
        db.session.add_all([m, order]); db.session.flush()
        db.session.add(PurchaseOrderItem(
            order=order, material_id=m.id, material_name=m.name,
            unit_name='卷', quantity=1, unit_price=1, amount=1, received_qty=0))
        db.session.commit()
        login(client, 'admin', 'admin123')
        html = client.get('/purchase/orders/%d/edit' % order.id).get_data(as_text=True)
        assert re.search(r'<option value="卷"[^>]*selected[^>]*>卷（历史单位）</option>', html)


def test_sales_order_unit_is_archive_dropdown(client):
    """销售订单明细的单位列改为下拉，选项来自单位档案。"""
    login(client, 'admin', 'admin123')
    html = client.get('/sales/orders/new').get_data(as_text=True)
    assert 'var unitChoices = [' in html
    assert 'name="unit_name_\' + i + \'"' in html, '新增行应生成按行索引命名的单位下拉'
    choices_js = html.split('var unitChoices = [', 1)[1].split('];', 1)[0]
    assert choices_js.count('value:') >= len(UNIT_NAMES), '单位选项应来自单位档案'
    assert '\\u4e2a' in choices_js, '应包含单位档案里的「个」'
    assert '取自单位档案' in html


def test_sales_order_rejects_unit_outside_archive(app_ctx, client):
    """销售订单同样拒绝档案外单位。"""
    with app_ctx.app_context():
        p = Product(code='PRDBADU', name='非法单位产品', unit='个')
        db.session.add(p); db.session.flush()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/orders/new')
        resp = client.post('/sales/orders/new', data={
            'csrf_token': token, 'customer_id': '0', 'customer_name': '非法单位客户',
            'order_date': '2026-11-25', 'delivery_date': '2026-12-01',
            'product_ids': str(p.id), 'qty_%d' % p.id: '2',
            'unit_name_%d' % p.id: '自造单位', 'price_%d' % p.id: '1', 'remark': '',
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert '单位必须取自单位档案' in resp.get_data(as_text=True)
        assert SalesOrderItem.query.filter_by(product_id=p.id).count() == 0


def test_sales_order_keeps_legacy_unit_option(app_ctx, client):
    """销售订单历史单位保留兼容选项。"""
    with app_ctx.app_context():
        p = Product(code='PRDLEGACYU', name='历史单位产品', unit='盒')
        order = SalesOrder(order_no='SO-LEGACY-U', customer_name='历史单位客户',
                           status='pending', total_amount=1, created_by=1)
        db.session.add_all([p, order]); db.session.flush()
        db.session.add(SalesOrderItem(
            order=order, product_id=p.id, product_name=p.name,
            unit_name='卷', quantity=1, unit_price=1, amount=1, shipped_qty=0))
        db.session.commit()
        login(client, 'admin', 'admin123')
        html = client.get('/sales/orders/%d/edit' % order.id).get_data(as_text=True)
        assert re.search(r'<option value="卷"[^>]*selected[^>]*>卷（历史单位）</option>', html)


def test_workorder_unit_is_archive_dropdown(client):
    """生产工单数量旁的单位改为只读下拉，选项来自单位档案。"""
    login(client, 'admin', 'admin123')
    html = client.get('/production/orders/new').get_data(as_text=True)
    assert re.search(r'<select[^>]*id="orderUnit"[^>]*disabled', html)
    for name in UNIT_NAMES:
        assert re.search(r'<option value="%s"' % name, html), name
    assert '取自单位档案' in html
