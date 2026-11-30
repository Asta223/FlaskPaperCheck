# -*- coding: utf-8 -*-
"""分类树/部门树样式验证：通用 .factory-tree 结构、层级嵌套、选中态。"""
from conftest import login

from app import db
from app.models import MaterialCategory


TREE_PAGES = ['/hr/departments', '/files/', '/material/categories']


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
