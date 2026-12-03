# -*- coding: utf-8 -*-
"""自定义报表定义模型。"""
from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now


class CustomReport(SoftDeleteMixin, db.Model):
    """用户自定义报表：主表 + 关联表 + 展示字段 + 条件 + 排序的声明式定义。

    查询在 report_service 中按白名单构造 SQLAlchemy Core SELECT，
    报表定义里只存表名/字段名，不存任何 SQL 片段，避免注入。
    """

    __tablename__ = 'custom_reports'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, comment='报表名称')
    description = db.Column(db.String(500), nullable=False, default='', comment='用途说明')
    base_table = db.Column(db.String(64), nullable=False, comment='主表名')
    joins_json = db.Column(db.Text, nullable=False, default='[]', comment='关联表配置 JSON')
    fields_json = db.Column(db.Text, nullable=False, default='[]', comment='展示字段配置 JSON')
    filters_json = db.Column(db.Text, nullable=False, default='[]', comment='筛选条件配置 JSON')
    sorts_json = db.Column(db.Text, nullable=False, default='[]', comment='排序配置 JSON')
    max_rows = db.Column(db.Integer, nullable=False, default=1000, comment='单次最多返回行数')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    creator = db.relationship('User', backref='custom_reports')

    def __repr__(self):
        return '<CustomReport %s>' % self.name
