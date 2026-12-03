# -*- coding: utf-8 -*-
"""标签打印服务：业务对象取数、条码/二维码 SVG 生成与标签模板解析。"""
import hashlib
import io
import json
import re

from app import db
from app.models.label import LabelTemplate
from app.models.material import Material
from app.models.production import Product
from app.models.warehouse import Warehouse

# 各业务对象可展示字段（字段名, 中文标签）
SOURCE_FIELDS = {
    'material': [('code', '物料编码'), ('name', '物料名称'), ('spec', '规格'),
                 ('unit', '单位'), ('storage_location', '库位')],
    'product': [('code', '产品编号'), ('name', '产品名称'), ('spec', '规格'),
                ('unit', '单位')],
    'shelf': [('location', '货架/库位')],
    'warehouse': [('name', '仓库名称'), ('location', '仓库位置')],
}
# 默认写入条码/二维码的值
BARCODE_FIELD = {
    'material': 'code', 'product': 'code', 'shelf': 'location', 'warehouse': 'name',
}


def source_choices():
    """可选业务对象类型。"""
    return [(key, LabelTemplate.SOURCE_LABELS[key]) for key in SOURCE_FIELDS]


def field_choices(source_type):
    """指定业务对象的可选展示字段。"""
    return SOURCE_FIELDS.get(source_type, [])


def source_records(source_type):
    """返回 [{id, label, fields, barcode_value}]，供选择页与打印页共用。"""
    if source_type == 'material':
        rows = Material.query.order_by(Material.code).all()
        pairs = [(str(row.id), row.code, {
            'code': row.code, 'name': row.name, 'spec': row.spec,
            'unit': row.unit, 'storage_location': row.storage_location,
        }) for row in rows]
    elif source_type == 'product':
        rows = Product.query.order_by(Product.code).all()
        pairs = [(str(row.id), row.code, {
            'code': row.code, 'name': row.name, 'spec': row.spec, 'unit': row.unit,
        }) for row in rows]
    elif source_type == 'warehouse':
        rows = Warehouse.query.order_by(Warehouse.name).all()
        pairs = [(str(row.id), row.name, {
            'name': row.name, 'location': row.location,
        }) for row in rows]
    elif source_type == 'shelf':
        values = [row[0] for row in
                  db.session.query(Material.storage_location)
                  .filter(Material.storage_location.isnot(None),
                          Material.storage_location != '')
                  .distinct().order_by(Material.storage_location).all()]
        pairs = [(hashlib.md5(value.encode('utf-8')).hexdigest()[:12], value,
                  {'location': value}) for value in values]
    else:
        return []
    return [{'id': key, 'label': label, 'fields': fields,
             'barcode_value': str(fields.get(BARCODE_FIELD.get(source_type, ''), label))}
            for key, label, fields in pairs]


def find_records(source_type, ids):
    """按 id 过滤并选择记录，保持给定顺序。"""
    wanted = list(ids or [])
    all_records = source_records(source_type)
    index = {record['id']: record for record in all_records}
    return [index[key] for key in wanted if key in index]


def default_template(source_type):
    """取该业务类型默认模板；没有默认则取最近创建的一个。"""
    query = LabelTemplate.query.filter_by(source_type=source_type)
    found = query.filter_by(is_default=True).order_by(LabelTemplate.id.desc()).first()
    if found:
        return found
    return query.order_by(LabelTemplate.id.desc()).first()


def field_keys(template):
    """解析模板字段配置，过滤掉该业务类型不支持的字段。"""
    try:
        data = json.loads(template.field_keys or '[]')
    except (TypeError, ValueError):
        data = []
    allowed = {key for key, _ in field_choices(template.source_type)}
    return [key for key in data if key in allowed]


def barcode_svg(value: str, fmt: str) -> str:
    """生成可内联到 HTML 的纯 SVG（无 XML 声明与 DOCTYPE）。"""
    value = str(value or '')
    if fmt == 'qr':
        import segno
        qr = segno.make(value, error='m')
        stream = io.BytesIO()
        qr.save(stream, kind='svg', scale=4, border=2, xmldecl=False)
        return stream.getvalue().decode('utf-8')
    from barcode import Code128
    from barcode.writer import SVGWriter
    stream = io.BytesIO()
    Code128(value or 'EMPTY', writer=SVGWriter()).write(stream, options={
        'module_height': 12.0, 'quiet_zone': 2.0, 'font_size': 9,
        'text_distance': 2.0, 'write_text': True,
    })
    text = stream.getvalue().decode('utf-8')
    text = re.sub(r'<\?xml[^>]*\?>', '', text, flags=re.S)
    text = re.sub(r'<!DOCTYPE[^>]*>', '', text, flags=re.S)
    return text.strip()
