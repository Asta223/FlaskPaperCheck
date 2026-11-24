# -*- coding: utf-8 -*-
"""销售订单与发货单：CRUD / 金额计算 / 出库扣减 / 库存不足回滚 / 冲销 / 权限。"""
from conftest import get_csrf, login

from app import db
from app.models.material import Material
from app.models.partner import Customer
from app.models.production import Product
from app.models.sales import DeliveryNote, DeliveryNoteItem, SalesOrder, SalesOrderItem
from app.models.warehouse import Inventory, Warehouse


def _seed_product(client):
    """通过 ORM 建一个产品 + 物料 + 仓库 + 库存（app_ctx 可用）。"""
    pass


def test_sales_menu_and_list(client):
    login(client, 'admin', 'admin123')
    resp = client.get('/sales/orders')
    assert resp.status_code == 200
    html = resp.data.decode('utf-8')
    assert '销售订单' in html
    resp2 = client.get('/sales/deliveries')
    assert resp2.status_code == 200


def test_order_create_amount_and_edit(app_ctx, client):
    with app_ctx.app_context():
        p = Product(code='SPRD001', name='测试产品', unit='个')
        db.session.add(p)
        db.session.flush()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/orders/new')
        resp = client.post('/sales/orders/new', data={
            'csrf_token': token, 'customer_id': '0', 'customer_name': '测试客户',
            'order_date': '2026-11-23', 'delivery_date': '2026-11-30',
            'product_ids': str(p.id), 'qty_%d' % p.id: '10',
            'unit_name_%d' % p.id: '个', 'price_%d' % p.id: '12.50', 'remark': '',
        }, follow_redirects=True)
        assert resp.status_code == 200
        order = SalesOrder.query.filter_by(order_no=SalesOrder.query.first().order_no).first()
        order = SalesOrder.query.order_by(SalesOrder.id.desc()).first()
        assert order.customer_name == '测试客户'
        assert order.status == 'pending'
        assert abs(float(order.total_amount) - 125.00) < 0.01
        assert len(order.items) == 1
        assert order.items[0].product_name == '测试产品'
        assert order.items[0].unit_name == '个'
        assert abs(float(order.items[0].amount) - 125.00) < 0.01

        # 编辑改数量与单价
        token2 = get_csrf(client, '/sales/orders/%d/edit' % order.id)
        resp2 = client.post('/sales/orders/%d/edit' % order.id, data={
            'csrf_token': token2, 'customer_id': '0', 'customer_name': '测试客户2',
            'order_date': '2026-11-23', 'delivery_date': '2026-12-01',
            'product_ids': str(p.id), 'qty_%d' % p.id: '4',
            'unit_name_%d' % p.id: '个', 'price_%d' % p.id: '20', 'remark': '改',
        }, follow_redirects=True)
        assert resp2.status_code == 200
        db.session.refresh(order)
        assert order.customer_name == '测试客户2'
        assert abs(float(order.total_amount) - 80.00) < 0.01


def test_order_form_shows_unit_and_keeps_snapshot(app_ctx, client):
    """销售订单编辑页显示单位列，并保留历史单位快照而非被产品当前单位覆盖。"""
    with app_ctx.app_context():
        p = Product(code='SPRUNIT01', name='单位快照产品', unit='盒')
        order = SalesOrder(order_no='SO-UNIT-001', customer_name='单位客户',
                           status='pending', total_amount=12, created_by=1)
        db.session.add_all([p, order]); db.session.flush()
        db.session.add(SalesOrderItem(
            order=order, product_id=p.id, product_name=p.name,
            unit_name='箱', quantity=12, unit_price=1, amount=12, shipped_qty=0))
        db.session.commit()
        login(client, 'admin', 'admin123')

        html = client.get('/sales/orders/%d/edit' % order.id).get_data(as_text=True)

        assert '订单明细（产品 / 数量 / 单位 / 单价）' in html
        assert '<th style="width:10%">单位</th>' in html
        assert 'name="unit_name_0"' in html, '编辑页明细行按行索引命名，不再按产品 id'
        assert 'value="箱"' in html, '历史单位快照应保留，不应回填产品当前单位「盒」'


