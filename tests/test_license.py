# -*- coding: utf-8 -*-
"""软件授权专项测试：永久买断、分期按月、结清换永久、到期只读降级。"""
import json
from datetime import date, timedelta

import pytest

from app import db
from app.models.license import LicenseRecord, LicensePayment
from app.models.user import User
from app.services import license_service
from app.services.license_service import LicenseError, build_license_file
from conftest import get_csrf, login


def _file(payload_dict):
    return {'payload': {k: v for k, v in payload_dict.items() if k != 'signature'},
            'signature': payload_dict['signature']}


def _perpetual(customer='测试工厂', total=28000):
    return build_license_file(customer_name=customer, license_type='perpetual',
                              fingerprint=license_service.machine_fingerprint(),
                              payment_mode='one_time', total_amount=total)


def _monthly(customer='测试工厂', total=28000, days=30):
    return build_license_file(customer_name=customer, license_type='monthly',
                              fingerprint=license_service.machine_fingerprint(),
                              days=days, payment_mode='installment', total_amount=total)


def test_machine_fingerprint_stable(app):
    with app.app_context():
        fp = license_service.machine_fingerprint()
        assert len(fp) == 16 and fp == fp.upper()
        assert fp == license_service.machine_fingerprint()


def test_signature_tamper_is_rejected(app):
    with app.app_context():
        data = _file(_perpetual())
        assert license_service.verify_license_file(data)['license_type'] == 'perpetual'
        data['payload']['total_amount'] = 1
        with pytest.raises(LicenseError):
            license_service.verify_license_file(data)
        data = _file(_perpetual())
        data['payload']['fingerprint'] = '0000000000000000'
        with pytest.raises(LicenseError):
            license_service.verify_license_file(data)


def test_perpetual_license_paid_in_full(app_ctx):
    license_service.import_license(_file(_perpetual()))
    rec = license_service.current_license()
    assert rec.license_type == 'perpetual'
    assert rec.expire_date is None
    assert rec.paid_amount == 28000
    with app_ctx.app_context():
        state = license_service.current_status()
        assert state['read_only'] is False  # 强制开关默认关闭


def test_installment_monthly_then_convert(app_ctx):
    license_service.import_license(_file(_monthly()))
    rec = license_service.current_license()
    assert rec.license_type == 'monthly'
    assert rec.paid_amount == 0
    assert rec.expire_date > date.today()
    with pytest.raises(LicenseError):
        license_service.convert_to_perpetual()

    license_service.record_payment(rec.id, '2026-11', 10000)
    with pytest.raises(LicenseError):
        license_service.convert_to_perpetual()
    license_service.record_payment(rec.id, '2026-12', 18000)
    new = license_service.convert_to_perpetual()
    assert new.license_type == 'perpetual'
    assert new.expire_date is None
    assert license_service.current_license().id == new.id
    assert LicensePayment.query.count() == 2


def test_expired_license_is_read_only(app_ctx):
    old = app_ctx.config['LICENSE_ENFORCE']
    app_ctx.config['LICENSE_ENFORCE'] = True
    try:
        license_service.import_license(_file(_monthly(days=-1)))
        state = license_service.current_status()
        assert state['read_only'] is True
        assert '已到期' in state['reason']
    finally:
        app_ctx.config['LICENSE_ENFORCE'] = old


def test_clock_rollback_blocks_license(app_ctx):
    old = app_ctx.config['LICENSE_ENFORCE']
    app_ctx.config['LICENSE_ENFORCE'] = True
    try:
        license_service.import_license(_file(_perpetual()))
        rec = license_service.current_license()
        rec.max_seen_date = date.today() + timedelta(days=10)
        db.session.commit()
        assert license_service.current_status()['read_only'] is True
    finally:
        app_ctx.config['LICENSE_ENFORCE'] = old


def test_readonly_blocks_business_write_but_allows_license_fix(app_ctx, client):
    old = app_ctx.config['LICENSE_ENFORCE']
    app_ctx.config['LICENSE_ENFORCE'] = True
    try:
        license_service.import_license(_file(_monthly(days=-1)))
        login(client, 'admin', 'admin123')
        assert client.get('/').status_code == 200
        csrf = get_csrf(client, '/auth/profile')
        resp = client.post('/auth/profile', data={'csrf_token': csrf})
        assert resp.status_code == 302
        assert '/system/license/' in resp.headers['Location']
        # 授权后台写入仍可用：导入永久许可后恢复
        token = get_csrf(client, '/system/license/')
        with open('license_tmp.json', 'w', encoding='utf-8') as fh:
            json.dump(_file(_perpetual()), fh)
        with open('license_tmp.json', 'rb') as fh:
            client.post('/system/license/import', data={
                'csrf_token': token, 'license_file': fh,
            }, content_type='multipart/form-data')
        import os
        os.remove('license_tmp.json')
        assert license_service.current_status()['read_only'] is False
    finally:
        app_ctx.config['LICENSE_ENFORCE'] = old


def test_license_pages_require_permission(client):
    login(client, 'staff1', '123456')
    assert client.get('/system/license/').status_code == 403
    login(client, 'admin', 'admin123')
    html = client.get('/system/license/').get_data(as_text=True)
    assert '授权管理' in html
    assert '下载机器码' in html
