# -*- coding: utf-8 -*-
"""菜单搜索：模板渲染层回归测试。

过滤逻辑是 base.html 里的纯原生 JS，这里验证搜索框、菜单 data 属性和脚本已注入；
浏览器交互不作自动化断言，避免为 40 行 JS 引入前端测试框架。
"""
from pathlib import Path

from conftest import login
from app.utils.menu import MENU_REGISTRY


def test_menu_search_ui_is_rendered_for_admin(client):
    login(client, 'admin', 'admin123')
    resp = client.get('/')
    assert resp.status_code == 200
    html = resp.data.decode('utf-8')

    assert 'id="menuSearch"' in html
    assert 'id="menuSearchClear"' in html
    assert 'id="menuSearchEmpty"' in html
    assert 'id="menuList"' in html
    assert 'menu-search-item' in html

    # 分组名与具体页面名都进入搜索索引
    assert 'data-menu-name="生产管理"' in html
    assert 'data-menu-name="生产工单"' in html
    assert 'data-menu-name="供应商档案"' in html

    # 过滤与状态恢复脚本存在
    assert 'runSearch' in html
    assert 'resetSearch' in html


def test_sidebar_scroll_position_is_restored(client):
    """切换页面后菜单滚动位置不回顶：脚本读写 localStorage 中的 scrollTop。"""
    login(client, 'admin', 'admin123')
    html = client.get('/').get_data(as_text=True)
    assert 'factorySidebarScrollTop' in html
    assert 'sidebarEl.scrollTop' in html
    assert 'beforeunload' in html
    assert 'requestAnimationFrame' in html


def test_production_master_data_and_production_groups_are_split():
    """生产资料只放基础档案；生产管理聚焦工单/排程/看板，顺序不变。"""
    groups = {item['name']: item for item in MENU_REGISTRY}
    assert '生产资料' in groups and '生产管理' in groups
    assert [c['name'] for c in groups['生产资料']['children']] == [
        '产品档案', '客户档案', '工序档案', '工艺路线', '不良原因']
    assert [c['name'] for c in groups['生产管理']['children']] == [
        '生产工单', '产能排程', '进度看板']
    names = [item['name'] for item in MENU_REGISTRY]
    assert names.index('生产资料') < names.index('生产管理') < names.index('质量管理')


def test_production_groups_rendered_for_admin(client):
    """两个分组都进入侧栏搜索索引与菜单 DOM。"""
    login(client, 'admin', 'admin123')
    html = client.get('/').get_data(as_text=True)
    assert 'data-menu-name="生产资料"' in html
    assert 'data-menu-name="生产管理"' in html
    assert 'data-menu-name="不良原因"' in html
    assert 'data-menu-name="产能排程"' in html


def test_rbac_menu_items_moved_to_system_group():
    groups = {item['name']: item for item in MENU_REGISTRY}
    org_names = [c['name'] for c in groups['组织人事']['children']]
    system_names = [c['name'] for c in groups['系统管理']['children']]
    assert '角色权限' not in org_names and '权限点总览' not in org_names
    assert '角色权限' in system_names and '权限点总览' in system_names


def test_chat_menu_removed_but_reachable_from_topbar():
    """站内聊天不占侧栏菜单：顶部铃铛图标直达，避免冗余入口。"""
    names = [item['name'] for item in MENU_REGISTRY]
    assert names[0] == '工作台'
    assert '站内聊天' not in names
    # 页面仍可通过顶部铃铛进入，且不改变第一个分组为工作台
    html = Path(__file__).resolve().parents[1].joinpath(
        'app', 'templates', 'base.html').read_text(encoding='utf-8')
    assert "url_for('chat.index')" in html
    assert 'bi-bell' in html


def test_help_menu_is_at_bottom():
    """帮助中心是全员工具入口，固定置于左侧菜单最底部。"""
    names = [item['name'] for item in MENU_REGISTRY]
    assert names[-1] == '帮助中心'
    assert names[-2] == '系统管理'


def test_menu_search_not_rendered_for_anonymous(client):
    resp = client.get('/auth/login')
    assert resp.status_code == 200
    html = resp.data.decode('utf-8')
    assert 'id="menuSearch"' not in html
