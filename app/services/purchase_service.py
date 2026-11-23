"""采购服务：收货单确认入库 / 软删冲销 / 回收站恢复（同事务、精确关联入库单）。"""
from app import db
from app.services.document_service import next_doc_no
from app.services.inventory_service import (
    apply_stock_document, reverse_stock_document, restore_stock_document,
)
from app.services.log_service import log_operation
from app.models.purchase import PurchaseOrder, PurchaseOrderItem, PurchaseReceipt
from app.models.warehouse import StockDocument


class PurchaseServiceError(ValueError):
    """采购业务非法操作。"""


def create_order_no() -> str:
    return next_doc_no('PO', PurchaseOrder, 'order_no')


def create_receipt_no() -> str:
    return next_doc_no('RN', PurchaseReceipt, 'receipt_no')


def _apply_received(item, delta: int) -> None:
    if item.purchase_order_item_id:
        order_item = db.session.get(PurchaseOrderItem, item.purchase_order_item_id)
        if order_item:
            order_item.received_qty = max(0, (order_item.received_qty or 0) + delta)
    if item.receipt and item.receipt.purchase_order_id:
        order = db.session.get(PurchaseOrder, item.receipt.purchase_order_id)
        if order:
            order.refresh_status()


def confirm_receipt(receipt: PurchaseReceipt, operator_id: int) -> None:
    if receipt.status != 'draft':
        raise PurchaseServiceError('只有草稿状态的收货单可以确认')
    if not receipt.items:
        raise PurchaseServiceError('收货单没有明细，不能确认')
    # 供应商 id：优先取订单的关联档案（快照无法反查），只写入库单
    supplier_id = None
    if receipt.purchase_order_id:
        order = db.session.get(PurchaseOrder, receipt.purchase_order_id)
        if order and order.supplier_id:
            supplier_id = order.supplier_id
    try:
        for item in receipt.items:
            doc = apply_stock_document(
                'in', receipt.warehouse_id, item.material_id, item.quantity,
                handler_id=operator_id, created_by=operator_id,
                supplier_id=supplier_id,
                unit_id=item.unit_id,
                input_quantity=(item.input_quantity if item.input_quantity is not None
                                else item.quantity),
                remark='采购收货 %s（%s）' % (receipt.receipt_no, item.material_name),
            )
            item.stock_doc_id = doc.id
            _apply_received(item, item.quantity or 0)
        receipt.status = 'confirmed'
        log_operation(module='purchase', action='confirm', target_type='purchase_receipt',
                      target_id=receipt.id,
                      summary='确认收货单 %s（%d 行）' % (receipt.receipt_no, len(receipt.items)),
                      operator_id=operator_id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def reverse_receipt(receipt: PurchaseReceipt, operator_id: int) -> None:
    if receipt.status != 'confirmed':
        return
    try:
        for item in receipt.items:
            if item.stock_doc_id:
                doc = db.session.get(StockDocument, item.stock_doc_id)
                if doc:
                    reverse_stock_document(doc, operator_id)
            _apply_received(item, -(item.quantity or 0))
        receipt.status = 'draft'
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def restore_receipt(receipt: PurchaseReceipt, operator_id: int) -> None:
    if receipt.status != 'draft' or not any(i.stock_doc_id for i in receipt.items):
        return
    try:
        for item in receipt.items:
            if item.stock_doc_id:
                doc = db.session.get(StockDocument, item.stock_doc_id)
                if doc:
                    restore_stock_document(doc, operator_id)
            _apply_received(item, item.quantity or 0)
        receipt.status = 'confirmed'
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
