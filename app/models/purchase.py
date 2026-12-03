"""采购模型：采购订单（供应商+物料明细）与收货单（关联订单、确认入库）。

口径：
- 供应商名称、物料名称/单位等一律快照，历史单据不随主数据改名变化；
- 金额服务端计算（数量×单价），单价 Numeric(12,2)；
- 收货单确认后逐行调用 inventory_service.apply_stock_document('in', ...) 入库并写流水；
- 已确认收货单软删时冲销入库（扣回库存），回收站恢复重新入库。
"""
from app import db
from app.models.mixins import ArchiveMixin, SoftDeleteMixin
from app.utils.time_utils import now


class PurchaseOrder(SoftDeleteMixin, ArchiveMixin, db.Model):
    """采购订单。"""
    __tablename__ = 'purchase_orders'

    STATUS_LABELS = {
        'pending': '待收货', 'partial': '部分收货',
        'received': '已收货', 'cancelled': '已取消',
    }

    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(32), unique=True, nullable=False, comment='单号 PO+日期+序号')
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'), nullable=True,
                            comment='关联供应商档案（可空）')
    supplier_name = db.Column(db.String(128), nullable=False, default='', comment='供应商名称快照')
    order_date = db.Column(db.Date, nullable=True, comment='下单日期')
    delivery_date = db.Column(db.Date, nullable=True, comment='预计到货日期')
    status = db.Column(db.String(16), nullable=False, default='pending', comment='状态')
    total_amount = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='订单金额')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    supplier = db.relationship('Supplier', foreign_keys=[supplier_id])
    creator = db.relationship('User', foreign_keys=[created_by])
    items = db.relationship('PurchaseOrderItem', backref='order',
                            cascade='all, delete-orphan', lazy='selectin')
    receipts = db.relationship('PurchaseReceipt', backref='order', lazy='selectin')

    def refresh_total(self) -> None:
        self.total_amount = round(sum(
            (i.quantity or 0) * float(i.unit_price or 0) for i in self.items), 2)

    def refresh_status(self) -> None:
        if self.status == 'cancelled':
            return
        if not self.items:
            self.status = 'pending'
            return
        all_received = all((i.received_qty or 0) >= (i.quantity or 0) for i in self.items)
        any_received = any((i.received_qty or 0) > 0 for i in self.items)
        self.status = 'received' if all_received else ('partial' if any_received else 'pending')

    def __repr__(self) -> str:
        return '<PurchaseOrder %s>' % self.order_no


class PurchaseOrderItem(SoftDeleteMixin, db.Model):
    """采购订单明细：物料 + 数量 + 单价 + 金额 + 已收数量。"""
    __tablename__ = 'purchase_order_items'
    __table_args__ = (
        db.Index('ix_po_item_order', 'order_id'),
        db.Index('ix_po_item_material', 'material_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id', ondelete='CASCADE'),
                         nullable=False, comment='所属采购订单')
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False,
                            comment='采购物料')
    material_name = db.Column(db.String(128), nullable=False, comment='物料名称快照')
    unit_name = db.Column(db.String(32), nullable=False, default='', comment='订购单位快照（物料基本单位）')
    quantity = db.Column(db.Integer, nullable=False, default=1, comment='订购数量 >0')
    unit_price = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='单价')
    amount = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='金额=数量*单价')
    received_qty = db.Column(db.Integer, nullable=False, default=0, comment='累计已收数量')

    material = db.relationship('Material', foreign_keys=[material_id])

    def __repr__(self) -> str:
        return '<PurchaseOrderItem %s x%s>' % (self.material_name, self.quantity)


class PurchaseReceipt(SoftDeleteMixin, db.Model):
    """采购收货单。"""
    __tablename__ = 'purchase_receipts'

    STATUS_LABELS = {'draft': '草稿', 'confirmed': '已收货'}

    id = db.Column(db.Integer, primary_key=True)
    receipt_no = db.Column(db.String(32), unique=True, nullable=False, comment='单号 RN+日期+序号')
    purchase_order_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id'), nullable=True,
                                  comment='关联采购订单（可空）')
    supplier_name = db.Column(db.String(128), nullable=False, default='', comment='供应商快照')
    warehouse_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'), nullable=False,
                             comment='收货仓库')
    receipt_date = db.Column(db.Date, nullable=True, comment='收货日期')
    status = db.Column(db.String(16), nullable=False, default='draft', comment='状态')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    warehouse = db.relationship('Warehouse', foreign_keys=[warehouse_id])
    creator = db.relationship('User', foreign_keys=[created_by])
    items = db.relationship('PurchaseReceiptItem', backref='receipt',
                            cascade='all, delete-orphan', lazy='selectin')

    def __repr__(self) -> str:
        return '<PurchaseReceipt %s>' % self.receipt_no


class PurchaseReceiptItem(SoftDeleteMixin, db.Model):
    """收货明细：关联订单明细（可空），记录入库物料与数量/单位快照。"""
    __tablename__ = 'purchase_receipt_items'
    __table_args__ = (
        db.Index('ix_pr_item_receipt', 'receipt_id'),
        db.Index('ix_pr_item_order_item', 'purchase_order_item_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    receipt_id = db.Column(db.Integer, db.ForeignKey('purchase_receipts.id', ondelete='CASCADE'),
                           nullable=False, comment='所属收货单')
    purchase_order_item_id = db.Column(db.Integer, db.ForeignKey('purchase_order_items.id'),
                                       nullable=True, comment='关联订单明细（可空）')
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False,
                            comment='入库物料')
    material_name = db.Column(db.String(128), nullable=False, comment='物料名称快照')
    quantity = db.Column(db.Integer, nullable=False, default=0, comment='折算后基本单位数量')
    unit_id = db.Column(db.Integer, db.ForeignKey('units.id'), nullable=True, comment='录入单位')
    unit_name = db.Column(db.String(32), nullable=False, default='', comment='录入单位名称快照')
    factor = db.Column(db.Float(), nullable=True, comment='换算系数快照')
    input_quantity = db.Column(db.Integer(), nullable=True, comment='用户录入数量')
    stock_doc_id = db.Column(db.Integer, db.ForeignKey('stock_documents.id'), nullable=True,
                             comment='确认收货时生成的入库单（冲销/恢复用）')

    material = db.relationship('Material', foreign_keys=[material_id])
    unit = db.relationship('Unit', foreign_keys=[unit_id])
    order_item = db.relationship('PurchaseOrderItem', foreign_keys=[purchase_order_item_id])
    stock_doc = db.relationship('StockDocument', foreign_keys=[stock_doc_id])

    def __repr__(self) -> str:
        return '<PurchaseReceiptItem %s x%s>' % (self.material_name, self.quantity)
