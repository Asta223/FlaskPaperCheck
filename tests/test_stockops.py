# -*- coding: utf-8 -*-
"""库存盘点与调拨：确认调库存、流水、冲销、库存不足回滚与权限。"""
from conftest import get_csrf, login

from app import db
from app.models.ledger import StockLedger
from app.models.material import Material
from app.models.stockops import Stocktaking, StockTransfer
from app.models.unit import Unit, UnitConversion
from app.models.warehouse import Inventory, Warehouse


def _warehouses():
    return Warehouse.query.filter_by(is_active=True).order_by(Warehouse.id).limit(2).all()


def _material():
    return Material.query.filter_by(is_active=True).first()


def _set_stock(warehouse_id, material_id, quantity):
    inv = (Inventory.query
           .filter_by(warehouse_id=warehouse_id, material_id=material_id).first())
    if inv is None:
        inv = Inventory(warehouse_id=warehouse_id, material_id=material_id, quantity=0)
        db.session.add(inv)
    inv.quantity = quantity
    db.session.commit()


def _stock(warehouse_id, material_id):
    inv = (Inventory.query
           .filter_by(warehouse_id=warehouse_id, material_id=material_id).first())
    return inv.quantity if inv else 0


def test_stockops_pages_and_menu(client):
    login(client, 'admin', 'admin123')
    assert client.get('/stockops/takings').status_code == 200
    assert client.get('/stockops/takings/new').status_code == 200
    assert client.get('/stockops/transfers').status_code == 200
    assert client.get('/stockops/transfers/new').status_code == 200
    home = client.get('/').get_data(as_text=True)
    assert '盘点单' in home and '调拨单' in home


def test_new_stock_forms_show_unit(client):
    """新建盘点/调拨单的数量字段必须带单位口径。"""
    login(client, 'admin', 'admin123')
    taking_html = client.get('/stockops/takings/new').get_data(as_text=True)
    assert '<th style="width:10%">单位</th>' in taking_html
    assert 'js-unit' in taking_html
    assert '数量均按物料基本单位' in taking_html

    transfer_html = client.get('/stockops/transfers/new').get_data(as_text=True)
    assert 'id="materialSel"' in transfer_html
    assert 'id="unitSel"' in transfer_html
    assert 'var materialUnits = {' in transfer_html
    assert '默认按物料基本单位调拨' in transfer_html


