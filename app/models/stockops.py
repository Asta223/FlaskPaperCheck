"""仓储作业模型：库存盘点单 + 仓库间调拨单。

口径（docs/ARCHITECTURE-P3.md §1.3/§1.4）：
- 盘点单按仓库记录账面数/实盘数/差异数，确认后按差异调整库存并写流水；
- 调拨单在一个仓库扣减、另一个仓库增加，确认时同事务完成并各写一条流水；
- 两种单据均可软删，已确认单据删除时反向冲销、回收站恢复时重新入账；
- 名称与单位信息存快照，历史不随主数据改名变化。
"""
from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now


class Stocktaking(SoftDeleteMixin, db.Model):
    """库存盘点单。"""

    __tablename__ = 'stocktakings'
    __table_args__ = (
        db.Index('ix_stocktaking_no', 'taking_no'),
    )

    STATUS_LABELS = {'draft': '待确认', 'confirmed': '已确认'}

    id = db.Column(db.Integer, primary_key=True)
    taking_no = db.Column(db.String(32), unique=True, nullable=False, comment='盘点单号 TK+日期+序号')
    warehouse_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'), nullable=False,
                             comment='盘点仓库')
    taking_date = db.Column(db.Date, nullable=False, comment='盘点日期')
    status = db.Column(db.String(10), nullable=False, default='draft', comment='draft/confirmed')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    items = db.relationship('StocktakingItem', backref='taking',
                            cascade='all, delete-orphan', passive_deletes=True)
    warehouse = db.relationship('Warehouse', foreign_keys=[warehouse_id])
    creator = db.relationship('User', foreign_keys=[created_by])

    @property
    def total_diff_qty(self) -> int:
        """差异合计（实盘 - 账面），用于列表快速识别盘盈/盘亏。"""
        return sum((item.diff_qty or 0) for item in self.items)

    def __repr__(self) -> str:
        return '<Stocktaking %s>' % self.taking_no


class StocktakingItem(db.Model):
    """盘点明细：账面数量由服务端从库存读取，不信任前端传值。"""

    __tablename__ = 'stocktaking_items'

    id = db.Column(db.Integer, primary_key=True)
    taking_id = db.Column(db.Integer, db.ForeignKey('stocktakings.id',
                                                   ondelete='CASCADE'), nullable=False,
                          comment='所属盘点单')
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False,
                            comment='物料')
    material_name = db.Column(db.String(128), nullable=False, default='', comment='物料名称快照')
    book_qty = db.Column(db.Integer, nullable=False, default=0, comment='账面数量')
    actual_qty = db.Column(db.Integer, nullable=False, default=0, comment='实盘数量 >=0')
    diff_qty = db.Column(db.Integer, nullable=False, default=0, comment='差异 = 实盘 - 账面')

    material = db.relationship('Material', foreign_keys=[material_id])

    def refresh_diff(self) -> int:
        self.diff_qty = (self.actual_qty or 0) - (self.book_qty or 0)
        return self.diff_qty

    def __repr__(self) -> str:
        return '<StocktakingItem %s book=%s actual=%s>' % (
            self.material_name, self.book_qty, self.actual_qty)


class StockTransfer(SoftDeleteMixin, db.Model):
    """仓库间调拨单。"""

    __tablename__ = 'stock_transfers'
    __table_args__ = (
        db.Index('ix_stock_transfer_no', 'transfer_no'),
    )

    STATUS_LABELS = {'draft': '待确认', 'confirmed': '已确认'}

    id = db.Column(db.Integer, primary_key=True)
    transfer_no = db.Column(db.String(32), unique=True, nullable=False, comment='调拨单号 TR+日期+序号')
    from_wh_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'), nullable=False,
                           comment='调出仓库')
    to_wh_id = db.Column(db.Integer, db.ForeignKey('warehouses.id'), nullable=False,
                         comment='调入仓库')
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=False,
                            comment='物料')
    material_name = db.Column(db.String(128), nullable=False, default='', comment='物料名称快照')
    quantity = db.Column(db.Integer, nullable=False, comment='基本单位数量（服务端折算）')
    unit_id = db.Column(db.Integer, db.ForeignKey('units.id'), nullable=True, comment='录入单位')
    unit_name = db.Column(db.String(32), nullable=False, default='', comment='录入单位名称快照')
    factor = db.Column(db.Float(), nullable=True, comment='换算系数快照')
    input_quantity = db.Column(db.Integer(), nullable=True, comment='用户录入数量')
    transfer_date = db.Column(db.Date, nullable=False, comment='调拨日期')
    status = db.Column(db.String(10), nullable=False, default='draft', comment='draft/confirmed')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    from_warehouse = db.relationship('Warehouse', foreign_keys=[from_wh_id])
    to_warehouse = db.relationship('Warehouse', foreign_keys=[to_wh_id])
    material = db.relationship('Material', foreign_keys=[material_id])
    unit = db.relationship('Unit', foreign_keys=[unit_id])
    creator = db.relationship('User', foreign_keys=[created_by])

    def __repr__(self) -> str:
        return '<StockTransfer %s>' % self.transfer_no
