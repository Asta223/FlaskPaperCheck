# -*- coding: utf-8 -*-
"""密码安全策略与登录失败机制专项测试。"""
from datetime import timedelta

from app import db
from app.models.user import User
from app.utils.password_policy import WeakPasswordError, password_strength_errors
from app.utils.time_utils import now
from conftest import get_csrf, login


def _login_post(client, username, password):
    token = get_csrf(client, '/auth/login')
    return client.post('/auth/login', data={
        'username': username, 'password': password, 'csrf_token': token,
    })


def test_weak_password_samples_are_rejected(app):
    with app.app_context():
        for weak in ('123456', 'admin123', 'abc12345', 'qwertyui', 'aaaaaaaa',
                     'Abcd1234', 'password', 'John2020'):
            errors = password_strength_errors(weak, 'john', '张三', 'EMP0002')
            assert errors, weak


def test_strong_password_is_accepted(app):
    with app.app_context():
        assert password_strength_errors('Hf@7tqL2#9xW', 'john', '张三', 'EMP0002') == []


def test_set_password_enforces_policy_when_enabled(app_ctx):
    app = app_ctx
    old = app.config['PASSWORD_POLICY_ENFORCE']
    app.config['PASSWORD_POLICY_ENFORCE'] = True
    try:
        user = User(username='tester', employee_no='EMP9', name='测试员')
        try:
            user.set_password('123456')
        except WeakPasswordError:
            pass
        else:
            raise AssertionError('弱密码未被拒绝')
        user.set_password('Hf@7tqL2#9xW')
        assert user.check_password('Hf@7tqL2#9xW')
        assert user.password_changed_at is not None
    finally:
        app.config['PASSWORD_POLICY_ENFORCE'] = old


def test_failed_login_counts_and_locks(app_ctx, client):
    app = app_ctx
    app.config['LOGIN_MAX_ATTEMPTS'] = 3
    app.config['LOGIN_LOCK_MINUTES'] = 15
    try:
        for index in range(3):
            resp = _login_post(client, 'admin', 'wrong-password')
            text = resp.get_data(as_text=True)
            if index < 2:
                assert '还可尝试' in text
            else:
                assert '临时锁定' in text
        with app.app_context():
            user = User.query.filter_by(username='admin').first()
            assert user.failed_login_count == 3
            assert user.is_locked()
        # 锁定期间正确密码也进不去
        resp = _login_post(client, 'admin', 'admin123')
        assert '临时锁定' in resp.get_data(as_text=True)
    finally:
        app.config['LOGIN_MAX_ATTEMPTS'] = 5
        app.config['LOGIN_LOCK_MINUTES'] = 15


def test_successful_login_resets_failure_counter(client):
    for _ in range(2):
        _login_post(client, 'admin', 'wrong-password')
    login(client, 'admin', 'admin123')
    from app import db as _db
    user = _db.session.get(User, 1)
    assert user.failed_login_count == 0
    assert user.locked_until is None
    assert user.last_login_at is not None
    assert user.last_login_ip


def test_password_age_forces_change_page(app_ctx, client):
    with app_ctx.app_context():
        user = User.query.filter_by(username='admin').first()
        user.password_changed_at = now() - timedelta(days=200)
        db.session.commit()
    login(client, 'admin', 'admin123')
    resp = client.get('/', follow_redirects=False)
    assert resp.status_code == 302
    assert '/auth/profile' in resp.headers['Location']
