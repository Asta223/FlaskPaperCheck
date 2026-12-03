# -*- coding: utf-8 -*-
"""登录拦截安全修复回归测试（QA Edward）。

覆盖：全局 before_request 否认性拦截、白名单正确性、next 回跳与开放重定向、
remember cookie 移除、CSRF 豁免 API 仍需登录、会话重建不自动登录。
"""
from urllib.parse import quote

import pytest
from flask import url_for

from conftest import get_csrf, login


# 关键受保护页面（含容易漏加 @login_required 的 API/导出/JSON 路由）
PROTECTED_URLS = [
    '/',                          # 工作台
    '/hr/employees',              # 人事
    '/production/orders',         # 生产工单
    '/warehouse/inventory',       # 仓库库存
    '/system/logs',               # 系统日志
    '/rbac/roles',                # 角色管理
    '/chat/',                     # 聊天
    '/files/',                    # 文件中心
    '/sales/orders',              # 销售
    '/purchase/orders',           # 采购
    '/payroll/profiles',          # 薪资
    '/help/',                     # 帮助中心
    '/system/translations',       # 字典翻译
    '/attendance/export/csv',     # 导出接口
    '/warehouse/api/units',       # JSON API
    '/production/api/stock',      # JSON API
]


class TestDenyByDefault:
    """否认性验证：未登录访问受保护资源必须 302 到登录页，绝不能返回 200。"""

    @pytest.mark.parametrize('url', PROTECTED_URLS)
    def test_protected_page_redirects_to_login(self, client, url):
        # Act
        resp = client.get(url)
        # Assert
        assert resp.status_code == 302, (
            '未登录访问 %s 应 302，实际 %s（疑似漏防）' % (url, resp.status_code))
        location = resp.headers.get('Location', '')
        assert location.startswith('/auth/login?next='), (
            '%s 未跳转到登录页，Location=%s' % (url, location))
        assert quote(url, safe='/') in location or url in location, (
            '%s 的 next 参数未回带原路径，Location=%s' % (url, location))

    def test_all_get_routes_require_login_except_whitelist(self, client):
        """自动发现全站 GET 路由：白名单之外一律拦截，防止新增路由漏加保护。"""
        # Arrange
        app = client.application
        whitelist_endpoints = {'auth.login', 'i18n.switch', 'static'}
        checked, seen = 0, set()

        # Act & Assert
        for rule in app.url_map.iter_rules():
            if rule.endpoint in whitelist_endpoints:
                continue
            if 'GET' not in rule.methods and 'HEAD' not in rule.methods:
                continue
            url = _sample_url(app, rule)
            if url is None or url in seen:
                continue
            seen.add(url)
            resp = client.get(url)
            assert resp.status_code == 302, (
                '路由 %s (%s) 未登录返回 %s，疑似漏防'
                % (url, rule.endpoint, resp.status_code))
            assert resp.headers.get('Location', '').startswith('/auth/login?next='), (
                '路由 %s (%s) 未跳转到登录页' % (url, rule.endpoint))
            checked += 1

        assert checked >= 80, '断言覆盖的 GET 路由过少（仅 %d 条），探测可能失效' % checked


class TestWhitelist:
    """白名单：公开入口可访问，且不被误判为受保护资源。"""

    def test_login_page_is_public(self, client):
        resp = client.get('/auth/login')
        assert resp.status_code == 200

    def test_lang_switch_is_public(self, client):
        # 无 next 时回跳首页（与既有 test_i18n.py 断言一致）
        resp = client.get('/lang/en')
        assert resp.status_code == 302
        assert resp.headers['Location'] == '/'

    def test_lang_switch_keeps_safe_next(self, client):
        resp = client.get('/lang/ja?next=/hr/employees')
        assert resp.status_code == 302
        assert resp.headers['Location'] == '/hr/employees'

    def test_static_asset_is_public(self, client):
        resp = client.get('/static/app.css')
        assert resp.status_code == 200

    def test_favicon_not_redirected_to_login(self, client):
        resp = client.get('/favicon.ico')
        assert '/auth/login' not in resp.headers.get('Location', ''), (
            'favicon 被误拦截为登录页')