def test_order_form_autofills_customer_name_from_archive(app_ctx, client):
    """新建/编辑销售订单选择客户档案时，注入名称映射并由 JS 自动带出名称。"""
    with app_ctx.app_context():
        c = Customer(code='CUS-AUTO', name='圣诞礼品贸易公司')
        db.session.add(c)
        db.session.commit()
        login(client, 'admin', 'admin123')

        html = client.get('/sales/orders/new').get_data(as_text=True)
        # id→精确名称映射从服务端注入（tojson 后中文为 \uXXXX）
        assert 'var customerNames = {' in html
        assert 'customer_name_map' in html or 'var customerNames' in html
        import json
        names = json.loads('{' + html.split('var customerNames = {', 1)[1].split('};', 1)[0] + '}')
        assert str(c.id) in names
        assert names[str(c.id)] == '圣诞礼品贸易公司'
        # JS 在 change 与初始化时把名称写入输入框并置灰
        assert 'custName.value = customerNames[cid]' in html
        assert "custSel.addEventListener('change', syncCustomer)" in html
        assert 'id="customerNameHint"' in html


def test_order_create_uses_customer_archive_name(app_ctx, client):
    """提交时即使客户名称框被绕过篡改，也以客户档案名称为准。"""
    with app_ctx.app_context():
        c = Customer(code='CUS-SNAP', name='档案正式名称')
        db.session.add(c)
        db.session.flush()
        p = Product(code='SPCUS001', name='联动产品', unit='个')
        db.session.add(p)
        db.session.flush()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/orders/new')
        resp = client.post('/sales/orders/new', data={
            'csrf_token': token, 'customer_id': str(c.id), 'customer_name': '被篡改的名称',
            'order_date': '2026-11-25', 'delivery_date': '2026-12-01',
            'product_ids': str(p.id), 'qty_%d' % p.id: '1',
            'unit_name_%d' % p.id: '个', 'price_%d' % p.id: '10', 'remark': '',
        }, follow_redirects=True)
        assert resp.status_code == 200
        order = SalesOrder.query.order_by(SalesOrder.id.desc()).first()
        assert order.customer_id == c.id
        assert order.customer_name == '档案正式名称'


def test_order_form_new_row_renames_immediately(app_ctx, client):
    """新增明细行后立即按选中产品重编 name，避免占位名 0 提交报数量错误。"""
    login(client, 'admin', 'admin123')
    html = client.get('/sales/orders/new').get_data(as_text=True)
    # 截取 addRow 的 click 处理函数体
    handler = html.split("getElementById('addRow').addEventListener('click', function () {", 1)[1].split('});', 1)[0]
    assert 'body.appendChild(tr)' in handler
    assert 'renumber();' in handler, '新增行后必须立即确认 row_index 已写入'
    assert 'nextRowIndex()' in handler, '每行索引必须唯一，不能按产品 id 命名'
    assert 'name="row_index"' in handler, '提交需携带行索引，否则该行被服务端漏掉'


def test_delivery_form_defaults_unit_from_material(app_ctx, client):
    """发货单多明细表格按物料/产品基本单位自动选中单位，单位选项来自单位档案。"""
    with app_ctx.app_context():
        login(client, 'admin', 'admin123')
        html = client.get('/sales/deliveries/new').get_data(as_text=True)

        assert 'id="itemsBody"' in html
        assert 'name="row_index"' in html
        assert 'var materialUnits = {' in html
        assert 'var productUnits = {' in html
        assert 'var unitOptions = [' in html
        assert '默认按物料/产品基本单位发货' in html
        assert 'syncOrder();' in html


