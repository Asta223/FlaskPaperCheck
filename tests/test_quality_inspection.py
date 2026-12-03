# -*- coding: utf-8 -*-
"""独立质检：IQC/IPQC/OQC 单据 CRUD、明细判定汇总、不合格原因与权限。"""
import re
from datetime import date

from conftest import get_csrf, login

from app import db
from app.models.material import Material
from app.models.production import DefectReason, Product
from app.models.quality import InspectionItem, InspectionOrder


def _reason():
    reason = DefectReason(code='DR-QA01', name='尺寸超差', category='来料')
    db.session.add(reason)
    db.session.flush()
    return reason


def _payload(**overrides):
    data = {
        'type': 'iqc', 'source_type': 'purchase', 'source_name': 'RN202601010001',
        'material_id': str(Material.query.first().id), 'product_id': '0',
        'work_order_id': '0', 'supplier_id': '0',
        'inspection_date': '2026-11-23', 'inspector_id': '0', 'defect_reason_id': '0',
        'remark': '抽检 5 件',
        'item_names': ['外观', '尺寸'],
        'item_standards': ['无划痕', '10±0.5cm'],
        'item_measured': ['正常', '10.2cm'],
        'item_results': ['pass', 'pass'],
        'item_remarks': ['', ''],
    }
    data.update(overrides)
    return data


def _select_tag(html, field_id):
    match = re.search(r'<select[^>]*id="%s"[^>]*>' % re.escape(field_id), html)
    assert match, '未找到下拉控件: %s' % field_id
    return match.group(0)


def test_quality_pages_and_menu(client):
    login(client, 'admin', 'admin123')
    assert client.get('/quality/inspections').status_code == 200
    assert client.get('/quality/inspections/new').status_code == 200
    assert '质量管理' in client.get('/').get_data(as_text=True)
    assert '质检单' in client.get('/').get_data(as_text=True)


def test_new_inspection_form_has_object_exclusivity(client):
    login(client, 'admin', 'admin123')
    html = client.get('/quality/inspections/new').get_data(as_text=True)
    assert 'id="inspectionObjectExclusivity"' in html
    assert 'syncInspectionObject' in html
    assert 'disabled' not in _select_tag(html, 'material_id')
    assert 'disabled' not in _select_tag(html, 'product_id')


def test_edit_inspection_form_disables_unselected_counterpart(app_ctx, client):
    with app_ctx.app_context():
        product = Product.query.first()
        material = Material.query.first()
        product_order = InspectionOrder(
            inspection_no='QC202612030001', type='oqc', source_type='product',
            source_name='成品抽检', product_id=product.id, product_name=product.name,
            inspection_date=date(2026, 12, 3), result='pending', created_by=1,
        )
        material_order = InspectionOrder(
            inspection_no='QC202612030002', type='iqc', source_type='purchase',
            source_name='来料抽检', material_id=material.id, material_name=material.name,
            inspection_date=date(2026, 12, 3), result='pending', created_by=1,
        )
        db.session.add_all([product_order, material_order])
        db.session.commit()

        login(client, 'admin', 'admin123')
        product_html = client.get('/quality/inspections/%d/edit' % product_order.id).get_data(as_text=True)
        assert 'disabled' in _select_tag(product_html, 'material_id')
        assert 'disabled' not in _select_tag(product_html, 'product_id')

        material_html = client.get('/quality/inspections/%d/edit' % material_order.id).get_data(as_text=True)
        assert 'disabled' not in _select_tag(material_html, 'material_id')
        assert 'disabled' in _select_tag(material_html, 'product_id')


def test_quality_rejects_both_material_and_product(app_ctx, client):
    with app_ctx.app_context():
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/quality/inspections/new')
        data = _payload(csrf_token=token, product_id=str(Product.query.first().id))
        resp = client.post('/quality/inspections/new', data=data, follow_redirects=True)
        html = resp.get_data(as_text=True)
        assert '被检物料与被检产品只能选择其一' in html
        assert InspectionOrder.query.count() == 0
        # 同时提交两个值时保留两个控件可编辑，方便用户改回其中一个
        assert 'disabled' not in _select_tag(html, 'material_id')
        assert 'disabled' not in _select_tag(html, 'product_id')