def test_taking_confirm_adjusts_stock_and_ledger(app_ctx, client):
    with app_ctx.app_context():
        wh = _warehouses()[0]
        mat = _material()
        _set_stock(wh.id, mat.id, 100)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/takings/new')
        resp = client.post('/stockops/takings/new', data={
            'csrf_token': token, 'warehouse_id': str(wh.id),
            'taking_date': '2026-11-23', 'remark': '月度盘点',
            'item_material_ids': [str(mat.id)], 'item_actual_qty': ['95'],
        }, follow_redirects=True)
        assert resp.status_code == 200
        taking = Stocktaking.query.first()
        assert taking is not None
        assert taking.status == 'draft'
        item = taking.items[0]
        assert (item.book_qty, item.actual_qty, item.diff_qty) == (100, 95, -5)

        token = get_csrf(client, '/stockops/takings/%d' % taking.id)
        resp = client.post('/stockops/takings/%d/confirm' % taking.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert _stock(wh.id, mat.id) == 95
        assert taking.status == 'confirmed'
        ledger = StockLedger.query.filter_by(doc_no='%s-ADJ' % taking.taking_no).first()
        assert ledger is not None and ledger.doc_type == 'out'
        assert ledger.quantity == 5 and ledger.before_balance == 100 and ledger.after_balance == 95


def test_delete_confirmed_taking_reverses_stock(app_ctx, client):
    with app_ctx.app_context():
        wh = _warehouses()[0]
        mat = _material()
        _set_stock(wh.id, mat.id, 100)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/takings/new')
        client.post('/stockops/takings/new', data={
            'csrf_token': token, 'warehouse_id': str(wh.id),
            'taking_date': '2026-11-23', 'item_material_ids': [str(mat.id)],
            'item_actual_qty': ['97'],
        }, follow_redirects=True)
        taking = Stocktaking.query.first()
        token = get_csrf(client, '/stockops/takings/%d' % taking.id)
        client.post('/stockops/takings/%d/confirm' % taking.id,
                    data={'csrf_token': token}, follow_redirects=True)
        assert _stock(wh.id, mat.id) == 97

        token = get_csrf(client, '/stockops/takings')
        resp = client.post('/stockops/takings/%d/delete' % taking.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert taking.is_deleted is True
        assert _stock(wh.id, mat.id) == 100
        assert StockLedger.query.filter_by(doc_no='%s-ADJ-R' % taking.taking_no).first()


def test_transfer_confirm_moves_stock_between_warehouses(app_ctx, client):
    with app_ctx.app_context():
        src, dst = _warehouses()
        assert src.id != dst.id
        mat = _material()
        _set_stock(src.id, mat.id, 50)
        _set_stock(dst.id, mat.id, 10)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/transfers/new')
        resp = client.post('/stockops/transfers/new', data={
            'csrf_token': token, 'from_wh_id': str(src.id), 'to_wh_id': str(dst.id),
            'material_id': str(mat.id), 'unit_id': '0', 'quantity': '20',
            'transfer_date': '2026-11-23', 'remark': '调拨',
        }, follow_redirects=True)
        assert resp.status_code == 200
        transfer = StockTransfer.query.first()
        assert transfer.quantity == 20 and transfer.status == 'draft'

        token = get_csrf(client, '/stockops/transfers/%d' % transfer.id)
        resp = client.post('/stockops/transfers/%d/confirm' % transfer.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert _stock(src.id, mat.id) == 30
        assert _stock(dst.id, mat.id) == 30
        assert transfer.status == 'confirmed'
        assert StockLedger.query.filter_by(doc_no='%s-OUT' % transfer.transfer_no).first()
        assert StockLedger.query.filter_by(doc_no='%s-IN' % transfer.transfer_no).first()


def test_transfer_insufficient_stock_rolls_back(app_ctx, client):
    with app_ctx.app_context():
        src, dst = _warehouses()
        mat = _material()
        _set_stock(src.id, mat.id, 5)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/transfers/new')
        client.post('/stockops/transfers/new', data={
            'csrf_token': token, 'from_wh_id': str(src.id), 'to_wh_id': str(dst.id),
            'material_id': str(mat.id), 'unit_id': '0', 'quantity': '20',
            'transfer_date': '2026-11-23',
        }, follow_redirects=True)
        transfer = StockTransfer.query.first()
        token = get_csrf(client, '/stockops/transfers/%d' % transfer.id)
        resp = client.post('/stockops/transfers/%d/confirm' % transfer.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert '库存不足' in resp.get_data(as_text=True)
        assert transfer.status == 'draft'
        assert _stock(src.id, mat.id) == 5
        assert not StockLedger.query.filter_by(doc_no='%s-OUT' % transfer.transfer_no).all()


def test_delete_confirmed_transfer_reverses(app_ctx, client):
    with app_ctx.app_context():
        src, dst = _warehouses()
        mat = _material()
        _set_stock(src.id, mat.id, 50)
        _set_stock(dst.id, mat.id, 10)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/transfers/new')
        client.post('/stockops/transfers/new', data={
            'csrf_token': token, 'from_wh_id': str(src.id), 'to_wh_id': str(dst.id),
            'material_id': str(mat.id), 'unit_id': '0', 'quantity': '20',
            'transfer_date': '2026-11-23',
        }, follow_redirects=True)
        transfer = StockTransfer.query.first()
        token = get_csrf(client, '/stockops/transfers/%d' % transfer.id)
        client.post('/stockops/transfers/%d/confirm' % transfer.id,
                    data={'csrf_token': token}, follow_redirects=True)

        token = get_csrf(client, '/stockops/transfers')
        resp = client.post('/stockops/transfers/%d/delete' % transfer.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert transfer.is_deleted is True
        assert _stock(src.id, mat.id) == 50
        assert _stock(dst.id, mat.id) == 10
        assert StockLedger.query.filter_by(doc_no='%s-OUT-R' % transfer.transfer_no).first()


def test_recycle_restore_confirmed_taking(app_ctx, client):
    with app_ctx.app_context():
        wh = _warehouses()[0]
        mat = _material()
        _set_stock(wh.id, mat.id, 100)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/takings/new')
        client.post('/stockops/takings/new', data={
            'csrf_token': token, 'warehouse_id': str(wh.id),
            'taking_date': '2026-11-23', 'item_material_ids': [str(mat.id)],
            'item_actual_qty': ['95'],
        }, follow_redirects=True)
        taking = Stocktaking.query.first()
        token = get_csrf(client, '/stockops/takings/%d' % taking.id)
        client.post('/stockops/takings/%d/confirm' % taking.id,
                    data={'csrf_token': token}, follow_redirects=True)
        token = get_csrf(client, '/stockops/takings')
        client.post('/stockops/takings/%d/delete' % taking.id,
                    data={'csrf_token': token}, follow_redirects=True)
        assert _stock(wh.id, mat.id) == 100

        # 回收站恢复已确认盘点单：差异重新入账
        token = get_csrf(client, '/system/recycle?type_key=stocktaking')
        resp = client.post('/system/recycle/stocktaking/%d/restore' % taking.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert taking.is_deleted is False
        assert _stock(wh.id, mat.id) == 95
        assert StockLedger.query.filter_by(doc_no='%s-ADJ-RS' % taking.taking_no).first()


def test_transfer_unit_conversion(app_ctx, client):
    with app_ctx.app_context():
        conv = UnitConversion.query.first()
        assert conv is not None, '种子应包含示例单位换算'
        mat = db.session.get(Material, conv.material_id)
        unit = db.session.get(Unit, conv.unit_id)
        src, dst = _warehouses()
        _set_stock(src.id, mat.id, int(conv.factor) * 2)
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/stockops/transfers/new')
        resp = client.post('/stockops/transfers/new', data={
            'csrf_token': token, 'from_wh_id': str(src.id), 'to_wh_id': str(dst.id),
            'material_id': str(mat.id), 'unit_id': str(unit.id), 'quantity': '1',
            'transfer_date': '2026-11-23',
        }, follow_redirects=True)
        assert resp.status_code == 200
        transfer = StockTransfer.query.first()
        assert transfer.quantity == int(conv.factor)
        assert transfer.input_quantity == 1
        assert transfer.unit_name == unit.name


def test_stockops_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    assert client.get('/stockops/takings').status_code == 403
    assert client.get('/stockops/transfers').status_code == 403
