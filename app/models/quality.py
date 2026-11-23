"""独立质检模型：质检单（IQC 来料 / IPQC 制程 / OQC 出货）+ 检验项目明细。

口径（docs/ARCHITECTURE-P3.md §1.3）：
- 质检单独立于工单质量字段存在，可关联采购收货、工单、产品或供应商；
- 来源与被检对象名称存快照，历史不随主数据改名变化；
- 检验明细随主单整体物理替换，不单独进回收站；
- result 由明细自动汇总：任一 fail → fail；全部 pass（且至少一条）→ pass；否则 pending。
"""
from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now


class InspectionOrder(SoftDeleteMixin, db.Model):
    """质检单。"""

    __tablename__ = 'inspection_orders'
    __table_args__ = (
        db.Index('ix_inspection_order_no', 'inspection_no'),
        db.Index('ix_inspection_type_result', 'type', 'result'),
    )

    TYPE_LABELS = {'iqc': '来料检验(IQC)', 'ipqc': '制程检验(IPQC)', 'oqc': '出货检验(OQC)'}
    RESULT_LABELS = {'pending': '待判定', 'pass': '合格', 'fail': '不合格'}
    SOURCE_LABELS = {'purchase': '采购来料', 'production': '生产工单',
                     'product': '成品入库', 'other': '其他'}

    id = db.Column(db.Integer, primary_key=True)
    inspection_no = db.Column(db.String(32), unique=True, nullable=False, comment='质检单号 QC+日期+序号')
    type = db.Column(db.String(8), nullable=False, default='iqc', comment='iqc/ipqc/oqc')
    source_type = db.Column(db.String(16), nullable=False, default='other', comment='来源类别')
    source_name = db.Column(db.String(128), nullable=False, default='', comment='来源单号/名称快照')
    material_id = db.Column(db.Integer, db.ForeignKey('materials.id'), nullable=True, comment='被检物料')
    material_name = db.Column(db.String(128), nullable=False, default='', comment='被检物料名称快照')
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=True, comment='被检产品')
    product_name = db.Column(db.String(128), nullable=False, default='', comment='被检产品名称快照')
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True, comment='关联工单')
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'), nullable=True, comment='关联供应商')
    inspection_date = db.Column(db.Date, nullable=False, comment='检验日期')
    result = db.Column(db.String(10), nullable=False, default='pending', comment='pending/pass/fail')
    inspector_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, comment='检验员')
    defect_reason_id = db.Column(db.Integer, db.ForeignKey('defect_reasons.id'), nullable=True,
                                 comment='不良原因（不合格时必填）')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    items = db.relationship('InspectionItem', backref='inspection',
                            cascade='all, delete-orphan', passive_deletes=True)
    material = db.relationship('Material', foreign_keys=[material_id])
    product = db.relationship('Product', foreign_keys=[product_id])
    work_order = db.relationship('WorkOrder', foreign_keys=[work_order_id])
    supplier = db.relationship('Supplier', foreign_keys=[supplier_id])
    inspector = db.relationship('User', foreign_keys=[inspector_id])
    creator = db.relationship('User', foreign_keys=[created_by])
    defect_reason = db.relationship('DefectReason', foreign_keys=[defect_reason_id])

    def refresh_result(self) -> str:
        """按检验明细重算判定结果（不 commit）。"""
        results = [(i.result or '').strip() for i in self.items]
        if results and all(r == 'pass' for r in results):
            self.result = 'pass'
        elif any(r == 'fail' for r in results):
            self.result = 'fail'
        else:
            self.result = 'pending'
        return self.result

    def object_name(self) -> str:
        """列表展示用的被检对象名称（优先物料，其次产品）。"""
        return self.material_name or self.product_name or self.source_name or '#%s' % self.id

    def __repr__(self) -> str:
        return '<InspectionOrder %s>' % self.inspection_no


class InspectionItem(db.Model):
    """检验项目明细：随主单物理替换，不软删、不进回收站。"""

    __tablename__ = 'inspection_items'

    id = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspection_orders.id',
                                                       ondelete='CASCADE'), nullable=False,
                              comment='所属质检单')
    item_name = db.Column(db.String(128), nullable=False, comment='检验项目')
    standard = db.Column(db.String(255), nullable=False, default='', comment='检验标准')
    measured = db.Column(db.String(255), nullable=False, default='', comment='实测值/描述')
    result = db.Column(db.String(8), nullable=False, default='pending', comment='pass/fail')
    remark = db.Column(db.String(255), nullable=False, default='', comment='备注')

    def __repr__(self) -> str:
        return '<InspectionItem %s>' % self.item_name
