# -*- coding: utf-8 -*-
"""查询栏回车 + 后端模糊查询回归：

1. 各模块查询栏必须是 GET form + type=submit 查询按钮 + 文本输入框，
   浏览器隐式提交与全局回车脚本都能触发查询；
2. 后端对关键词片段用 like('%...%') 做模糊匹配，输入部分文字即可命中。

只对带文本关键词框的查询页做结构断言；仅下拉/日期筛选的页面不在范围。
"""
from conftest import login

# (URL, GET form 内的文本关键词 name)
QUERY_PAGES = [
    ('/hr/employees', 'keyword'),
    ('/material/list', 'keyword'),
    ('/production/orders', 'keyword'),
    ('/warehouse/warehouses', 'keyword'),
    ('/warehouse/inventory', 'keyword'),
    ('/warehouse/docs', 'keyword'),
    ('/files/', 'keyword'),
    ('/quality/inspections', 'keyword'),
    ('/purchase/orders', 'keyword'),
    ('/purchase/receipts', 'keyword'),
    ('/sales/orders', 'keyword'),
    ('/sales/deliveries', 'keyword'),
    ('/stockops/takings', 'keyword'),
    ('/stockops/transfers', 'keyword'),
]


def test_query_pages_have_get_form_with_submit_and_text_input(client):
    """每个关键词查询页都应具备 GET 表单、submit 查询按钮与文本输入框。"""
    login(client, 'admin', 'admin123')
    for url, keyword in QUERY_PAGES:
        resp = client.get(url)
        assert resp.status_code == 200, '%s 不可访问：%s' % (url, resp.status_code)
        html = resp.get_data(as_text=True)
        assert 'method="GET"' in html or 'method="get"' in html, '%s 缺少 GET 查询表单' % url
        assert 'type="submit"' in html, '%s 缺少 submit 查询按钮（回车隐式提交依赖它）' % url
        assert 'name="%s"' % keyword in html, '%s 缺少文本关键词输入框' % url


def test_global_enter_script_handles_get_query_forms(client):
    """渲染页应含 GET 查询栏回车提交逻辑（随 base.html 无条件加载）。"""
    resp = client.get('/auth/login')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "var method = (el.form.getAttribute('method') || 'get').toLowerCase();" in html
    assert "if (method !== 'post') {" in html


def test_employee_query_matches_by_name_fragment(client):
    """人员查询：输入姓名片段应模糊命中（系统管理员 -> 管理员）。"""
    login(client, 'admin', 'admin123')
    resp = client.get('/hr/employees?keyword=%E7%AE%A1%E7%90%86%E5%91%98')  # 管理员
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert '系统管理员' in html, '姓名片段"管理员"应模糊命中系统管理员'


def test_warehouse_query_matches_by_name_fragment(client):
    """仓库查询：输入名称片段应模糊命中（原材料仓 -> 材料）。"""
    login(client, 'admin', 'admin123')
    resp = client.get('/warehouse/warehouses?keyword=%E6%9D%90%E6%96%99')  # 材料
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert '原材料仓' in html, '名称片段"材料"应模糊命中原材料仓'
