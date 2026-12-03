"""考勤班次配置：全系统单例，管理员在后台维护上下班时间与宽限分钟。"""
from app import db
from app.utils.time_utils import now


class AttendanceConfig(db.Model):
    """单例班次参数（固定 id=1），覆盖 config.py 中的默认值。"""

    __tablename__ = 'attendance_configs'

    id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    shift_start = db.Column(db.String(5), nullable=False, default='09:00',
                            comment='标准上班时间 HH:MM')
    shift_end = db.Column(db.String(5), nullable=False, default='18:00',
                          comment='标准下班时间 HH:MM')
    late_grace_min = db.Column(db.Integer, nullable=False, default=15,
                               comment='签到宽限分钟，晚于上班时间加宽限记迟到')
    early_grace_min = db.Column(db.Integer, nullable=False, default=15,
                                comment='签退宽限分钟，早于下班时间减宽限记早退')
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now,
                           comment='最后修改时间')

    def to_dict(self) -> dict:
        """返回可序列化的配置值。"""
        return {
            'id': self.id,
            'shift_start': self.shift_start,
            'shift_end': self.shift_end,
            'late_grace_min': self.late_grace_min,
            'early_grace_min': self.early_grace_min,
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M') if self.updated_at else '',
        }

    def __repr__(self) -> str:
        return '<AttendanceConfig %s-%s>' % (self.shift_start, self.shift_end)
