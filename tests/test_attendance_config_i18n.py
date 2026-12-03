# -*- coding: utf-8 -*-
"""考勤班次表单：宽限允许填 0 + WTForms 校验提示国际化。"""
import re

from conftest import get_csrf, login

from app.services.attendance_config_service import current_settings


def _post_config(client, late='15', early='15', start='08:30', end='18:00', lang='zh'):
    token = get_csrf(client, '/system/attendance-config?lang=' + lang)
    return client.post('/system/attendance-config?lang=' + lang, data={
        'csrf_token': token, 'shift_start': start, 'shift_end': end,
        'late_grace_min': late, 'early_grace_min': early})


def _field_errors(resp):
    """错误提示渲染在 POST 响应页。"""
    body = resp.get_data(as_text=True)
    return re.findall(r'text-danger small">([^<]+)<', body)


def test_zero_grace_is_accepted(client):
    """迟到/早退宽限填 0 是合法值，应保存成功且回显 0。"""
    login(client, 'admin', 'admin123')
    resp = _post_config(client, late='0', early='0')
    assert resp.status_code == 302
    settings = current_settings()
    assert settings['late_grace_min'] == 0
    assert settings['early_grace_min'] == 0


def test_empty_grace_shows_localized_required_message(client):
    """提交空宽限时按界面语言显示必填提示，不能出现英文原文。"""
    login(client, 'admin', 'admin123')
    zh_errors = _field_errors(_post_config(client, late='', early='', lang='zh'))
    assert zh_errors
    assert all('required' not in e.lower() for e in zh_errors)
    assert any('宽限' in e for e in zh_errors)  # 自定义中文 message

    en_errors = _field_errors(_post_config(client, late='', early='', lang='en'))
    assert en_errors
    assert any('grace' in e.lower() or 'enter' in e.lower() for e in en_errors)
    assert all('宽限' not in e for e in en_errors)


def test_out_of_range_message_localized(client):
    """宽限超出 0-240 时数字范围提示也随语言切换。"""
    login(client, 'admin', 'admin123')
    zh = ' '.join(_field_errors(_post_config(client, late='999', early='999', lang='zh')))
    en = ' '.join(_field_errors(_post_config(client, late='999', early='999', lang='en')))
    assert '240' in zh and ('之间' in zh or '大于' in zh)
    assert '240' in en and ('between' in en or 'at most' in en)


def test_wtforms_default_required_translated(client):
    """WTForms 内置 This field is required. 经 gettext patch 后按语言输出。"""
    from app.utils.i18n_context import t
    from app.utils.i18n_wtforms import _VALIDATION_MESSAGES
    cn = _VALIDATION_MESSAGES['This field is required.']
    assert cn == '此项为必填'
    app = client.application
    with app.test_request_context('/?lang=en'):
        from flask import g
        g.lang = 'en'
        assert 'required' in t(cn).lower()
