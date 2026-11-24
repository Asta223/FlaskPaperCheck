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
        assert 'name="unit_name_%d"' % p.id in html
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
    assert 'renumber();' in handler, '新增行后必须立即 renumber，否则默认产品不触发 change 时 name 停留在 qty_0'
    assert 'name="qty_0"' in handler, '占位名仍应存在，由 renumber 替换'


def test_delivery_form_defaults_unit_from_material(app_ctx, client):
    """发货单按物料/产品基本单位自动选中单位，不再停留「无」。"""
    with app_ctx.app_context():
        login(client, 'admin', 'admin123')
        html = client.get('/sales/deliveries/new').get_data(as_text=True)

        assert 'id="materialSel"' in html
        assert 'id="unitSel"' in html
        assert 'var materialUnits = {' in html
        assert 'var productUnits = {' in html
        assert '默认按物料/产品基本单位发货' in html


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


def test_sales_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    resp = client.get('/sales/orders')
    # staff 无 sales.view：装饰器 abort 403
    assert resp.status_code == 403