def test_delivery_confirm_deducts_stock(app_ctx, client):
    with app_ctx.app_context():
        p = Product(code='SPRD002', name='发货产品', unit='个')
        m = Material(code='SM001', name='发货物料', unit='个', is_active=True)
        w = Warehouse(name='销售仓')
        db.session.add_all([p, m, w])
        db.session.flush()
        inv = Inventory(warehouse_id=w.id, material_id=m.id, quantity=100, warn_threshold=0)
        db.session.add(inv)
        db.session.flush()
        order = SalesOrder(order_no='SO-TEST-001', customer_name='客户A', status='pending',
                           total_amount=0, created_by=1)
        item = SalesOrderItem(order=order, product_id=p.id, product_name=p.name,
                              quantity=10, unit_price=5, amount=50, shipped_qty=0)
        db.session.add_all([order, item])
        db.session.flush()
        dn = DeliveryNote(delivery_no='DN-TEST-001', sales_order_id=order.id,
                          customer_name='客户A', warehouse_id=w.id, status='draft', created_by=1)
        di = DeliveryNoteItem(delivery=dn, product_id=p.id, product_name=p.name,
                              sales_order_item_id=item.id,
                              material_id=m.id, material_name=m.name, quantity=10)
        db.session.add_all([dn, di])
        db.session.commit()

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/deliveries/%d' % dn.id)
        resp = client.post('/sales/deliveries/%d/confirm' % dn.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        db.session.expire_all()
        assert db.session.get(Inventory, inv.id).quantity == 90
        assert db.session.get(DeliveryNote, dn.id).status == 'confirmed'
        assert db.session.get(SalesOrderItem, item.id).shipped_qty == 10
        assert db.session.get(SalesOrder, order.id).status == 'shipped'


def test_delivery_insufficient_stock_rollback(app_ctx, client):
    with app_ctx.app_context():
        m = Material(code='SM002', name='缺货物料', unit='个', is_active=True)
        w = Warehouse(name='销售仓2')
        db.session.add_all([m, w]); db.session.flush()
        inv = Inventory(warehouse_id=w.id, material_id=m.id, quantity=2, warn_threshold=0)
        db.session.add(inv); db.session.flush()
        dn = DeliveryNote(delivery_no='DN-TEST-002', warehouse_id=w.id, status='draft', created_by=1)
        di = DeliveryNoteItem(delivery=dn, product_name='X', material_id=m.id,
                              material_name=m.name, quantity=10)
        db.session.add_all([dn, di]); db.session.commit()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/deliveries/%d' % dn.id)
        client.post('/sales/deliveries/%d/confirm' % dn.id,
                    data={'csrf_token': token}, follow_redirects=True)
        db.session.expire_all()
        # 库存未变、单据仍草稿（整体回滚）
        assert db.session.get(Inventory, inv.id).quantity == 2
        assert db.session.get(DeliveryNote, dn.id).status == 'draft'


def test_delete_confirmed_delivery_reverses_stock(app_ctx, client):
    with app_ctx.app_context():
        m = Material(code='SM003', name='冲销物料', unit='个', is_active=True)
        w = Warehouse(name='销售仓3')
        db.session.add_all([m, w]); db.session.flush()
        inv = Inventory(warehouse_id=w.id, material_id=m.id, quantity=50, warn_threshold=0)
        db.session.add(inv); db.session.flush()
        dn = DeliveryNote(delivery_no='DN-TEST-003', warehouse_id=w.id, status='draft', created_by=1)
        di = DeliveryNoteItem(delivery=dn, product_name='Y', material_id=m.id,
                              material_name=m.name, quantity=8)
        db.session.add_all([dn, di]); db.session.commit()

        from app.services.sales_service import confirm_delivery
        confirm_delivery(dn, 1)
        assert db.session.get(Inventory, inv.id).quantity == 42

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/deliveries')
        resp = client.post('/sales/deliveries/%d/delete' % dn.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        db.session.expire_all()
        assert db.session.get(Inventory, inv.id).quantity == 50
        assert db.session.get(DeliveryNote, dn.id).is_deleted is True


def test_delivery_form_carries_order_items(app_ctx, client):
    """新建发货单选择销售订单时，服务端注入未发明细与 BOM 默认出库物料。"""
    from app.models.production import BomItem

    with app_ctx.app_context():
        p = Product(code='DNCARRY01', name='CarryProduct', unit='个')
        m = Material(code='DNCARRYM1', name='CarryMaterial', unit='个', is_active=True)
        db.session.add_all([p, m]); db.session.flush()
        db.session.add(BomItem(product_id=p.id, material_id=m.id, quantity=2, unit='个'))
        order = SalesOrder(order_no='SO-DN-CARRY', customer_name='CarryCustomer',
                           status='pending', total_amount=0, created_by=1)
        item = SalesOrderItem(order=order, product_id=p.id, product_name=p.name,
                              quantity=5, unit_price=1, amount=5, shipped_qty=1)
        db.session.add_all([order, item]); db.session.commit()
        login(client, 'admin', 'admin123')

        html = client.get('/sales/deliveries/new').get_data(as_text=True)

        assert 'var orderData = {' in html
        assert 'SO-DN-CARRY' in html
        assert '"item_id": %d' % item.id in html
        assert '"remaining_qty": 4' in html
        assert '"material_id": %d' % m.id in html
        assert '"usage": 2.0' in html


def test_delivery_create_multiple_lines_and_confirm(app_ctx, client):
    """一单多行：订单产品行 + 手工行同时发货，确认后按产品数量回写、按物料数量扣库。"""
    from app.models.unit import Unit

    with app_ctx.app_context():
        p = Product(code='DNMULTI001', name='MultiProduct', unit='个')
        m = Material(code='DNMULTIM01', name='MultiMaterial', unit='个', is_active=True)
        w = Warehouse(name='多发明细仓')
        db.session.add_all([p, m, w]); db.session.flush()
        inv = Inventory(warehouse_id=w.id, material_id=m.id, quantity=100, warn_threshold=0)
        db.session.add(inv)
        order = SalesOrder(order_no='SO-DN-MULTI', customer_name='MultiCustomer',
                           status='pending', total_amount=0, created_by=1)
        oi = SalesOrderItem(order=order, product_id=p.id, product_name=p.name,
                            quantity=5, unit_price=1, amount=5, shipped_qty=0)
        db.session.add_all([inv, order, oi]); db.session.commit()
        unit = Unit.query.filter_by(name='个', is_active=True).first()
        assert unit is not None
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/deliveries/new')

        resp = client.post('/sales/deliveries/new', data={
            'csrf_token': token, 'sales_order_id': str(order.id),
            'warehouse_id': str(w.id), 'delivery_date': '2026-11-25', 'remark': '多行发货',
            'row_index': ['0', '1'],
            'source_0': 'order', 'order_item_id_0': str(oi.id),
            'product_id_0': str(p.id), 'product_qty_0': '2',
            'material_id_0': str(m.id), 'qty_0': '4', 'unit_id_0': str(unit.id),
            'source_1': 'manual', 'product_id_1': '0',
            'material_id_1': str(m.id), 'qty_1': '3', 'unit_id_1': str(unit.id),
        }, follow_redirects=True)
        assert resp.status_code == 200
        dn = DeliveryNote.query.order_by(DeliveryNote.id.desc()).first()
        assert len(dn.items) == 2
        order_lines = [i for i in dn.items if i.sales_order_item_id == oi.id]
        manual_lines = [i for i in dn.items if i.sales_order_item_id is None]
        assert len(order_lines) == 1 and len(manual_lines) == 1
        assert order_lines[0].order_quantity == 2
        assert order_lines[0].quantity == 4
        assert manual_lines[0].order_quantity is None
        assert manual_lines[0].quantity == 3

        token2 = get_csrf(client, '/sales/deliveries/%d' % dn.id)
        client.post('/sales/deliveries/%d/confirm' % dn.id,
                    data={'csrf_token': token2}, follow_redirects=True)
        db.session.expire_all()
        assert db.session.get(Inventory, inv.id).quantity == 93
        # 订单已发数按产品口径（2），不是按物料出库数（4+3）
        assert db.session.get(SalesOrderItem, oi.id).shipped_qty == 2
        assert db.session.get(SalesOrder, order.id).status == 'partial'


def test_delivery_create_rejects_over_shipment(app_ctx, client):
    """订单行本次发货数超过未发数量时拒绝保存，不留空单据。"""
    from app.models.unit import Unit

    with app_ctx.app_context():
        p = Product(code='DNOVER001', name='OverProduct', unit='个')
        m = Material(code='DNOVERMM1', name='OverMaterial', unit='个', is_active=True)
        w = Warehouse(name='超发仓')
        db.session.add_all([p, m, w]); db.session.flush()
        order = SalesOrder(order_no='SO-DN-OVER', customer_name='OverCustomer',
                           status='pending', total_amount=0, created_by=1)
        oi = SalesOrderItem(order=order, product_id=p.id, product_name=p.name,
                            quantity=1, unit_price=1, amount=1, shipped_qty=0)
        db.session.add_all([order, oi]); db.session.commit()
        unit = Unit.query.filter_by(name='个', is_active=True).first()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/deliveries/new')

        resp = client.post('/sales/deliveries/new', data={
            'csrf_token': token, 'sales_order_id': str(order.id),
            'warehouse_id': str(w.id), 'delivery_date': '2026-11-25', 'remark': '',
            'row_index': ['0'], 'source_0': 'order', 'order_item_id_0': str(oi.id),
            'product_id_0': str(p.id), 'product_qty_0': '2',
            'material_id_0': str(m.id), 'qty_0': '2', 'unit_id_0': str(unit.id),
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert '不能超过未发数量 1' in resp.get_data(as_text=True)
        assert DeliveryNote.query.count() == 0


def test_order_saves_duplicate_product_lines(app_ctx, client):
    """同一产品两行（不同单位/单价）保存后都保留，编辑页各自回填。"""
    from app.models.unit import Unit

    with app_ctx.app_context():
        p = Product.query.filter_by(code='PRD001').first()
        assert p is not None and Unit.query.filter_by(name='箱', is_active=True).first()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/sales/orders/new')
        resp = client.post('/sales/orders/new', data={
            'csrf_token': token, 'customer_id': '0', 'customer_name': '重复产品客户',
            'order_date': '2026-11-25', 'delivery_date': '2026-12-01',
            'items_format': 'row', 'row_index': ['0', '1'],
            'product_id_0': str(p.id), 'qty_0': '1', 'unit_name_0': '个', 'price_0': '20',
            'product_id_1': str(p.id), 'qty_1': '1', 'unit_name_1': '箱', 'price_1': '2000',
            'remark': '重复产品两行',
        }, follow_redirects=True)
        assert resp.status_code == 200
        order = SalesOrder.query.order_by(SalesOrder.id.desc()).first()
        assert len(order.items) == 2
        assert {i.product_id for i in order.items} == {p.id}
        assert sorted(float(i.unit_price) for i in order.items) == [20.0, 2000.0]
        assert abs(float(order.total_amount) - 2020.0) < 0.01

        html = client.get('/sales/orders/%d/edit' % order.id).get_data(as_text=True)
        assert 'data-row-index="1"' in html
        assert 'name="price_0"' in html and 'name="price_1"' in html
        assert 'value="2000.00"' in html


def test_sales_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    resp = client.get('/sales/orders')
    # staff 无 sales.view：装饰器 abort 403
    assert resp.status_code == 403
