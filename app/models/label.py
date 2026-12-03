# -*- coding: utf-8 -*-
"""标签打印模板模型：按业务对象类型配置展示字段与条码/二维码格式。"""
from app import db
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now


class LabelTemplate(SoftDeleteMixin, db.Model):
    """标签模板；一个业务对象类型可有多个模板，可指定默认模板。"""

    __tablename__ = 'label_templates'

    SOURCE_LABELS = {
        'material': '物料', 'product': '产品',
        'shelf': '货架/库位', 'warehouse': '仓库',
    }
    BARCODE_LABELS = {'code128': '条形码 CODE128', 'qr': '二维码 QR'}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, comment='模板名称')
    source_type = db.Column(db.String(20), nullable=False, comment='物料/产品/货架/仓库')
    barcode_format = db.Column(db.String(16), nullable=False, default='code128',
                               comment='code128 / qr')
    title = db.Column(db.String(80), nullable=False, default='', comment='标签顶部标题')
    field_keys = db.Column(db.Text, nullable=False, default='[]', comment='展示字段 JSON 数组')
    width_mm = db.Column(db.Integer, nullable=False, default=60, comment='标签宽度(mm)')
    height_mm = db.Column(db.Integer, nullable=False, default=40, comment='标签高度(mm)')
    font_size = db.Column(db.Integer, nullable=False, default=11, comment='字号(px)')
    is_default = db.Column(db.Boolean, nullable=False, default=False, comment='该类型默认模板')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    @property
    def source_label(self):
        return self.SOURCE_LABELS.get(self.source_type, self.source_type)

    @property
    def barcode_label(self):
        return self.BARCODE_LABELS.get(self.barcode_format, self.barcode_format)

    def __repr__(self):
        return '<LabelTemplate %s %s>' % (self.name, self.source_type)
