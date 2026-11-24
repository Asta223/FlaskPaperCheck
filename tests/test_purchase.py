# -*- coding: utf-8 -*-
"""采购订单与收货单：金额计算 / 入库增加 / 冲销 / 权限。"""
from conftest import get_csrf, login

from app import db
from app.models.material import Material
from app.models.partner import Supplier
from app.models.purchase import PurchaseOrder, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem
from app.models.warehouse import Inventory, Warehouse


def test_purchase_list_and_menu(client):
    login(client, 'admin', 'admin123')
    assert client.get('/purchase/orders').status_code == 200
    assert client.get('/purchase/receipts').status_code == 200


def test_order_create_amount(app_ctx, client):
    with app_ctx.app_context():
        s = Supplier(code='PSUP01', name='采购供应商')
        m = Material(code='PM001', name='采购物料', unit='个', is_active=True)
        db.session.add_all([s, m]); db.session.flush()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/purchase/orders/new')
        resp = client.post('/purchase/orders/new', data={
            'csrf_token': token, 'supplier_id': str(s.id), 'supplier_name': '',
            'order_date': '2026-11-23', 'delivery_date': '2026-11-30',
            'material_ids': str(m.id), 'qty_%d' % m.id: '5', 'unit_name_%d' % m.id: '个',
            'price_%d' % m.id: '3.20',
            'remark': '',
        }, follow_redirects=True)
        assert resp.status_code == 200
        order = PurchaseOrder.query.order_by(PurchaseOrder.id.desc()).first()
        assert order.supplier_name == '采购供应商'
        assert abs(float(order.total_amount) - 16.00) < 0.01
        assert order.items[0].material_name == '采购物料'
        assert order.items[0].unit_name == '个'


def test_order_form_shows_unit_and_keeps_snapshot(app_ctx, client):
    """采购订单编辑页显示单位列，并保留历史单位快照而非被物料当前单位覆盖。"""
    with app_ctx.app_context():
        m = Material(code='PMUNIT01', name='单位快照物料', unit='盒', is_active=True)
        order = PurchaseOrder(order_no='PO-UNIT-001', supplier_name='单位供应商',
                              status='pending', total_amount=12, created_by=1)
        db.session.add_all([m, order]); db.session.flush()
        item = PurchaseOrderItem(order=order, material_id=m.id, material_name=m.name,
                                 unit_name='箱', quantity=12, unit_price=1,
                                 amount=12, received_qty=0)
        db.session.add(item); db.session.commit()
        login(client, 'admin', 'admin123')

        html = client.get('/purchase/orders/%d/edit' % order.id).get_data(as_text=True)

        assert '订单明细（物料 / 数量 / 单位 / 单价）' in html
        assert '<th style="width:10%">单位</th>' in html
        assert 'name="unit_name_0"' in html, '编辑页明细行按行索引命名，不再按物料 id'
        assert 'value="箱"' in html, '历史单位快照应保留，不应回填物料当前单位「盒」'


def test_receipt_form_defaults_unit_from_material(client):
    """收货单按物料基本单位自动选中单位，不再停留「无」。"""
    login(client, 'admin', 'admin123')
    html = client.get('/purchase/receipts/new').get_data(as_text=True)

    assert 'id="materialSel"' in html
    assert 'id="unitSel"' in html
    assert 'var materialUnits = {' in html
    assert '默认按物料基本单位收货' in html


def test_order_form_new_row_renames_immediately(client):
    """新增明细行后立即按选中物料重编 name，避免占位名 0 提交报数量错误。"""
    login(client, 'admin', 'admin123')
    html = client.get('/purchase/orders/new').get_data(as_text=True)
    handler = html.split("getElementById('addRow').addEventListener('click', function () {", 1)[1].split('});', 1)[0]
    assert 'body.appendChild(tr)' in handler
    assert 'renumber();' in handler, '新增行后必须立即确认 row_index 已写入'
    assert 'nextRowIndex()' in handler, '每行索引必须唯一，不能按物料 id 命名'
    assert 'name="row_index"' in handler, '提交需携带行索引，否则该行被服务端漏掉'