def test_create_inspection_and_pass_result(app_ctx, client):
    with app_ctx.app_context():
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/quality/inspections/new')
        data = _payload(csrf_token=token)
        resp = client.post('/quality/inspections/new', data=data, follow_redirects=True)
        assert resp.status_code == 200
        order = InspectionOrder.query.filter_by(source_name='RN202601010001').first()
        assert order is not None
        assert order.type == 'iqc'
        assert order.result == 'pass'
        assert len(order.items) == 2
        assert order.material_name == Material.query.first().name
        assert '已创建' in resp.get_data(as_text=True)


def test_fail_requires_defect_reason(app_ctx, client):
    with app_ctx.app_context():
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/quality/inspections/new')
        data = _payload(csrf_token=token, item_results=['pass', 'fail'],
                        item_measured=['正常', '11.2cm'])
        resp = client.post('/quality/inspections/new', data=data, follow_redirects=True)
        assert resp.status_code == 200
        assert '必须选择不良原因' in resp.get_data(as_text=True)
        assert InspectionOrder.query.count() == 0

        reason = _reason()
        data['defect_reason_id'] = str(reason.id)
        resp = client.post('/quality/inspections/new', data=data, follow_redirects=True)
        assert resp.status_code == 200
        order = InspectionOrder.query.first()
        assert order is not None
        assert order.result == 'fail'
        assert order.defect_reason.name == '尺寸超差'


def test_edit_replaces_items_and_result(app_ctx, client):
    with app_ctx.app_context():
        product = Product.query.first()
        order = InspectionOrder(
            inspection_no='QC202611230001', type='oqc', source_type='product',
            source_name='成品抽检', product_id=product.id, product_name=product.name,
            inspection_date=date(2026, 11, 23), result='pending', created_by=1,
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(InspectionItem(inspection_id=order.id, item_name='旧项目',
                                      result='fail'))
        db.session.commit()
        reason = _reason()
        db.session.commit()

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/quality/inspections/%d/edit' % order.id)
        resp = client.post('/quality/inspections/%d/edit' % order.id, data={
            'csrf_token': token, 'type': 'oqc', 'source_type': 'product',
            'source_name': '成品抽检', 'material_id': '0', 'product_id': str(product.id),
            'work_order_id': '0', 'supplier_id': '0', 'inspection_date': '2026-11-23',
            'inspector_id': '0', 'defect_reason_id': str(reason.id), 'remark': '',
            'item_names': ['新项目'], 'item_standards': ['合格'],
            'item_measured': ['合格'], 'item_results': ['pass'], 'item_remarks': [''],
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert len(order.items) == 1
        assert order.items[0].item_name == '新项目'
        assert order.result == 'pass'


def test_soft_delete_and_recycle(app_ctx, client):
    with app_ctx.app_context():
        order = InspectionOrder(inspection_no='QC202611230002', type='ipqc',
                                source_type='other', inspection_date=date(2026, 11, 23),
                                result='pending', created_by=1)
        db.session.add(order)
        db.session.commit()
        order_id = order.id

        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/quality/inspections')
        resp = client.post('/quality/inspections/%d/delete' % order_id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        # 身份映射可能返回已软删对象，以 is_deleted 为准
        assert db.session.get(InspectionOrder, order_id).is_deleted is True
        assert (InspectionOrder.query.execution_options(include_deleted=True)
                .filter_by(id=order_id).first().is_deleted is True)
        recycle = client.get('/system/recycle?type_key=inspection_order')
        assert 'QC202611230002' in recycle.get_data(as_text=True)


def test_quality_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    assert client.get('/quality/inspections').status_code == 403