class TestNextRedirect:
    """next 回跳与开放重定向防护。"""

    def test_login_next_redirects_back(self, client):
        # Arrange
        token = get_csrf(client, '/auth/login?next=/hr/employees')
        # Act
        resp = client.post('/auth/login?next=/hr/employees',
                           data={'username': 'admin', 'password': 'admin123',
                                 'csrf_token': token},
                           follow_redirects=False)
        # Assert
        assert resp.status_code == 302
        assert resp.headers['Location'] == '/hr/employees'

    @pytest.mark.parametrize('evil', [
        '//evil.com',
        '/\\evil.com',
        'http://evil.com',
        'https://evil.com',
    ])
    def test_open_redirect_blocked(self, client, evil):
        url = '/auth/login?next=' + quote(evil, safe='')
        token = get_csrf(client, url)
        resp = client.post(url,
                           data={'username': 'admin', 'password': 'admin123',
                                 'csrf_token': token},
                           follow_redirects=False)
        location = resp.headers.get('Location', '')
        assert 'evil.com' not in location, '疑似开放重定向：Location=%s' % location
        assert location.startswith('/') and not location.startswith('//'), (
            '跳转到站外地址：Location=%s' % location)


class TestSessionLifecycle:
    """会话与 remember 行为。"""

    @pytest.mark.parametrize('url', [
        '/hr/employees', '/production/orders', '/system/logs',
        '/rbac/roles', '/warehouse/inventory', '/chat/',
    ])
    def test_logged_in_can_access_protected_page(self, client, url):
        login(client, 'admin', 'admin123')
        resp = client.get(url)
        assert resp.status_code == 200, '登录后访问 %s 应为 200，实际 %s' % (
            url, resp.status_code)

    def test_login_does_not_set_remember_cookie(self, client):
        token = get_csrf(client, '/auth/login')
        resp = client.post('/auth/login',
                           data={'username': 'admin', 'password': 'admin123',
                                 'csrf_token': token},
                           follow_redirects=False)
        cookies = resp.headers.getlist('Set-Cookie')
        assert not any('remember_token' in c for c in cookies), (
            '登录响应不应写入 remember cookie：%s' % cookies)

    def test_legacy_remember_cookie_does_not_auto_login(self, client):
        """历史 remember_token 即使签名有效，也不能再让访问者自动登录。"""
        from app import create_app
        from flask_login import encode_cookie

        # 用当前 SECRET_KEY 伪造一枚"签名有效"的旧版凭证，模拟浏览器残留
        with client.application.app_context():
            legacy = encode_cookie('1')
        fresh = client.application.test_client()
        fresh.set_cookie('remember_token', legacy, domain='localhost')
        resp = fresh.get('/hr/employees')
        assert resp.status_code == 302, '旧 remember_token 不应自动登录，实际 %s' % resp.status_code
        assert '/auth/login' in resp.headers['Location']

    def test_legacy_remember_cookie_is_purged(self, client):
        """带旧 remember_token 的任意请求，响应都要删除该 Cookie。"""
        fresh = client.application.test_client()
        fresh.set_cookie('remember_token', 'anything', domain='localhost')
        resp = fresh.get('/auth/login')
        set_cookies = resp.headers.getlist('Set-Cookie')
        assert any('remember_token' in c and ('Max-Age=0' in c or 'Expires=' in c)
                   for c in set_cookies), '响应应删除旧 remember_token：%s' % set_cookies

    def test_fresh_client_not_auto_logged_in(self, client):
        """关闭会话后重建 client 不应自动登录。

        注意：conftest 的 app_ctx 在整个用例期间维持同一个 app context，
        Flask-Login 会把当前用户缓存到 g._login_user 并跨请求残留；真实环境
        每个请求有独立 app context 不会有此缓存，故此处显式清除以还原真实语义。
        """
        from flask import g

        # 先在原 client 建立登录态
        login(client, 'admin', 'admin123')
        assert client.get('/hr/employees').status_code == 200
        # 关闭会话：丢弃会话 cookie + 清除 app context 上的登录缓存
        g.pop('_login_user', None)
        fresh = client.application.test_client()
        resp = fresh.get('/hr/employees')
        assert resp.status_code == 302
        assert '/auth/login' in resp.headers['Location']


