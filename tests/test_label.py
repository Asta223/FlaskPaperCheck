# -*- coding: utf-8 -*-
"""标签打印专项测试：条码/二维码生成、模板维护与打印页。"""
import json

from app import db
from app.models.label import LabelTemplate
from app.services import label_service
from conftest import get_csrf, login


def test_barcode_and_qr_svg(app):
    with app.app_context():
        bar = label_service.barcode_svg('M0001', 'code128')
        qr = label_service.barcode_svg('M0001', 'qr')
        assert bar.lstrip().startswith('<svg')
        assert '<svg' in qr
        assert '<?xml' not in bar and '<!DOCTYPE' not in bar
        assert 'M0001' in bar  # 条码下方文字


def test_source_records_material_and_shelf(app_ctx):
    materials = label_service.source_records('material')
    assert any(item['barcode_value'] == 'M0001' for item in materials)
    shelves = label_service.source_records('shelf')
    assert shelves
    assert all(item['fields']['location'] for item in shelves)


def test_template_crud_and_print(app_ctx, client):
    login(client, 'staff1', '123456')
    assert client.get('/label/').status_code == 403
    login(client, 'admin', 'admin123')
    assert client.get('/label/').status_code == 200

    token = get_csrf(client, '/label/template/new')
    resp = client.post('/label/template/new', data={
        'csrf_token': token, 'name': '物料标签', 'source_type': 'material',
        'barcode_format': 'qr', 'title': '原材料',
        'field_keys': ['code', 'name'], 'width_mm': '60', 'height_mm': '40',
        'font_size': '11', 'is_default': 'y',
    }, follow_redirects=True)
    assert resp.status_code == 200
    template = LabelTemplate.query.filter_by(name='物料标签').first()
    assert template is not None
    assert json.loads(template.field_keys) == ['code', 'name']

    select = client.get('/label/print?source_type=material')
    text = select.get_data(as_text=True)
    assert 'M0001' in text
    assert '物料标签' in text

    token = get_csrf(client, '/label/print?source_type=material')
    first = label_service.source_records('material')[0]
    printed = client.post('/label/print', data={
        'csrf_token': token, 'source_type': 'material',
        'template_id': str(template.id), 'ids': [first['id']],
    })
    assert printed.status_code == 200
    body = printed.get_data(as_text=True)
    assert '<svg' in body
    assert first['barcode_value'] in body

    edit = client.get('/label/template/%d/edit' % template.id)
    assert '物料标签' in edit.get_data(as_text=True)
    token = get_csrf(client, '/label/template/%d/edit' % template.id)
    client.post('/label/template/%d/edit' % template.id, data={
        'csrf_token': token, 'name': '物料标签2', 'source_type': 'material',
        'barcode_format': 'code128', 'title': '', 'field_keys': ['code'],
        'width_mm': '50', 'height_mm': '30', 'font_size': '10',
    })
    assert db.session.get(LabelTemplate, template.id).name == '物料标签2'

    token = get_csrf(client, '/label/')
    client.post('/label/template/%d/delete' % template.id, data={'csrf_token': token})
    assert db.session.get(LabelTemplate, template.id).is_deleted is True
