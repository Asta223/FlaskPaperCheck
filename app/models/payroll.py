"""薪资模型：员工月薪档案 + 月度薪资单。

口径：
- 薪资档案：员工基本月薪 + 小时工资率（加班用），一人一条；
- 月度薪资单：按 (user_id, period) 唯一，由考勤/请假数据 + 手工录入的加班/补贴/扣款计算；
- 不做个税/社保自动计算，实发由录入人核对确认（页面标注人工确认）；
- 薪资记录软删后不出现在列表，可在回收站恢复。
"""
from app import db
from app.models.mixins import ArchiveMixin, SoftDeleteMixin
from app.utils.time_utils import now


class SalaryProfile(SoftDeleteMixin, db.Model):
    """员工薪资档案：月薪 + 小时工资率。"""
    __tablename__ = 'salary_profiles'
    __table_args__ = (
        db.Index('ix_salary_profile_user', 'user_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False,
                        comment='关联员工')
    monthly_base = db.Column(db.Numeric(12, 2), nullable=False, default=0,
                             comment='月基本工资（元）')
    hourly_rate = db.Column(db.Numeric(10, 2), nullable=False, default=0,
                            comment='小时工资率（元/小时，加班费用）')
    remark = db.Column(db.String(255), nullable=False, default='', comment='备注')
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, comment='更新人')
    updated_at = db.Column(db.DateTime, nullable=True, comment='更新时间')

    user = db.relationship('User', foreign_keys=[user_id])
    updater = db.relationship('User', foreign_keys=[updated_by])

    def __repr__(self) -> str:
        return '<SalaryProfile u=%s base=%s>' % (self.user_id, self.monthly_base)


class SalaryRecord(SoftDeleteMixin, ArchiveMixin, db.Model):
    """月度薪资单：一人一月一条。"""
    __tablename__ = 'salary_records'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'period', name='uq_salary_user_period'),
        db.Index('ix_salary_record_period', 'period'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, comment='员工')
    period = db.Column(db.String(7), nullable=False, comment='薪资月份 YYYY-MM')
    attendance_days = db.Column(db.Float, nullable=False, default=0, comment='出勤天数（来自考勤）')
    leave_days = db.Column(db.Float, nullable=False, default=0, comment='请假天数（来自已批准请假）')
    workdays = db.Column(db.Integer, nullable=False, default=0, comment='当月应出勤工作日')
    base_salary = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='基本工资')
    overtime_hours = db.Column(db.Float, nullable=False, default=0, comment='加班小时数（手工）')
    overtime_pay = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='加班费（自动算）')
    allowance = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='补贴（手工）')
    deduction = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='其他扣款（手工）')
    gross_pay = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='应发合计')
    net_pay = db.Column(db.Numeric(12, 2), nullable=False, default=0, comment='实发（人工确认口径）')
    remark = db.Column(db.String(500), nullable=False, default='', comment='备注')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, comment='创建人')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    user = db.relationship('User', foreign_keys=[user_id])
    creator = db.relationship('User', foreign_keys=[created_by])

    def __repr__(self) -> str:
        return '<SalaryRecord u=%s %s>' % (self.user_id, self.period)
