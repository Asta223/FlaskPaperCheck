"""成本模型：成本参数（人工费率）与成本记录（按工单/产品）。

口径（docs/ARCHITECTURE-P3.md）：
- 物料成本 = Σ(BOM 单件用量 × 该物料最近采购单件价) × 数量；无采购价按 0 计并在页面标注；
- 人工成本 = Σ(工序工时) × 人工费率（元/小时）；工时优先取工单步骤实际 labor_hours，无则取工序标准工时×数量；
- 总成本 = 物料成本 + 人工成本；单位成本 = 总成本 / 数量（数量<=0 时为 0）；
- 成本记录是某时刻快照，参数/采购价/BOM 后续变化不影响历史记录；只重算生成新记录。
"""
from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now


class CostConfig(db.Model):
    """成本参数（单行配置）：人工费率。"""
    __tablename__ = 'cost_configs'

    id = db.Column(db.Integer, primary_key=True)
    labor_rate = db.Column(db.Numeric(10, 2), nullable=False, default=0,
                           comment='人工费率（元/小时）')
    remark = db.Column(db.String(255), nullable=False, default='', comment='备注')
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, comment='更新人')
    updated_at = db.Column(db.DateTime, nullable=True, comment='更新时间')

    updater = db.relationship('User', foreign_keys=[updated_by])

    @classmethod
    def get_or_create(cls):
        row = cls.query.first()
        if row is None:
            row = cls(labor_rate=0)
            db.session.add(row)
            db.session.flush()
        return row

    def __repr__(self) -> str:
        return '<CostConfig labor_rate=%s>' % self.labor_rate


class CostRecord(SoftDeleteMixin, db.Model):
    """成本记录：工单/产品的成本快照。"""
    __tablename__ = 'cost_records'
    __table_args__ = (
        db.Index('ix_cost_record_target', 'scope', 'target_id'),
    )

    SCOPE_LABELS = {'work_order': '生产工单', 'product': '产品'}

    id = db.Column(db.Integer, primary_key=True)
    scope = db.Column(db.String(16), nullable=False, comment='work_order/product')
    target_id = db.Column(db.Integer, nullable=False, comment='目标对象 id')
    target_name = db.Column(db.String(128), nullable=False, comment='目标名称快照')
    quantity = db.Column(db.Integer, nullable=False, default=1, comment='核算数量')
    material_cost = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='物料成本')
    labor_cost = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='人工成本')
    total_cost = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='总成本')
    unit_cost = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='单位成本')
    missing_price = db.Column(db.Boolean, nullable=False, default=False,
                              comment='是否存在缺采购价的物料（页面提示）')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    calculated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, comment='核算人')
    calculated_at = db.Column(db.DateTime, nullable=False, default=now, comment='核算时间')

    calculator = db.relationship('User', foreign_keys=[calculated_by])

    def __repr__(self) -> str:
        return '<CostRecord %s#%s>' % (self.scope, self.target_id)
