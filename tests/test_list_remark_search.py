# -*- coding: utf-8 -*-
"""业务单据列表备注查询：关键词应能按备注命中单据。"""
from datetime import date

from conftest import login

from app import db
from app.models.material import Material
from app.models.production import WorkOrder
from app.models.purchase import PurchaseOrder, PurchaseReceipt
from app.models.quality import InspectionOrder
from app.models.sales import DeliveryNote, SalesOrder
from app.models.stockops import Stocktaking, StockTransfer
from app.models.warehouse import StockDocument, Warehouse

MARK = 'SRCH-备注-圣诞树加急'


def _warehouse_id():
    warehouse = Warehouse.query.first()
    assert warehouse is not None
    return warehouse.id


def _material():
    material = Material.query.first()
    assert material is not None
    return material


def _add(*objs):
    db.session.add_all(objs)
    db.session.commit()


def test_sales_order_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        SalesOrder(order_no='SO-SRCH-A', customer_name='甲客户', status='pending',
                   total_amount=1, remark=MARK, created_by=1),
        SalesOrder(order_no='SO-SRCH-B', customer_name='乙客户', status='pending',
                   total_amount=1, remark='无关备注', created_by=1),
    )
    html = client.get('/sales/orders?keyword=圣诞树加急').get_data(as_text=True)
    assert 'SO-SRCH-A' in html
    assert 'SO-SRCH-B' not in html


def test_delivery_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        DeliveryNote(delivery_no='DN-SRCH-A', customer_name='甲客户',
                     warehouse_id=_warehouse_id(), status='draft', remark=MARK, created_by=1),
        DeliveryNote(delivery_no='DN-SRCH-B', customer_name='乙客户',
                     warehouse_id=_warehouse_id(), status='draft', remark='无关', created_by=1),
    )
    html = client.get('/sales/deliveries?keyword=圣诞树加急').get_data(as_text=True)
    assert 'DN-SRCH-A' in html
    assert 'DN-SRCH-B' not in html


def test_purchase_order_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        PurchaseOrder(order_no='PO-SRCH-A', supplier_name='甲供应商', status='pending',
                      remark=MARK, created_by=1),
        PurchaseOrder(order_no='PO-SRCH-B', supplier_name='乙供应商', status='pending',
                      remark='无关', created_by=1),
    )
    html = client.get('/purchase/orders?keyword=圣诞树加急').get_data(as_text=True)
    assert 'PO-SRCH-A' in html
    assert 'PO-SRCH-B' not in html


def test_purchase_receipt_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        PurchaseReceipt(receipt_no='RN-SRCH-A', supplier_name='甲供应商',
                        warehouse_id=_warehouse_id(), status='draft', remark=MARK, created_by=1),
        PurchaseReceipt(receipt_no='RN-SRCH-B', supplier_name='乙供应商',
                        warehouse_id=_warehouse_id(), status='draft', remark='无关', created_by=1),
    )
    html = client.get('/purchase/receipts?keyword=圣诞树加急').get_data(as_text=True)
    assert 'RN-SRCH-A' in html
    assert 'RN-SRCH-B' not in html


def test_inspection_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        InspectionOrder(inspection_no='QC-SRCH-A', type='oqc', source_type='other',
                        source_name='抽检甲', inspection_date=date(2026, 11, 23),
                        result='pending', remark=MARK, created_by=1),
        InspectionOrder(inspection_no='QC-SRCH-B', type='oqc', source_type='other',
                        source_name='抽检乙', inspection_date=date(2026, 11, 23),
                        result='pending', remark='无关', created_by=1),
    )
    html = client.get('/quality/inspections?keyword=圣诞树加急').get_data(as_text=True)
    assert 'QC-SRCH-A' in html
    assert 'QC-SRCH-B' not in html


def test_taking_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        Stocktaking(taking_no='TK-SRCH-A', warehouse_id=_warehouse_id(),
                    taking_date=date(2026, 11, 23), status='draft', remark=MARK, created_by=1),
        Stocktaking(taking_no='TK-SRCH-B', warehouse_id=_warehouse_id(),
                    taking_date=date(2026, 11, 23), status='draft', remark='无关', created_by=1),
    )
    html = client.get('/stockops/takings?keyword=圣诞树加急').get_data(as_text=True)
    assert 'TK-SRCH-A' in html
    assert 'TK-SRCH-B' not in html


def test_transfer_search_by_remark(client):
    login(client, 'admin', 'admin123')
    wh = _warehouse_id()
    m = _material()
    _add(
        StockTransfer(transfer_no='TR-SRCH-A', from_wh_id=wh, to_wh_id=wh,
                      material_id=m.id, material_name=m.name, quantity=1, unit_name='个',
                      transfer_date=date(2026, 11, 23), status='draft', remark=MARK, created_by=1),
        StockTransfer(transfer_no='TR-SRCH-B', from_wh_id=wh, to_wh_id=wh,
                      material_id=m.id, material_name=m.name, quantity=1, unit_name='个',
                      transfer_date=date(2026, 11, 23), status='draft', remark='无关', created_by=1),
    )
    html = client.get('/stockops/transfers?keyword=圣诞树加急').get_data(as_text=True)
    assert 'TR-SRCH-A' in html
    assert 'TR-SRCH-B' not in html


def test_work_order_search_by_remark(client):
    login(client, 'admin', 'admin123')
    _add(
        WorkOrder(order_no='WO-SRCH-A', product_name='产品甲', quantity=1,
                  status='pending', remark=MARK, created_by=1),
        WorkOrder(order_no='WO-SRCH-B', product_name='产品乙', quantity=1,
                  status='pending', remark='无关', created_by=1),
    )
    html = client.get('/production/orders?keyword=圣诞树加急').get_data(as_text=True)
    assert 'WO-SRCH-A' in html
    assert 'WO-SRCH-B' not in html


def test_stock_doc_search_by_remark(client):
    login(client, 'admin', 'admin123')
    m = _material()
    _add(
        StockDocument(doc_no='OUT-SRCH-A', doc_type='out', warehouse_id=_warehouse_id(),
                      material_id=m.id, quantity=1, handler_id=1, remark=MARK, created_by=1),
        StockDocument(doc_no='OUT-SRCH-B', doc_type='out', warehouse_id=_warehouse_id(),
                      material_id=m.id, quantity=1, handler_id=1, remark='无关', created_by=1),
    )
    html = client.get('/warehouse/docs?keyword=圣诞树加急').get_data(as_text=True)
    assert 'OUT-SRCH-A' in html
    assert 'OUT-SRCH-B' not in html


def test_search_keyword_is_preserved_in_placeholder(client):
    """查询框应提示支持备注搜索。"""
    login(client, 'admin', 'admin123')
    expected = {
        '/sales/orders': '订单号 / 客户名称 / 备注',
        '/sales/deliveries': '发货单号 / 客户名称 / 备注',
        '/purchase/orders': '订单号 / 供应商名称 / 备注',
        '/purchase/receipts': '收货单号 / 供应商名称 / 备注',
        '/quality/inspections': '单号 / 对象名称 / 备注',
        '/stockops/takings': '盘点单号 / 备注',
        '/stockops/transfers': '调拨单号 / 物料 / 备注',
        '/production/orders': '工单号 / 产品 / 备注',
        '/warehouse/docs': '单据号 / 物料 / 备注',
    }
    for url, placeholder in expected.items():
        html = client.get(url).get_data(as_text=True)
        assert placeholder in html, '%s 查询框未提示备注搜索' % url