class TestBrowserCloseRequiresRelogin:
    """关闭网站后重新进入必须重新登录：浏览器会话级 Cookie + 标签页级会话标记。"""

    def test_session_config_is_browser_scoped(self, client):
        app = client.application
        assert app.config['SESSION_PERMANENT'] is False
        assert app.config['SESSION_COOKIE_NAME'] == 'factory_session'
        assert app.config['SESSION_COOKIE_HTTPONLY'] is True
        assert app.config['SESSION_COOKIE_SAMESITE'] == 'Lax'
        assert app.config['SESSION_TAB_BINDING'] is True

    def test_login_sets_session_cookie_without_expiry(self, client):
        token = get_csrf(client, '/auth/login')
        resp = client.post('/auth/login',
                           data={'username': 'admin', 'password': 'admin123',
                                 'csrf_token': token},
                           follow_redirects=False)
        cookies = [c for c in resp.headers.getlist('Set-Cookie')
                   if c.startswith('factory_session=')]
        assert cookies, '登录响应应写入会话 Cookie：%s' % resp.headers.getlist('Set-Cookie')
        cookie = cookies[0]
        assert 'Expires=' not in cookie and 'Max-Age=' not in cookie, (
            '会话 Cookie 不能是长期凭证：%s' % cookie)
        assert 'HttpOnly' in cookie and 'SameSite=Lax' in cookie

    def test_login_page_binds_tab_marker_on_submit(self, client):
        html = client.get('/auth/login').get_data(as_text=True)
        assert 'id="loginForm"' in html
        assert 'factory_tab_session' in html
        assert "sessionStorage.setItem(SESSION_KEY, '1')" in html

    def test_authenticated_page_forces_relogin_without_tab_marker(self, client):
        login(client, 'admin', 'admin123')
        html = client.get('/').get_data(as_text=True)
        assert 'factory_tab_session' in html
        assert "sessionStorage.getItem(SESSION_KEY)" in html
        assert '/auth/logout?reason=tab' in html

    def test_logout_with_tab_reason_flashes_hint(self, client):
        login(client, 'admin', 'admin123')
        resp = client.get('/auth/logout?reason=tab', follow_redirects=True)
        assert '会话已结束，请重新登录' in resp.get_data(as_text=True)

    def test_logout_clears_all_session_data(self, client):
        login(client, 'admin', 'admin123')
        with client.session_transaction() as sess:
            sess['qa_marker'] = 'should-be-cleared'
        client.get('/auth/logout')
        with client.session_transaction() as sess:
            assert 'qa_marker' not in sess
            assert '_user_id' not in sess


class TestCsrfExemptApi:
    """CSRF 豁免不等于免登录。"""

    def test_unread_api_requires_login(self, client):
        resp = client.get('/chat/api/unread')
        assert resp.status_code == 302
        assert '/auth/login' in resp.headers['Location']

    def test_csrf_exempt_post_api_requires_login(self, client):
        # /chat/api/read 带 @csrf.exempt，但未登录仍须被全局拦截器拦下
        resp = client.post('/chat/api/read', json={})
        assert resp.status_code == 302
        assert '/auth/login' in resp.headers['Location']


def _sample_url(app, rule):
    """为带路径参数的路由生成可访问的示例 URL（未登录会在视图前被拦截）。"""
    values = {}
    for arg, converter in rule._converters.items():
        name = type(converter).__name__
        if 'Integer' in name or 'Float' in name:
            values[arg] = 1
        elif 'UUID' in name:
            values[arg] = '00000000-0000-0000-0000-000000000000'
        else:
            values[arg] = 'qa_probe'
    try:
        with app.test_request_context('/'):
            return url_for(rule.endpoint, **values)
    except Exception:
        return None
