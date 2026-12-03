# -*- coding: utf-8 -*-
"""全站路由可访问性验收：管理员登录后逐个 GET 无参数路由，禁止 500。"""
from flask import url_for

from conftest import login

SKIP_ENDPOINTS = {
    'static', 'auth.logout', 'system.bulk_delete', 'system.archive_apply',
    'system.archive_restore', 'system.archive_restore_batch',
}


def test_admin_can_open_every_parameterless_page(app_ctx, client):
    app = app_ctx
    login(client, 'admin', 'admin123')
    checked = []
    with app.test_request_context():
        for rule in app.url_map.iter_rules():
            if 'GET' not in rule.methods or rule.endpoint in SKIP_ENDPOINTS:
                continue
            if '<' in str(rule):
                continue
            try:
                url = url_for(rule.endpoint)
            except Exception:
                continue
            checked.append((rule.endpoint, url))
    assert len(checked) >= 60, '可验收的页面过少：%d' % len(checked)
    failures = []
    for endpoint, url in checked:
        resp = client.get(url)
        if resp.status_code >= 500:
            failures.append('%s %s -> %s' % (endpoint, url, resp.status_code))
    assert not failures, '页面返回 500：%s' % failures
