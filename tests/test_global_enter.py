# -*- coding: utf-8 -*-
"""全站输入框回车交互：

- GET 查询栏：文本输入框回车即提交表单，执行后端 like 模糊查询；
- POST 录入表单的单行字段：回车跳到下一字段，末字段回车提交；
- 多行文本（textarea）：回车保留换行，Ctrl+Enter 提交；
- 聊天框、帮助提问/悬浮咨询、分页输入框保持各自既有语义。

逻辑位于 base.html 的无条件脚本块（{% endif %} 之后、{% block scripts %} 之前），
因此登录页与所有已登录页都会加载。测试以静态断言 + 渲染冒烟为主，
与项目其余前端用例（如 test_chat.py）保持一致。
"""
import os

BASE_TEMPLATE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'app', 'templates', 'base.html',
)


def _base_html():
    with open(BASE_TEMPLATE, encoding='utf-8') as fh:
        return fh.read()


def _enter_script(html):
    """截取全局回车 IIFE 片段（从注释锚点到其结束），便于针对性断言。"""
    marker = '// 全站回车：GET 查询栏输入文本后回车即提交'
    start = html.find(marker)
    assert start >= 0, 'base.html 缺少全局回车脚本'
    return html[start:]


def test_global_enter_script_present():
    """全局回车脚本必须使用事件委托与 defaultPrevented 守卫，避免与局部 handler 双触发。"""
    script = _enter_script(_base_html())
    assert "document.addEventListener('keydown'" in script
    assert "e.key !== 'Enter' || e.defaultPrevented" in script


def test_global_enter_single_line_moves_cursor():
    """单行字段回车跳到下一字段：focus + select 全选，便于直接覆盖输入。"""
    script = _enter_script(_base_html())
    assert 'next.focus()' in script
    assert 'next.select()' in script
    assert 'index < fields.length - 1' in script


def test_global_enter_last_field_submits_via_request_submit():
    """末字段回车提交走 requestSubmit，保留 submit 事件与防重复提交拦截器。"""
    script = _enter_script(_base_html())
    assert 'submitForm(el.form)' in script
    assert 'form.requestSubmit()' in script
    assert 'form.submit()' not in script


def test_global_enter_get_query_form_submits():
    """GET 查询栏：文本输入框回车即提交，执行后端模糊查询；select 不干预。"""
    script = _enter_script(_base_html())
    assert "var method = (el.form.getAttribute('method') || 'get').toLowerCase();" in script
    assert "if (method !== 'post') {" in script
    assert "if (tag !== 'input') { return; }" in script
    assert 'submitForm(el.form);' in script
    # 注释明确说明与专属 handler 的防双提交关系
    assert 'preventDefault' in script


def test_global_enter_textarea_keeps_newline_and_ctrl_enter():
    """textarea 普通回车保留换行；Ctrl+Enter/Meta+Enter 才提交。"""
    script = _enter_script(_base_html())
    assert "if (tag === 'textarea') { return; }" in script
    assert "!e.ctrlKey && !e.metaKey" in script
    assert "el.tagName.toLowerCase() !== 'textarea'" in script


def test_global_enter_excludes_chat_input():
    """聊天输入框沿用自身 Enter 发送 / Ctrl+Enter 换行语义，被全局逻辑排除。"""
    script = _enter_script(_base_html())
    assert "el.id !== 'chatInput'" in script
    assert "el.id === 'chatInput'" in script


def test_global_enter_guards_modifier_keys_and_ime():
    """组合键（Ctrl/Shift/Alt/Meta）与输入法组字回车不触发字段跳转。"""
    script = _enter_script(_base_html())
    assert 'e.ctrlKey || e.shiftKey || e.altKey || e.metaKey || e.isComposing' in script


def test_global_enter_skips_special_input_types():
    """hidden/submit/button/file/checkbox/radio 等类型不纳入字段序列。"""
    script = _enter_script(_base_html())
    assert 'var SKIP_TYPES = {' in script
    assert 'checkbox: 1' in script
    assert 'radio: 1' in script
    assert 'SKIP_TYPES[el.type]' in script


def test_global_enter_script_outside_block_scripts():
    """全局回车脚本必须位于无条件脚本块，不能放进被子模板覆盖的 block scripts。"""
    html = _base_html()
    enter_pos = html.find('// 全站回车：GET 查询栏输入文本后回车即提交')
    block_pos = html.find('{% block scripts %}')
    assert enter_pos >= 0 and block_pos >= 0
    assert enter_pos < block_pos, '全局回车脚本应位于 {% block scripts %} 之前'


def test_global_enter_script_rendered_on_login_page(client):
    """冒烟：登录页（未登录分支）同样加载全局回车脚本，确保登录表单可用回车流转。"""
    resp = client.get('/auth/login')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'next.focus()' in html
    assert 'form.requestSubmit()' in html
