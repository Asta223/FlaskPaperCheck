"""销售模型：销售订单（客户+产品明细）与发货单（关联订单、确认出库）。

口径：
- 客户名称、产品名称/单位等一律快照，历史单据不随主数据改名变化；
- 金额在服务端按 数量×单价 计算，不信任前端传值；单价用 Numeric(12,2)；
- 发货单确认后调 inventory_service 逐行出库扣减库存并写流水；可分批发货；
- 所有可用户新增的单据支持软删（父类 SoftDeleteMixin）；明细随单据整体物理替换。
"""
from app import db
from app.models.mixins import ArchiveMixin, SoftDeleteMixin
from app.utils.time_utils import now


class SalesOrder(SoftDeleteMixin, ArchiveMixin, db.Model):
    """销售订单：客户 + 产品明细 + 交期 + 状态。"""
    __tablename__ = 'sales_orders'

    STATUS_LABELS = {
        'pending': '待发货', 'partial': '部分发货',
        'shipped': '已发货', 'cancelled': '已取消',
    }

    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(32), unique=True, nullable=False, comment='单号 SO+日期+序号')
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=True,
                            comment='关联客户档案（可空，历史订单保留）')
    customer_name = db.Column(db.String(128), nullable=False, default='', comment='客户名称快照')
    order_date = db.Column(db.Date, nullable=True, comment='下单日期')
    delivery_date = db.Column(db.Date, nullable=True, comment='交货日期')
    status = db.Column(db.String(16), nullable=False, default='pending', comment='状态')
    total_amount = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='订单金额（服务端计算）')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    customer = db.relationship('Customer', foreign_keys=[customer_id])
    creator = db.relationship('User', foreign_keys=[created_by])
    items = db.relationship('SalesOrderItem', backref='order',
                            cascade='all, delete-orphan', lazy='selectin')
    deliveries = db.relationship('DeliveryNote', backref='order', lazy='selectin')

    def refresh_total(self) -> None:
        """按明细重算订单金额（服务端唯一口径）。"""
        self.total_amount = round(sum(
            (i.quantity or 0) * float(i.unit_price or 0) for i in self.items), 2)

    def refresh_status(self) -> None:
        """依据明细发货数量回写状态；已取消为终态不参与。"""
        if self.status == 'cancelled':
            return
        if not self.items:
            self.status = 'pending'
            return
        all_shipped = all((i.shipped_qty or 0) >= (i.quantity or 0) for i in self.items)
        any_shipped = any((i.shipped_qty or 0) > 0 for i in self.items)
        self.status = 'shipped' if all_shipped else ('partial' if any_shipped else 'pending')

    def __repr__(self) -> str:
        return '<SalesOrder %s>' % self.order_no


class SalesOrderItem(SoftDeleteMixin, db.Model):
    """销售订单明细：产品 + 数量 + 单价 + 金额 + 已发数量。"""
    __tablename__ = 'sales_order_items'
    __table_args__ = (
        db.Index('ix_so_item_order', 'order_id'),
        db.Index('ix_so_item_product', 'product_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('sales_orders.id', ondelete='CASCADE'),
                         nullable=False, comment='所属销售订单')
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True,
                           comment='关联产品档案（可空）')
    product_name = db.Column(db.String(128), nullable=False, comment='产品名称快照')
    unit_name = db.Column(db.String(32), nullable=False, default='',
                          comment='订购单位快照（产品档案单位）')
    quantity = db.Column(db.Integer, nullable=False, default=1, comment='订购数量 >0')
    unit_price = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='单价（服务端计算金额）')
    amount = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='金额=数量*单价')
    shipped_qty = db.Column(db.Integer, nullable=False, default=0, comment='累计已发货数量')

    product = db.relationship('Product', foreign_keys=[product_id])

    def __repr__(self) -> str:
        return '<SalesOrderItem %s x%s>' % (self.product_name, self.quantity)


class DeliveryNote(SoftDeleteMixin, db.Model):
    """发货单：关联销售订单，确认后逐行出库。"""
    __tablename__ = 'delivery_notes'

    STATUS_LABELS = {'draft': '草稿', 'confirmed': '已发货'}

    id = db.Column(db.Integer, primary_key=True)
    delivery_no = db.Column(db.String(32), unique=True, nullable=False, comment='单号 DN+日期+序号')
    sales_order_id = db.Column(db.Integer, db.ForeignKey('sales_orders.id'), nullable=True,
                               comment='关联销售订单（可空，独立发货）')
    customer_name = db.Column(db.String(128), nullable=False, default='', comment='客户名称快照')
    warehouse_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'), nullable=False,
                             comment='发货仓库')
    delivery_date = db.Column(db.Date, nullable=True, comment='发货日期')
    status = db.Column(db.String(16), nullable=False, default='draft', comment='状态')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    warehouse = db.relationship('Warehouse', foreign_keys=[warehouse_id])
    creator = db.relationship('User', foreign_keys=[created_by])
    items = db.relationship('DeliveryNoteItem', backref='delivery',
                            cascade='all, delete-orphan', lazy='selectin')

    def __repr__(self) -> str:
        return '<DeliveryNote %s>' % self.delivery_no


class DeliveryNoteItem(SoftDeleteMixin, db.Model):
    """发货明细：关联订单明细（可空），记录出库物料与数量/单位快照。"""
    __tablename__ = 'delivery_note_items'
    __table_args__ = (
        db.Index('ix_dn_item_delivery', 'delivery_id'),
        db.Index('ix_dn_item_order_item', 'sales_order_item_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    delivery_id = db.Column(db.Integer, db.ForeignKey('delivery_notes.id', ondelete='CASCADE'),
                            nullable=False, comment='所属发货单')
    sales_order_item_id = db.Column(db.Integer, db.ForeignKey('sales_order_items.id'), nullable=True,
                                    comment='关联订单明细（可空）')
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True,
                           comment='关联产品档案（可空）')
    product_name = db.Column(db.String(128), nullable=False, comment='产品名称快照')
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=True,
                            comment='出库物料（可空=手动发货）')
    material_name = db.Column(db.String(128), nullable=False, default='', comment='物料名称快照')
    quantity = db.Column(db.Integer, nullable=False, default=0, comment='折算后基本单位数量')
    unit_id = db.Column(db.Integer, db.ForeignKey('units.id'), nullable=True, comment='录入单位（可空）')
    unit_name = db.Column(db.String(32), nullable=False, default='', comment='录入单位名称快照')
    factor = db.Column(db.Float(), nullable=True, comment='换算系数快照')
    input_quantity = db.Column(db.Integer(), nullable=True, comment='用户录入数量')
    # 产品口径本次发货数：按订单明细的产品数量回写 shipped_qty；
    # 独立发货（无订单行）为空，此时仍沿用物料出库数量，兼容历史数据。
    order_quantity = db.Column(db.Integer, nullable=True,
                               comment='按销售订单产品口径的本次发货数量（仅订单行；空则沿用物料数量）')
    stock_doc_id = db.Column(db.Integer, db.ForeignKey('stock_documents.id'), nullable=True,
                             comment='确认发货时生成的出库单（精确关联，冲销/恢复用）')

    product = db.relationship('Product', foreign_keys=[product_id])
    stock_doc = db.relationship('StockDocument', foreign_keys=[stock_doc_id])
    material = db.relationship('Material', foreign_keys=[material_id])
    unit = db.relationship('Unit', foreign_keys=[unit_id])
    order_item = db.relationship('SalesOrderItem', foreign_keys=[sales_order_item_id])

    def __repr__(self) -> str:
        return '<DeliveryNoteItem %s x%s>' % (self.product_name, self.quantity)
