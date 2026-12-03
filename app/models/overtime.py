"""加班申请模型：OvertimeRequest（单级审批状态机 pending→approved/rejected）。"""
from app import db
from app.models.mixins import ArchiveMixin, SoftDeleteMixin
from app.utils.time_utils import now


class OvertimeRequest(SoftDeleteMixin, ArchiveMixin, db.Model):
    """加班申请：申请人/部门自动带入；部门主管一级审批即终态。

    与 LeaveRequest 平行但独立：批准后时长进入「我的加班」统计，
    并在生成薪资单时可自动带入当月已批准加班小时数。
    """
    __tablename__ = 'overtime_requests'
    __table_args__ = (
        db.Index('ix_overtime_dept_status', 'department_id', 'status'),
        db.Index('ix_overtime_applicant_created', 'applicant_id', 'created_at'),
    )

    STATUS_LABELS = {'pending': '待审批', 'approved': '已批准', 'rejected': '已驳回'}
    TYPE_LABELS = {'工作日': '工作日', '周末': '周末', '法定节假日': '法定节假日'}

    id = db.Column(db.Integer, primary_key=True)
    applicant_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False,
                             comment='申请人')
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True,
                              comment='申请时所属部门（冗余便于过滤）')
    work_date = db.Column(db.Date, nullable=False, comment='加班日期（按开始时间所在日）')
    start_time = db.Column(db.Time, nullable=False, comment='开始时间')
    end_time = db.Column(db.Time, nullable=False, comment='结束时间（≤开始时间视为跨天）')
    hours = db.Column(db.Float, nullable=False, default=0, comment='加班小时数（服务端计算）')
    overtime_type = db.Column(db.String(16), nullable=False, default='工作日',
                              comment='工作日/周末/法定节假日')
    reason = db.Column(db.String(500), nullable=False, default='', comment='加班事由')
    status = db.Column(db.String(16), nullable=False, default='pending',
                       comment='pending/approved/rejected')
    approver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True,
                            comment='审批人，可空')
    approved_at = db.Column(db.DateTime, nullable=True, comment='审批时间，可空')
    approve_comment = db.Column(db.String(500), nullable=False, default='',
                                comment='审批意见')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    applicant = db.relationship('User', foreign_keys=[applicant_id],
                                backref='overtime_requests')
    approver = db.relationship('User', foreign_keys=[approver_id])
    department = db.relationship('Department', foreign_keys=[department_id])

    @property
    def status_label(self) -> str:
        return self.STATUS_LABELS.get(self.status, self.status)

    def __repr__(self) -> str:
        return '<OvertimeRequest u=%s %s %s>' % (
            self.applicant_id, self.work_date, self.status)
