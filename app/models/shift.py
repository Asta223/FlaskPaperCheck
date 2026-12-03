"""班次档案：可自定义白班/夜班/中班，员工按所属班次打卡与排产。"""
import json

from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now


class Shift(SoftDeleteMixin, db.Model):
    """班次主数据：上下班时间、宽限分钟、休息时段、是否跨天。

    休息时段存 JSON 文本 [{"start":"12:00","end":"13:00"}]，跨天由 start/end 比较推断。
    """
    __tablename__ = 'shifts'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(32), nullable=False, comment='班次名称，如白班')
    code = db.Column(db.String(32), nullable=False, comment='班次编码，如 day/night')
    start_time = db.Column(db.String(5), nullable=False, default='09:00', comment='上班 HH:MM')
    end_time = db.Column(db.String(5), nullable=False, default='18:00', comment='下班 HH:MM')
    late_grace_min = db.Column(db.Integer, nullable=False, default=15, comment='迟到宽限分钟')
    early_grace_min = db.Column(db.Integer, nullable=False, default=15, comment='早退宽限分钟')
    rest_ranges = db.Column(db.Text, nullable=False, default='[]', comment='休息时段 JSON')
    is_cross_day = db.Column(db.Boolean, nullable=False, default=False, comment='是否跨天（下班≤上班）')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now, comment='更新时间')

    def rest_list(self) -> list:
        """解析休息时段 JSON，非法内容返回空列表。"""
        try:
            value = json.loads(self.rest_ranges or '[]')
            return value if isinstance(value, list) else []
        except (ValueError, TypeError):
            return []

    def to_dict(self) -> dict:
        return {
            'id': self.id, 'name': self.name, 'code': self.code,
            'start_time': self.start_time, 'end_time': self.end_time,
            'late_grace_min': self.late_grace_min, 'early_grace_min': self.early_grace_min,
            'rest_ranges': self.rest_list(), 'is_cross_day': bool(self.is_cross_day),
        }

    def __repr__(self) -> str:
        return '<Shift %s %s-%s>' % (self.code, self.start_time, self.end_time)
