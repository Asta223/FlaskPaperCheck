"""成本服务：按 BOM 物料成本 + 工序工时人工成本核算工单/产品成本。

口径（docs/ARCHITECTURE-P3.md）：
- 物料单价取该物料"最近一张已确认采购收货明细"的单价；无采购价按 0，标记 missing_price；
- 工单人工工时 = Σ工单步骤 labor_hours（>0 取实际），若无步骤工时则按工艺路线/工序标准工时×数量回退；
- 产品人工工时 = 工序标准工时之和 × 1（单件），数量入参放大；
- 全部金额为服务端计算，保留 2 位；calculate_* 返回 dict，不写库；save_record 落库不 commit。
"""
from app import db
from app.models.cost import CostConfig, CostRecord
from app.models.production import ProcessRoute, Product, WorkOrder, WorkOrderStep
from app.models.purchase import (
    PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem,
)


def _labor_rate() -> float:
    cfg = CostConfig.query.first()
    return float(cfg.labor_rate or 0) if cfg else 0.0


def latest_purchase_price(material_id: int) -> float:
    """物料最近采购单价：按最近确认收货单明细对应的订单明细单价。

    收货明细未存单价快照，故通过 purchase_order_item 关联取价；若无反馈 0。
    """
    row = (db.session.query(PurchaseOrderItem.unit_price)
           .join(PurchaseReceiptItem,
                 PurchaseReceiptItem.purchase_order_item_id == PurchaseOrderItem.id)
           .join(PurchaseReceipt,
                 PurchaseReceipt.id == PurchaseReceiptItem.receipt_id)
           .filter(PurchaseReceiptItem.material_id == material_id,
                   PurchaseReceipt.status == 'confirmed')
           .order_by(PurchaseReceipt.id.desc())
           .first())
    return float(row[0]) if row and row[0] is not None else 0.0


def calculate_work_order_cost(order: WorkOrder) -> dict:
    """核算工单成本，返回结果 dict（不写库）。"""
    product = order.product
    quantity = order.quantity or 1
    material_cost = 0.0
    missing_price = False
    bom_items = product.bom_items if product else []
    for bom in bom_items:
        price = latest_purchase_price(bom.material_id)
        if price <= 0:
            missing_price = True
        material_cost += (bom.quantity or 0) * price * quantity

    # 人工工时：优先步骤实际工时；否则工序标准工时×数量
    steps = [s for s in order.steps if not s.is_deleted]
    labor_hours = sum(float(s.labor_hours or 0) for s in steps)
    if labor_hours <= 0:
        labor_hours = sum(float(s.process.standard_hours or 0)
                          for s in steps if s.process) * quantity
    labor_cost = round(labor_hours * _labor_rate(), 2)
    material_cost = round(material_cost, 2)
    total = round(material_cost + labor_cost, 2)
    return {
        'scope': 'work_order', 'target_id': order.id,
        'target_name': '%s %s' % (order.order_no, order.product_name),
        'quantity': quantity, 'material_cost': material_cost, 'labor_cost': labor_cost,
        'labor_hours': round(labor_hours, 2), 'total_cost': total,
        'unit_cost': round(total / quantity, 2) if quantity > 0 else 0.0,
        'missing_price': missing_price,
    }


def calculate_product_cost(product: Product, quantity: int = 1) -> dict:
    """核算产品单位成本（按 BOM + 工艺路线标准工时），返回结果 dict。"""
    quantity = quantity or 1
    material_cost = 0.0
    missing_price = False
    for bom in product.bom_items:
        price = latest_purchase_price(bom.material_id)
        if price <= 0:
            missing_price = True
        material_cost += (bom.quantity or 0) * price * quantity
    labor_hours = 0.0
    route = ProcessRoute.query.filter_by(product_id=product.id, is_active=True) \
        .order_by(ProcessRoute.id).first()
    if route:
        labor_hours = sum(float(item.process.standard_hours or 0)
                          for item in route.items if item.process) * quantity
    labor_cost = round(labor_hours * _labor_rate(), 2)
    material_cost = round(material_cost, 2)
    total = round(material_cost + labor_cost, 2)
    return {
        'scope': 'product', 'target_id': product.id,
        'target_name': '%s %s' % (product.code, product.name),
        'quantity': quantity, 'material_cost': material_cost, 'labor_cost': labor_cost,
        'labor_hours': round(labor_hours, 2), 'total_cost': total,
        'unit_cost': round(total / quantity, 2) if quantity > 0 else 0.0,
        'missing_price': missing_price,
    }


def save_record(result: dict, operator_id: int = None, remark: str = '') -> CostRecord:
    """把核算结果落库为成本记录（不 commit）。"""
    rec = CostRecord(
        scope=result['scope'], target_id=result['target_id'], target_name=result['target_name'],
        quantity=result['quantity'], material_cost=result['material_cost'],
        labor_cost=result['labor_cost'], total_cost=result['total_cost'],
        unit_cost=result['unit_cost'], missing_price=result.get('missing_price', False),
        remark=remark or ('工时 %.2f 小时' % result.get('labor_hours', 0)),
        calculated_by=operator_id,
    )
    db.session.add(rec)
    return rec
