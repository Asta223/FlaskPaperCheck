"""国际化字典模型：中文原文与英/日/韩译文的对照条目。"""
from datetime import datetime

from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now

LANGUAGES = ('zh', 'en', 'ja', 'ko')
LANGUAGE_LABELS = {
    'zh': '中文',
    'en': 'English',
    'ja': '日本語',
    'ko': '한국어',
}


class TranslationEntry(SoftDeleteMixin, db.Model):
    """一条可翻译文案：source 为中文原文，其余为对应语言译文。"""
    __tablename__ = 'translation_entries'
    __table_args__ = (
        db.Index('ix_i18n_source', 'source'),
        db.Index('ix_i18n_category', 'category'),
        db.Index('ix_i18n_active', 'is_active'),
        db.Index('ix_i18n_created', 'created_at'),
        db.Index('ix_i18n_deleted', 'is_deleted'),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    source = db.Column(db.String(255), nullable=False, comment='中文原文，唯一性由应用层校验')
    en = db.Column(db.String(500), nullable=False, server_default='', comment='英文译文')
    ja = db.Column(db.String(500), nullable=False, server_default='', comment='日文译文')
    ko = db.Column(db.String(500), nullable=False, server_default='', comment='韩文译文')
    category = db.Column(db.String(64), nullable=False, server_default='自定义', comment='分类')
    is_active = db.Column(db.Boolean, nullable=False, server_default='1', comment='是否启用')
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    def to_dict(self):
        return {
            'id': self.id, 'source': self.source,
            'en': self.en or '', 'ja': self.ja or '', 'ko': self.ko or '',
            'category': self.category, 'is_active': bool(self.is_active),
        }
