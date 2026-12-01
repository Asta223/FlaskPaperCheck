# -*- coding: utf-8 -*-
"""全站分页基础设施测试：参数解析、自定义每页条数、创建时间倒序、树分页。"""
from types import SimpleNamespace

from flask import render_template_string, request

from app.utils.pagination import (
    DEFAULT_PER_PAGE, MAX_PER_PAGE, PageSlice, get_page, get_per_page,
    latest_order, paginate_items, paginate_tree,
)


def test_get_page_and_per_page_use_request_args(app_ctx):
    with app_ctx.test_request_context('/hr/employees?page=3&per_page=35'):
        assert get_page() == 3
        assert get_per_page() == 35


def test_get_page_and_per_page_clamp_invalid_values(app_ctx):
    with app_ctx.test_request_context('/hr/employees?page=abc&per_page=9999'):
        assert get_page() == 1
        assert get_per_page() == MAX_PER_PAGE
    with app_ctx.test_request_context('/hr/employees?page=0&per_page=0'):
        assert get_page() == 1
        assert get_per_page() == 1


def test_get_per_page_falls_back_to_cookie(app_ctx):
    with app_ctx.test_request_context('/hr/employees',
                                      headers={'Cookie': 'factory_per_page=50'}):
        assert get_per_page() == 50
    with app_ctx.test_request_context('/hr/employees'):
        assert get_per_page() == DEFAULT_PER_PAGE


def test_get_per_page_supports_custom_param_names(app_ctx):
    with app_ctx.test_request_context('/warehouse/units?unit_page=2&unit_per_page=15'):
        assert get_page('unit_page') == 2
        assert get_per_page('unit_per_page') == 15


def test_paginate_items_returns_second_page(app_ctx):
    with app_ctx.test_request_context('/system/recycle?page=2&per_page=2'):
        page = paginate_items(['a', 'b', 'c', 'd', 'e'])
        assert page.items == ['c', 'd']
        assert page.total == 5
        assert page.pages == 3
        assert page.has_prev and page.has_next
        assert page.prev_num == 1
        assert page.next_num == 3
        assert list(page.iter_pages())[0] == 1


def test_latest_order_prefers_created_at(app_ctx):
    from app.models.user import User
    expressions = [str(expr) for expr in latest_order(User)]
    assert 'users.created_at DESC' in expressions
    assert expressions[-1] == 'users.id DESC'


def test_paginate_tree_pages_root_nodes_and_keeps_descendants(app_ctx):
    children = [SimpleNamespace(id=4, parent_id=1), SimpleNamespace(id=5, parent_id=2)]
    rows = [
        SimpleNamespace(id=1, parent_id=None),
        SimpleNamespace(id=2, parent_id=None),
        SimpleNamespace(id=3, parent_id=None),
        children[0], children[1],
    ]
    with app_ctx.test_request_context('/material/categories?page=2&per_page=1'):
        pagination, visible = paginate_tree(rows)
        assert [item.id for item in pagination.items] == [2]
        assert {item.id for item in visible} == {2, 5}


def test_pagination_macro_renders_size_select_and_custom_input(app_ctx):
    page = PageSlice(items=[1], page=1, per_page=1, total=2)
    with app_ctx.test_request_context('/system/recycle?module=hr'):
        html = render_template_string(
            "{% from '_macros.html' import render_pagination %}"
            "{{ render_pagination(pagination, 'system.recycle', "
            "page_param='recycle_page', per_page_param='recycle_per_page') }}",
            pagination=page,
        )
    assert 'data-per-page-select' in html
    assert 'data-per-page-input' in html
    assert 'value="1"' in html
    assert 'recycle_page=' in html
    assert 'module=hr' in html
    assert 'class="factory-page-nav"' in html, '页码区应有独立类以便居中布局'
    assert 'data-per-page-param="recycle_per_page"' in html
    assert 'data-page-param="recycle_page"' in html
    assert 'data-query=' in html
    assert '<form' not in html, '分页控件不得使用 form，避免与批量删除表单嵌套'
    assert 'data-per-page-apply' in html, '应用按钮应有独立标识由 JS 构造 URL'
