# -*- coding: utf-8 -*-
"""业务单据列表备注列：渲染、安全截断、title 全文与列数一致性回归。"""
from datetime import date
import re

import pytest
from conftest import login

from app import db
from app.models.material import Material
from app.models.production import WorkOrder
from app.models.purchase import PurchaseOrder, PurchaseReceipt
from app.models.quality import InspectionOrder
from app.models.sales import DeliveryNote, SalesOrder
from app.models.stockops import Stocktaking, StockTransfer
from app.models.warehouse import StockDocument, Warehouse

MARK = 'RMRK-LIST-备注'
LONG_REMARK = '区分同客户同金额同日期的单据' * 4
CELL_RE = re.compile(r'<td class="text-muted small" title="([^"]*)">([^<]*)</td>')


def _plain(text):
    """去掉表头里的样式标签，取中文列名。"""
    return re.sub(r'<[^>]+>', '', text).strip()


def _headers(html):
    """取第一个表头的列名列表。"""
    match = re.search(r'<thead[^>]*>(.*?)</thead>', html, re.S)
    assert match, '页面无表头'
    return [_plain(item) for item in re.findall(r'<th[^>]*>(.*?)</th>', match.group(1), re.S)]


def _first_row_cell_count(html):
    """取第一条数据行的单元格数（跳过表头与空状态）。"""
    match = re.search(r'<tbody[^>]*>\s*<tr[^>]*>(.*?)</tr>', html, re.S)
    assert match, '页面无数据行'
    return len(re.findall(r'<td\b', match.group(1)))


def _remark_cells(html):
    """取所有备注单元格：(title 全文, 可见截断文本)。"""
    return CELL_RE.findall(html)


def _warehouse_id():
    warehouse = Warehouse.query.first()
    assert warehouse is not None, '种子数据应有仓库'
    return warehouse.id


def _make_delivery():
    return DeliveryNote(delivery_no='DN-REMARK-1', customer_name='备注测试客户',
                        warehouse_id=_warehouse_id(), status='draft',
                        remark=MARK, created_by=1)


def _make_purchase_order():
    return PurchaseOrder(order_no='PO-REMARK-1', supplier_name='备注测试供应商',
                         status='pending', remark=MARK, created_by=1)


def _make_purchase_receipt():
    return PurchaseReceipt(receipt_no='RN-REMARK-1', supplier_name='备注测试供应商',
                           warehouse_id=_warehouse_id(), status='draft',
                           remark=MARK, created_by=1)


def _make_inspection():
    return InspectionOrder(inspection_no='QC-REMARK-1', type='oqc', source_type='other',
                           source_name='备注抽检', inspection_date=date(2026, 11, 23),
                           result='pending', remark=MARK, created_by=1)


def _make_taking():
    return Stocktaking(taking_no='TK-REMARK-1', warehouse_id=_warehouse_id(),
                       taking_date=date(2026, 11, 23), status='draft',
                       remark=MARK, created_by=1)


def _make_transfer():
    warehouse_id = _warehouse_id()
    material = Material.query.first()
    assert material is not None, '种子数据应有物料'
    return StockTransfer(transfer_no='TR-REMARK-1', from_wh_id=warehouse_id,
                         to_wh_id=warehouse_id, material_id=material.id,
                         material_name=material.name, quantity=1, unit_name='个',
                         transfer_date=date(2026, 11, 23), status='draft',
                         remark=MARK, created_by=1)


def _make_stock_doc():
    material = Material.query.first()
    assert material is not None, '种子数据应有物料'
    return StockDocument(doc_no='OUT-REMARK-1', doc_type='out',
                         warehouse_id=_warehouse_id(), material_id=material.id,
                         quantity=1, handler_id=1, remark=MARK, created_by=1)


def _make_work_order():
    return WorkOrder(order_no='WO-REMARK-1', product_name='备注测试产品', quantity=1,
                     status='pending', remark=MARK, created_by=1)


def test_sales_order_list_remark_column_and_column_count(client):
    """销售订单列表新增备注列，表头与数据行列数一致。"""
    login(client, 'admin', 'admin123')
    db.session.add(SalesOrder(order_no='SO-REMARK-1', customer_name='备注测试客户',
                              status='pending', total_amount=100, remark=MARK, created_by=1))
    db.session.commit()

    html = client.get('/sales/orders').get_data(as_text=True)
    headers = _headers(html)
    # 首列为带「全选」文字的批量勾选框
    assert headers == ['全选', '订单号', '客户', '下单日期', '交货日期', '订单金额', '状态', '备注', '操作']
    assert _first_row_cell_count(html) == len(headers) == 9
    assert any(MARK in title and text == MARK for title, text in _remark_cells(html))


def test_sales_order_list_truncates_long_remark_but_title_keeps_full(client):
    """长备注只显示 24 字 + 省略号，title 保留全文。"""
    login(client, 'admin', 'admin123')
    db.session.add(SalesOrder(order_no='SO-REMARK-LONG', customer_name='备注测试客户',
                              status='pending', total_amount=100,
                              remark=LONG_REMARK, created_by=1))
    db.session.commit()

    html = client.get('/sales/orders').get_data(as_text=True)
    cells = [(title, text) for title, text in _remark_cells(html) if title == LONG_REMARK]
    assert len(cells) == 1, 'title 应保留完整备注'
    visible = cells[0][1]
    assert visible == LONG_REMARK[:23] + '…'
    assert len(visible) == 24
    assert visible != LONG_REMARK


def test_remark_is_html_escaped_in_cell_and_title(client):
    """备注中的尖括号/引号必须转义，不能注入页面结构。"""
    remark = '<b>加粗</b>&"引号'
    login(client, 'admin', 'admin123')
    db.session.add(SalesOrder(order_no='SO-REMARK-ESC', customer_name='备注测试客户',
                              status='pending', total_amount=100,
                              remark=remark, created_by=1))
    db.session.commit()

    html = client.get('/sales/orders').get_data(as_text=True)
    assert '<b>加粗</b>' not in html
    assert any('&lt;b&gt;加粗&lt;/b&gt;' in visible and '"' not in title
               for title, visible in _remark_cells(html))


def test_sales_order_empty_state_spans_all_columns(client):
    """无单据时空状态仍横跨全部列（含新增备注列）。"""
    login(client, 'admin', 'admin123')
    html = client.get('/sales/orders').get_data(as_text=True)
    assert re.search(r'<td colspan="9">', html)


@pytest.mark.parametrize('url,expected_columns,builder', [
    # 列数含批量删除勾选列（+1）
    ('/sales/deliveries', 9, _make_delivery),
    ('/purchase/orders', 9, _make_purchase_order),
    ('/purchase/receipts', 9, _make_purchase_receipt),
    ('/quality/inspections', 10, _make_inspection),
    ('/stockops/takings', 8, _make_taking),
    ('/stockops/transfers', 9, _make_transfer),
    ('/warehouse/docs', 12, _make_stock_doc),
    ('/production/orders', 13, _make_work_order),
])
def test_document_lists_render_remark_column(client, url, expected_columns, builder):
    """各业务单据列表均显示备注列，列数对齐且 title 保留全文。"""
    login(client, 'admin', 'admin123')
    db.session.add(builder())
    db.session.commit()

    html = client.get(url).get_data(as_text=True)
    headers = _headers(html)
    assert '备注' in headers, '%s 缺少备注列' % url
    assert len(headers) == expected_columns == _first_row_cell_count(html)
    assert any(MARK in title and MARK in text for title, text in _remark_cells(html)), (
        '%s 未渲染备注内容' % url)
