# -*- coding: utf-8 -*-
"""档案页弹窗录入改造验证：列表页为主，表单收进居中 Modal。

约定（base.html 通用 JS）：
- 新增按钮指向 ?new=<key>，弹窗带 data-form-modal="<key>"；
- 编辑链接沿用 ?edit_id=x，弹窗带 data-edit-param="edit_id"；
- 表单仍在 DOM 内（CSRF 可抓取），仅视觉上收进弹窗，路由零改动。
"""
import pytest
from conftest import login

from app.models import Department

# (URL, 新增 key, 弹窗 data-form-modal 值, 是否应有编辑参数)
PAGES = [
    ('/hr/departments', 'department', 'department', True),
    ('/warehouse/units', 'unit', 'unit', True),
    ('/warehouse/warehouses', 'warehouse', 'warehouse', True),
    ('/warehouse/suppliers', 'supplier', 'supplier', True),
    ('/material/categories', 'category', 'category', True),
    ('/production/customers', 'customer', 'customer', True),
    ('/production/products', 'product', 'product', True),
    ('/production/processes', 'process', 'process', True),
    ('/production/process-routes', 'route', 'route', True),
    ('/production/defect-reasons', 'reason', 'reason', False),  # 种子数据无不良原因记录，故列表无编辑链接
    ('/payroll/profiles', 'profile', 'profile', False),  # 无 ?edit_id 路由，编辑由行按钮 JS 填充弹窗
]


@pytest.mark.parametrize('url,new_key,modal_key,has_edit', PAGES)
def test_archive_page_has_modal_form(client, url, new_key, modal_key, has_edit):
    login(client, 'admin', 'admin123')
    html = client.get(url).get_data(as_text=True)
    # 新增按钮指向 ?new=<key>
    assert 'new=%s' % new_key in html, '%s 缺少新增弹窗按钮（?new=%s）' % (url, new_key)
    # 弹窗标记存在，且为居中模态
    assert 'data-form-modal="%s"' % modal_key in html, '%s 缺少弹窗标记' % url
    assert 'data-edit-param="edit_id"' in html, '%s 弹窗缺少编辑参数标记' % url
    assert 'modal-dialog-centered' in html, '%s 弹窗未居中' % url
    # 关闭/取消按钮存在
    assert 'data-bs-dismiss="modal"' in html, '%s 弹窗缺少关闭按钮' % url
    # CSRF token 仍在表单内（弹窗在 DOM 中，测试夹具可抓取）
    assert 'name="csrf_token"' in html, '%s 表单缺少 CSRF' % url
    if has_edit:
        assert 'edit_id=' in html, '%s 缺少编辑链接' % url
    elif url == '/payroll/profiles':
        # 薪资档案无 ?edit_id 路由，编辑由行按钮 JS 填充弹窗
        assert '编辑' in html, '%s 缺少编辑入口' % url


def test_department_form_lives_inside_modal(client):
    """部门管理页编辑表单不再平铺在右栏，而是收在居中弹窗内。"""
    login(client, 'admin', 'admin123')
    dept = Department.query.first()
    html = client.get('/hr/departments?edit_id=%d' % dept.id).get_data(as_text=True)
    modal_at = html.index('id="departmentModal"')
    form_at = html.index('/hr/departments/%d/edit' % dept.id)
    assert modal_at < form_at, '部门编辑表单应位于弹窗标记之后'
    assert 'modal-dialog-centered' in html
    assert 'new=department' in html
    assert 'parent_id=' in html
    # 右栏只剩只读详情，不再出现平铺的编辑表单卡片标题
    assert '编辑部门' in html and html.index('编辑部门') > modal_at


def test_department_tree_has_no_duplicate_detail_button(client):
    """树节点名称已可切换右侧详情，不再重复渲染独立的详情按钮。"""
    login(client, 'admin', 'admin123')
    html = client.get('/hr/departments').get_data(as_text=True)
    assert 'class="tree-label" href="/hr/departments?dept_id=' in html
    assert '>详情</a>' not in html


@pytest.mark.parametrize('url,new_key,modal_key,has_edit', PAGES)
def test_archive_new_param_does_not_break(client, url, new_key, modal_key, has_edit):
    """?new=<key> 只驱动前端弹窗，服务端仍正常返回 200。"""
    login(client, 'admin', 'admin123')
    resp = client.get('%s?new=%s' % (url, new_key))
    assert resp.status_code == 200
    assert 'data-form-modal="%s"' % modal_key in resp.get_data(as_text=True)
