# -*- coding: utf-8 -*-
"""生成 UI 预览快照：登录真实页面并把样式内联，便于离线查看布局效果。

用法：python scripts/generate_ui_preview.py
产出：docs/ui-preview.html（工作台）、docs/ui-preview-order-list.html（工单列表）、
      docs/ui-preview-board.html（进度看板）、docs/ui-preview-sales-order-form.html（销售订单）、
      docs/ui-preview-delivery-form.html（发货单）、docs/ui-preview-product-form.html（产品档案）、
      docs/ui-preview-material-form.html（物料档案）、docs/ui-preview-material-edit.html（编辑物料）、
      docs/ui-preview-purchase-order-form.html（采购订单）、docs/ui-preview-workorder-form.html（工单）
"""
from pathlib import Path
import base64
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app, db
from app.models.material import Material


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def build_inline_css():
    bootstrap = read('app/static/vendor/bootstrap.min.css')
    icons = read('app/static/vendor/bootstrap-icons.min.css')
    app_css = read('app/static/app.css')

    font_files = list((ROOT / 'app/static/vendor/fonts').glob('bootstrap-icons.woff2*'))
    if font_files:
        encoded = base64.b64encode(font_files[0].read_bytes()).decode('ascii')
        icons = icons.replace(
            'url("fonts/bootstrap-icons.woff2?1fa40e8900654d2863d011707b9fb6f2")',
            'url("data:font/woff2;base64,%s")' % encoded,
        )
    return ('<style>%s</style><style>%s</style><style>%s</style>'
            % (bootstrap, icons, app_css))


def main():
    inline_css = build_inline_css()
    app = create_app()
    app.config['WTF_CSRF_ENABLED'] = False
    client = app.test_client()
    client.post('/auth/login', data={'username': 'admin', 'password': 'admin123'})

    with app.app_context():
        sample_material = Material.query.filter_by(code='M0001').first()
    material_edit_url = ('/material/%d/edit' % sample_material.id
                         if sample_material else '/material/new')

    pages = [
        ('/', 'docs/ui-preview.html'),
        ('/production/orders', 'docs/ui-preview-order-list.html'),
        ('/production/board', 'docs/ui-preview-board.html'),
        ('/sales/orders/new', 'docs/ui-preview-sales-order-form.html'),
        ('/purchase/orders/new', 'docs/ui-preview-purchase-order-form.html'),
        ('/production/orders/new', 'docs/ui-preview-workorder-form.html'),
        ('/sales/deliveries/new', 'docs/ui-preview-delivery-form.html'),
        ('/production/products', 'docs/ui-preview-product-form.html'),
        ('/material/new', 'docs/ui-preview-material-form.html'),
        (material_edit_url, 'docs/ui-preview-material-edit.html'),
    ]
    for url, output in pages:
        response = client.get(url)
        html = response.get_data(as_text=True)
        html = html.replace(
            '<link href="/static/vendor/bootstrap.min.css" rel="stylesheet">',
            inline_css,
        )
        html = html.replace(
            '<link href="/static/vendor/bootstrap-icons.min.css" rel="stylesheet">', '')
        html = re.sub(r'<link href="/static/app\.css[^\"]*" rel="stylesheet">', '', html)
        html = '\n'.join(line.rstrip() for line in html.splitlines()) + '\n'
        (ROOT / output).write_text(html, encoding='utf-8')
        print('%s: %d bytes (HTTP %d)' % (output, len(html), response.status_code))


if __name__ == '__main__':
    main()
