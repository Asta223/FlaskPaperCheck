"""FAQ 知识库条目模型。

每条记录是一条已审核的操作解答，检索服务按 question/keywords/answer 三个字段打分。
软删除字段由 SoftDeleteMixin 提供；时间字段在本模型声明，统一取 now()。
"""
import re

from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now

_KEYWORD_SPLIT_RE = re.compile(r'[、,，]')


class FaqItem(SoftDeleteMixin, db.Model):
    """FAQ 条目：问题、答案、分类、关键词与排序权重。"""

    __tablename__ = 'faq_items'
    __table_args__ = (
        # question 不建索引：utf8mb4 下 String(255)=1020B，超过 MySQL 5.5 单索引 767B 限制
        db.Index('ix_faq_category', 'category'),
        db.Index('ix_faq_active', 'is_active'),
        db.Index('ix_faq_created', 'created_at'),
        db.Index('ix_faq_deleted', 'is_deleted'),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    question = db.Column(db.String(255), nullable=False, comment='用户问题（不建索引，唯一性应用层校验）')
    answer = db.Column(db.Text, nullable=False, comment='纯文本答案，保留换行')
    category = db.Column(db.String(32), nullable=False, default='通用', comment='分类字符串，空值归通用')
    keywords = db.Column(db.String(500), nullable=False, default='', comment='关键词，顿号或逗号分隔')
    sort_weight = db.Column(db.Integer, nullable=False, default=50, comment='排序权重 0~100，只影响排序与热门')
    is_active = db.Column(db.Boolean, nullable=False, default=True, comment='停用条目不进入检索与候选')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now,
                           comment='更新时间，变化后令检索 token 缓存失效')

    def keywords_list(self) -> list:
        """按顿号/逗号拆分关键词，去空白与空项。"""
        return [part.strip() for part in _KEYWORD_SPLIT_RE.split(self.keywords or '')
                if part.strip()]

    def to_dict(self) -> dict:
        """返回基础字段字典；score/matched 由检索服务另外注入。

        答案中的班次占位符在输出时按当前配置渲染，确保知识库与后台设置一致。
        """
        from app.services.faq_answer_render import render_answer
        return {
            'id': self.id,
            'question': self.question,
            'answer': render_answer(self.answer),
            'category': self.category,
            'keywords': self.keywords,
            'sort_weight': self.sort_weight,
            'is_active': self.is_active,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M') if self.created_at else '',
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M') if self.updated_at else '',
        }

    def __repr__(self) -> str:
        return '<FaqItem %s %s>' % (self.id, self.question)
