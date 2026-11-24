"""销售服务：发货单确认出库 / 软删冲销 / 回收站恢复（同事务、精确关联出库单）。

口径：
- 仅草稿单可确认；确认后逐行调用 inventory_service.apply_stock_document('out', ...)，
  把生成的出库单 id 记入明细 stock_doc_id，冲销/恢复据此精确定位；
- 任一行库存不足或参数非法 → 整体回滚（出库+累计发货数+状态回写全不留痕）；
- 已确认单据软删 → 逐行冲销出库单 + 回退累计发货数/订单状态；
- 回收站恢复已确认单据 → 逐行重新出库 + 恢复累计发货数/状态。
"""
from app import db
from app.services.document_service import next_doc_no
from app.services.inventory_service import (
    apply_stock_document, reverse_stock_document, restore_stock_document,
)
from app.services.log_service import log_operation
from app.models.sales import DeliveryNote, SalesOrder, SalesOrderItem
from app.models.warehouse import StockDocument


class SalesServiceError(ValueError):
    """销售业务非法操作。"""


def create_delivery_no() -> str:
    return next_doc_no('DN', DeliveryNote, 'delivery_no')


def create_order_no() -> str:
    return next_doc_no('SO', SalesOrder, 'order_no')


def _apply_shipped(item, delta: int) -> None:
    """按明细关联回写订单累计发货数，并刷新订单状态。

    订单行以「产品口径本次发货数」为准（库存扣的是物料数，两者常不相等）；
    历史/独立发货明细该字段为空，沿用原物料数量口径。
    delta 为带符号变化量（确认 +N、冲销 -N），此处统一按绝对值取产品口径。
    """
    if item.sales_order_item_id:
        order_item = db.session.get(SalesOrderItem, item.sales_order_item_id)
        if order_item:
            product_delta = (item.order_quantity if item.order_quantity is not None
                             else abs(delta))
            signed_delta = product_delta if delta >= 0 else -product_delta
            order_item.shipped_qty = max(0, (order_item.shipped_qty or 0) + signed_delta)
    if item.delivery and item.delivery.sales_order_id:
        order = db.session.get(SalesOrder, item.delivery.sales_order_id)
        if order:
            order.refresh_status()


def confirm_delivery(delivery: DeliveryNote, operator_id: int) -> None:
    """确认发货单：逐行出库 + 回写累计发货数/订单状态（同事务）。"""
    if delivery.status != 'draft':
        raise SalesServiceError('只有草稿状态的发货单可以确认')
    if not delivery.items:
        raise SalesServiceError('发货单没有明细，不能确认')

    try:
        for item in delivery.items:
            if item.material_id is None:
                raise SalesServiceError('发货明细缺少出库物料')
            doc = apply_stock_document(
                'out', delivery.warehouse_id, item.material_id, item.quantity,
                handler_id=operator_id, created_by=operator_id,
                unit_id=item.unit_id,
                input_quantity=(item.input_quantity if item.input_quantity is not None
                                else item.quantity),
                remark='销售发货 %s（%s）' % (delivery.delivery_no, item.product_name),
            )
            item.stock_doc_id = doc.id
            _apply_shipped(item, item.quantity or 0)
        delivery.status = 'confirmed'
        log_operation(module='sales', action='confirm', target_type='delivery_note',
                      target_id=delivery.id,
                      summary='确认发货单 %s（%d 行）' % (delivery.delivery_no, len(delivery.items)),
                      operator_id=operator_id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def reverse_delivery(delivery: DeliveryNote, operator_id: int) -> None:
    """软删已确认发货单：逐行冲销出库单 + 回退累计发货数/状态（同事务）。"""
    if delivery.status != 'confirmed':
        return
    try:
        for item in delivery.items:
            if item.stock_doc_id:
                doc = db.session.get(StockDocument, item.stock_doc_id)
                if doc:
                    reverse_stock_document(doc, operator_id)
            _apply_shipped(item, -(item.quantity or 0))
        delivery.status = 'draft'  # 软删后回到草稿；回收站恢复时由 restore_delivery 重出入库再置 confirmed
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def restore_delivery(delivery: DeliveryNote, operator_id: int) -> None:
    """回收站恢复已确认（软删后 status=draft）发货单：重新出库 + 恢复计数。"""
    if delivery.status != 'draft' or not any(i.stock_doc_id for i in delivery.items):
        return
    try:
        for item in delivery.items:
            if item.stock_doc_id:
                doc = db.session.get(StockDocument, item.stock_doc_id)
                if doc:
                    restore_stock_document(doc, operator_id)
            _apply_shipped(item, item.quantity or 0)
        delivery.status = 'confirmed'
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