def test_order_saves_duplicate_material_lines(app_ctx, client):
    """同一物料两行（不同单位/单价）保存后都保留，编辑页各自回填。"""
    from app.models.unit import Unit

    with app_ctx.app_context():
        m = Material.query.filter_by(code='M0001').first()
        assert m is not None and Unit.query.filter_by(name='盒', is_active=True).first()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/purchase/orders/new')
        resp = client.post('/purchase/orders/new', data={
            'csrf_token': token, 'supplier_id': '0', 'supplier_name': '重复物料供应商',
            'order_date': '2026-11-25', 'delivery_date': '2026-12-01',
            'items_format': 'row', 'row_index': ['0', '1'],
            'material_id_0': str(m.id), 'qty_0': '1', 'unit_name_0': '个', 'price_0': '5',
            'material_id_1': str(m.id), 'qty_1': '1', 'unit_name_1': '盒', 'price_1': '480',
            'remark': '重复物料两行',
        }, follow_redirects=True)
        assert resp.status_code == 200
        order = PurchaseOrder.query.order_by(PurchaseOrder.id.desc()).first()
        assert len(order.items) == 2
        assert {i.material_id for i in order.items} == {m.id}
        assert sorted(float(i.unit_price) for i in order.items) == [5.0, 480.0]
        assert abs(float(order.total_amount) - 485.0) < 0.01

        html = client.get('/purchase/orders/%d/edit' % order.id).get_data(as_text=True)
        assert 'data-row-index="1"' in html
        assert 'name="price_0"' in html and 'name="price_1"' in html
        assert 'value="480.00"' in html


def test_receipt_confirm_increases_stock(app_ctx, client):
    with app_ctx.app_context():
        m = Material(code='PM002', name='收货物料', unit='个', is_active=True)
        w = Warehouse(name='采购仓')
        db.session.add_all([m, w]); db.session.flush()
        inv = Inventory(warehouse_id=w.id, material_id=m.id, quantity=10, warn_threshold=0)
        db.session.add(inv); db.session.flush()
        order = PurchaseOrder(order_no='PO-TEST-001', supplier_name='供应商A',
                              status='pending', total_amount=0, created_by=1)
        oi = PurchaseOrderItem(order=order, material_id=m.id, material_name=m.name,
                               quantity=20, unit_price=1, amount=20, received_qty=0)
        db.session.add_all([order, oi]); db.session.flush()
        rn = PurchaseReceipt(receipt_no='RN-TEST-001', purchase_order_id=order.id,
                             supplier_name='供应商A', warehouse_id=w.id, status='draft', created_by=1)
        ri = PurchaseReceiptItem(receipt=rn, purchase_order_item_id=oi.id, material_id=m.id,
                                 material_name=m.name, quantity=20)
        db.session.add_all([rn, ri]); db.session.commit()

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/purchase/receipts/%d' % rn.id)
        resp = client.post('/purchase/receipts/%d/confirm' % rn.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        db.session.expire_all()
        assert db.session.get(Inventory, inv.id).quantity == 30
        assert db.session.get(PurchaseReceipt, rn.id).status == 'confirmed'
        assert db.session.get(PurchaseOrderItem, oi.id).received_qty == 20
        assert db.session.get(PurchaseOrder, order.id).status == 'received'


def test_delete_confirmed_receipt_reverses_stock(app_ctx, client):
    with app_ctx.app_context():
        m = Material(code='PM003', name='收货冲销物料', unit='个', is_active=True)
        w = Warehouse(name='采购仓2')
        db.session.add_all([m, w]); db.session.flush()
        inv = Inventory(warehouse_id=w.id, material_id=m.id, quantity=5, warn_threshold=0)
        db.session.add(inv); db.session.flush()
        rn = PurchaseReceipt(receipt_no='RN-TEST-002', warehouse_id=w.id, status='draft', created_by=1)
        ri = PurchaseReceiptItem(receipt=rn, material_id=m.id, material_name=m.name, quantity=7)
        db.session.add_all([rn, ri]); db.session.commit()
        from app.services.purchase_service import confirm_receipt
        confirm_receipt(rn, 1)
        assert db.session.get(Inventory, inv.id).quantity == 12
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/purchase/receipts')
        client.post('/purchase/receipts/%d/delete' % rn.id,
                    data={'csrf_token': token}, follow_redirects=True)
        db.session.expire_all()
        assert db.session.get(Inventory, inv.id).quantity == 5
        assert db.session.get(PurchaseReceipt, rn.id).is_deleted is True


def test_purchase_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    assert client.get('/purchase/orders').status_code == 403
