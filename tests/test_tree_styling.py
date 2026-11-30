# -*- coding: utf-8 -*-
"""分类树/部门树样式验证：通用 .factory-tree 结构、层级嵌套、选中态。"""
from conftest import login

from app import db
from app.models import Department, MaterialCategory


TREE_PAGES = ['/hr/departments', '/hr/employees', '/files/', '/material/categories']


def test_tree_pages_use_factory_tree(client):
    login(client, 'admin', 'admin123')
    for url in TREE_PAGES:
        html = client.get(url).get_data(as_text=True)
        assert 'factory-tree' in html, '%s 未使用通用树形样式' % url
        assert 'tree-node-icon' in html, '%s 缺少节点图标' % url
        assert 'tree-row' in html, '%s 缺少节点行' % url


def test_tree_has_actions_on_populated_pages(client):
    """有种子数据的树（部门/物料分类）应渲染操作按钮组。"""
    login(client, 'admin', 'admin123')
    for url in ['/hr/departments', '/material/categories']:
        html = client.get(url).get_data(as_text=True)
        assert 'tree-actions' in html, '%s 缺少操作按钮组' % url


def test_employee_list_department_tree_uses_factory_tree(client):
    """人员管理页左侧部门筛选树也要卡片化、带层级与选中态。"""
    login(client, 'admin', 'admin123')
    parent = Department.query.filter_by(name='生产部').first()
    child = Department(name='TREE_STYLE_WORKSHOP', parent_id=parent.id)
    db.session.add(child)
    db.session.commit()

    html = client.get('/hr/employees').get_data(as_text=True)
    assert 'factory-tree' in html
    assert '全部员工' in html
    assert 'tree-node-icon' in html
    assert 'tree-meta' in html
    assert 'tree-children' in html, '子部门应渲染在 tree-children 层级容器中'
    assert 'TREE_STYLE_WORKSHOP' in html

    active_html = client.get('/hr/employees?dept_id=%d' % child.id).get_data(as_text=True)
    assert 'tree-row--active' in active_html
    assert 'TREE_STYLE_WORKSHOP' in active_html


def test_tree_nesting_and_active_state(client):
    login(client, 'admin', 'admin123')
    parent = MaterialCategory.query.first()
    child = MaterialCategory(name='TREE_STYLE_CHILD', parent_id=parent.id, is_active=True)
    db.session.add(child)
    db.session.commit()
    html = client.get('/material/categories?edit_id=%d' % child.id).get_data(as_text=True)
    assert 'TREE_STYLE_CHILD' in html
    assert 'tree-children' in html, '子分类应渲染在 tree-children 层级容器中'
    assert 'tree-row--active' in html, '编辑态子节点应高亮'
