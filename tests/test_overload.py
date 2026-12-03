# -*- coding: utf-8 -*-
"""并发闸门与过载保护专项测试。"""
import pytest

from app.utils.overload import guard
from conftest import login


def _reset():
    guard.configure(max_concurrent=180, normal=300, login=20, heavy=30)


@pytest.fixture(autouse=True)
def reset_guard():
    _reset()
    yield
    _reset()


def test_concurrent_gate_limits_and_releases():
    guard.configure(max_concurrent=1, normal=10, login=10, heavy=10)
    assert guard.acquire() is True
    assert guard.acquire() is False
    guard.release()
    assert guard.acquire() is True
    guard.release()


def test_rate_limit_per_ip_and_bucket():
    guard.configure(max_concurrent=10, normal=10, login=2, heavy=1)
    assert guard.allow('10.0.0.1', 'auth.login') is True
    assert guard.allow('10.0.0.1', 'auth.login') is True
    assert guard.allow('10.0.0.1', 'auth.login') is False
    # 不同 IP 与不同桶互不影响
    assert guard.allow('10.0.0.2', 'auth.login') is True
    assert guard.allow('10.0.0.2', 'report.report_run') is True
    assert guard.allow('10.0.0.2', 'report.report_run') is False


def test_middleware_returns_429(app, client):
    app.config['OVERLOAD_ENABLED'] = True
    guard.configure(max_concurrent=10, normal=1, login=100, heavy=100)
    try:
        login(client, 'admin', 'admin123')
        environ = {'REMOTE_ADDR': '10.9.9.9'}
        assert client.get('/', environ_base=environ).status_code == 200
        resp = client.get('/', environ_base=environ)
        assert resp.status_code == 429
        assert '操作过于频繁' in resp.get_data(as_text=True)
    finally:
        app.config['OVERLOAD_ENABLED'] = False


def test_middleware_returns_503(app, client):
    app.config['OVERLOAD_ENABLED'] = True
    guard.configure(max_concurrent=1, normal=100, login=100, heavy=100)
    try:
        login(client, 'admin', 'admin123')
        assert guard.acquire() is True
        try:
            resp = client.get('/', environ_base={'REMOTE_ADDR': '10.9.9.8'})
            assert resp.status_code == 503
            assert '系统繁忙' in resp.get_data(as_text=True)
        finally:
            guard.release()
    finally:
        app.config['OVERLOAD_ENABLED'] = False


def test_health_endpoint_requires_permission(client):
    login(client, 'staff1', '123456')
    assert client.get('/system/health').status_code == 403
    login(client, 'admin', 'admin123')
    resp = client.get('/system/health')
    assert resp.status_code == 200
    payload = resp.get_json()
    assert 'active_requests' in payload
    assert 'max_concurrent' in payload
    assert 'license' in payload
