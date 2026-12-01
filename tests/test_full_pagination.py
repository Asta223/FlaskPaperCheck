# -*- coding: utf-8 -*-
"""全站数据展示页分页接入回归：覆盖列表、树、看板、报表与聊天。"""
import os
import re

from conftest import login

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LIST_PAGES = [
    '/hr/employees', '/hr/departments',
    '/attendance/records', '/attendance/leave/list', '/attendance/leave/approvals',
    '/attendance/monthly',
    '/files/',
    '/system/logs', '/system/recycle', '/rbac/roles',
    '/production/processes', '/production/products', '/production/customers',
    '/production/process-routes', '/production/defect-reasons',
    '/production/orders', '/production/board',
    '/sales/orders', '/sales/deliveries',
    '/purchase/orders', '/purchase/receipts',
    '/quality/inspections',
    '/stockops/takings', '/stockops/transfers',
    '/warehouse/suppliers', '/warehouse/units', '/warehouse/warehouses',
    '/warehouse/docs', '/warehouse/inventory', '/warehouse/ledger',
    '/material/categories', '/material/list',
    '/cost/records', '/payroll/profiles', '/payroll/records',
    '/chat/',
]


def _html(client, url):
    resp = client.get(url)
    assert resp.status_code == 200, '%s -> %s' % (url, resp.status_code)
    return resp.get_data(as_text=True)


def test_all_data_pages_render_pagination_control(client):
    login(client, 'admin', 'admin123')
    for url in LIST_PAGES:
        html = _html(client, url)
        assert 'factory-pagination' in html, '%s 缺少分页条' % url
        assert 'data-per-page-select' in html, '%s 缺少每页条数下拉' % url
        assert 'data-per-page-input' in html, '%s 缺少自定义每页条数输入' % url
        assert 'value="20"' in html or 'value="10"' in html, '%s 缺少默认每页值' % url


def test_custom_per_page_is_rendered_and_preserved(client):
    login(client, 'admin', 'admin123')
    html = _html(client, '/hr/employees?per_page=7')
    assert '每页 7 条' in html
    assert 'name="per_page" value="7"' in html
    assert 'value="custom"' in html


def test_page_size_choices_and_custom_limit(client):
    login(client, 'admin', 'admin123')
    html = _html(client, '/hr/employees')
    for size in (10, 20, 50, 100):
        assert 'value="%d"' % size in html
    assert 'min="1" max="200"' in html


def test_multi_list_pages_use_independent_page_params(app_ctx, client):
    login(client, 'admin', 'admin123')
    unit_html = _html(client, '/warehouse/units?unit_page=2&unit_per_page=1&conv_page=3&conv_per_page=1')
    assert 'unit_page=' in unit_html
    assert 'conv_page=' in unit_html
    assert 'name="unit_per_page"' in unit_html
    assert 'name="conv_per_page"' in unit_html

    chat_html = _html(client, '/chat/?conv_page=2&conv_per_page=1&colleague_page=3&colleague_per_page=1')
    assert 'conv_page=' in chat_html
    assert 'colleague_page=' in chat_html
    assert 'name="conv_per_page"' in chat_html
    assert 'name="colleague_per_page"' in chat_html

    # 月度明细默认可能不足两页，补两条当月打卡记录后再验证独立页码参数
    from app import db
    from app.models.attendance import AttendanceRecord
    from app.models.user import User
    from app.utils.time_utils import today
    admin = User.query.filter_by(username='admin').first()
    base = today().replace(day=20)
    for day in (20, 21):
        db.session.add(AttendanceRecord(user_id=admin.id,
                                        work_date=base.replace(day=day),
                                        day_status=AttendanceRecord.DAY_NORMAL))
    db.session.commit()

    monthly_html = _html(client, '/attendance/monthly?detail_page=2&detail_per_page=1')
    assert 'name="detail_per_page"' in monthly_html
    assert 'detail_page=' in monthly_html


def test_per_page_control_never_nests_inside_bulk_form(client):
    """分页条改用 div + JS 跳转，不得在任何批量删除表单内产生 form，避免误触发批量删除。"""
    login(client, 'admin', 'admin123')
    urls = ('/production/orders', '/attendance/records', '/hr/employees',
            '/material/categories', '/warehouse/docs', '/files/',
            '/warehouse/units', '/sales/orders')
    for url in urls:
        html = _html(client, url)
        assert 'data-per-page-form' in html, url
        assert 'data-query=' in html, url
        assert 'data-per-page-apply' in html, url
        # 分页控件必须是 div，不能是嵌套的 form
        assert '<form class="factory-per-page-form' not in html, '%s 分页控件仍是 form' % url
        assert 'type="button" data-per-page-apply' in html, '%s 应用按钮不是 button' % url


def test_no_hardcoded_per_page_20_left_in_routes():
    routes_dir = os.path.join(PROJECT_ROOT, 'app', 'routes')
    pattern = re.compile(r'per_page\s*=\s*20\b')
    offenders = []
    for name in os.listdir(routes_dir):
        if not name.endswith('.py'):
            continue
        path = os.path.join(routes_dir, name)
        with open(path, encoding='utf-8') as fh:
            if pattern.search(fh.read()):
                offenders.append(name)
    assert offenders == [], '仍有硬编码每页 20：%s' % offenders


def test_tree_pages_render_pagination_after_tree(client):
    login(client, 'admin', 'admin123')
    for url in ('/hr/departments', '/material/categories', '/files/'):
        html = _html(client, url)
        tree_at = html.find('factory-tree')
        page_at = html.find('factory-pagination')
        assert tree_at >= 0 and page_at >= 0, url
        assert page_at > tree_at, '%s 分页条应位于树之后' % url


def test_chat_messages_no_longer_fetch_huge_history():
    path = os.path.join(PROJECT_ROOT, 'app', 'routes', 'chat.py')
    with open(path, encoding='utf-8') as fh:
        source = fh.read()
    assert '100000' not in source
