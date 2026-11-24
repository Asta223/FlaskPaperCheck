# -*- coding: utf-8 -*-
"""产品/物料档案单位必须取自单位档案，且兼容历史自由文本单位。"""
import re

from conftest import get_csrf, login

from app import db
from app.models.material import Material
from app.models.production import Product


def _product_data(code, name, unit):
    return {'code': code, 'name': name, 'spec': '', 'unit': unit, 'remark': ''}


def test_business_pages_disable_browser_cache(client):
    """模板更新后刷新页面即生效，不再停留在旧表单。"""
    login(client, 'admin', 'admin123')
    resp = client.get('/material/new')
    assert resp.headers.get('Cache-Control') == 'no-store, must-revalidate'


def test_product_unit_select_uses_unit_archive(client):
    """产品表单单位为下拉，选项来自单位档案（个/盒/箱/千克/米）。"""
    login(client, 'admin', 'admin123')
    html = client.get('/production/products').get_data(as_text=True)
    assert '<select' in html and 'name="unit"' in html
    for name in ('个', '盒', '箱', '千克', '米'):
        assert re.search(r'<option[^>]*value="%s"' % name, html)
    assert re.search(r'<option[^>]*selected[^>]*value="个"', html), '新增产品默认单位应为个'
    assert '取自单位档案' in html

    data = _product_data('PRDUNIT01', '单位档案产品', '箱')
    data['csrf_token'] = get_csrf(client, '/production/products')
    resp = client.post('/production/products/new', data=data, follow_redirects=True)
    assert resp.status_code == 200
    product = Product.query.filter_by(code='PRDUNIT01').first()
    assert product is not None and product.unit == '箱'


def test_product_rejects_unit_not_in_archive(client):
    """手输/伪造单位档案里不存在的单位不落库。"""
    login(client, 'admin', 'admin123')
    data = _product_data('PRDUNIT02', '非法单位产品', '自造单位')
    data['csrf_token'] = get_csrf(client, '/production/products')
    resp = client.post('/production/products/new', data=data, follow_redirects=True)
    assert resp.status_code == 200
    assert Product.query.filter_by(code='PRDUNIT02').first() is None


def test_product_edit_keeps_legacy_unit_option(client):
    """历史产品单位不在单位档案时，编辑页保留兼容选项，也能改回档案单位。"""
    product = Product(code='PRDLEGACY', name='历史单位产品', unit='打')
    db.session.add(product)
    db.session.commit()
    login(client, 'admin', 'admin123')
    url = '/production/products?edit_id=%d' % product.id
    html = client.get(url).get_data(as_text=True)
    assert re.search(r'<option[^>]*value="打"[^>]*>打（历史单位）</option>', html)

    data = _product_data('PRDLEGACY', '历史单位产品', '个')
    data['csrf_token'] = get_csrf(client, url)
    resp = client.post('/production/products/%d/edit' % product.id,
                       data=data, follow_redirects=True)
    assert resp.status_code == 200
    db.session.expire_all()
    assert db.session.get(Product, product.id).unit == '个'


def test_material_unit_select_uses_unit_archive(client):
    """物料档案单位同样取单位档案；历史单位在编辑页作为兼容选项保留。"""
    legacy = Material(code='MLEGACYU', name='历史单位物料', unit='卷')
    db.session.add(legacy)
    db.session.commit()
    login(client, 'admin', 'admin123')

    html = client.get('/material/new').get_data(as_text=True)
    assert '<select' in html and 'name="unit"' in html
    assert re.search(r'<option[^>]*value="盒"[^>]*>盒（BOX）</option>', html)
    assert '取自单位档案' in html

    html = client.get('/material/%d/edit' % legacy.id).get_data(as_text=True)
    assert re.search(r'<option[^>]*value="卷"[^>]*>卷（历史单位）</option>', html)

    data = {'code': 'MUNITFROMARCHIVE', 'name': '单位档案物料', 'spec': '',
            'unit': '千克', 'storage_location': '', 'category_id': 0}
    data['csrf_token'] = get_csrf(client, '/material/new')
    resp = client.post('/material/new', data=data, follow_redirects=True)
    assert resp.status_code == 200
    material = Material.query.filter_by(code='MUNITFROMARCHIVE').first()
    assert material is not None and material.unit == '千克'
