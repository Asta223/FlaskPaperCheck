# -*- coding: utf-8 -*-
"""薪资核算：档案 CRUD / 月度计算口径 / 唯一性 / 权限。"""
from datetime import date, datetime

from conftest import get_csrf, login

from app import db
from app.models.attendance import AttendanceRecord
from app.models.payroll import SalaryProfile, SalaryRecord
from app.models.user import User
from app.services.payroll_service import calculate_salary, period_bounds, PayrollServiceError


def test_payroll_pages(client):
    login(client, 'admin', 'admin123')
    assert client.get('/payroll/profiles').status_code == 200
    assert client.get('/payroll/records').status_code == 200
    assert client.get('/payroll/records/new').status_code == 200


def test_profile_create_via_form(app_ctx, client):
    with app_ctx.app_context():
        u = User.query.filter_by(username='staff1').first()
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/payroll/profiles')
        resp = client.post('/payroll/profiles/new', data={
            'csrf_token': token, 'user_id': str(u.id),
            'monthly_base': '6000', 'hourly_rate': '30', 'remark': '测试',
        }, follow_redirects=True)
        assert resp.status_code == 200
        p = SalaryProfile.query.filter_by(user_id=u.id).first()
        assert p is not None
        assert abs(float(p.monthly_base) - 6000) < 0.01


def test_salary_calculation(app_ctx, client):
    with app_ctx.app_context():
        u = User.query.filter_by(username='staff1').first()
        profile = SalaryProfile(user_id=u.id, monthly_base=6000, hourly_rate=30)
        db.session.add(profile); db.session.flush()
        # 2026-11 有 21 个工作日（假设），插 1 条考勤
        db.session.add(AttendanceRecord(user_id=u.id, work_date=date(2026, 11, 2),
                                        day_status='normal'))
        db.session.commit()
        result = calculate_salary(u.id, '2026-11', profile,
                                  overtime_hours=10, allowance=200, deduction=100)
        workdays = result['workdays']
        expected_daily = 6000 / max(1, workdays)
        expected_gross = round(6000 - expected_daily * (workdays - 1 - 0) + 10 * 30 * 1.5 + 200 - 100, 2)
        assert result['attendance_days'] == 1
        assert result['leave_days'] == 0
        assert abs(result['gross_pay'] - expected_gross) < 0.02
        assert abs(result['overtime_pay'] - 450) < 0.01
        assert result['net_pay'] == result['gross_pay']

        # 落库 + 重新生成应更新而非重复
        from app.services.payroll_service import upsert_record
        rec = upsert_record(result, 1)
        db.session.commit()
        rec2 = upsert_record(result, 1)
        db.session.commit()
        assert SalaryRecord.query.filter_by(user_id=u.id, period='2026-11').count() == 1


def test_invalid_period(app_ctx):
    with app_ctx.app_context():
        try:
            period_bounds('2026-13')
        except PayrollServiceError:
            pass
        else:
            assert False, '非法月份应抛 PayrollServiceError'


def test_payroll_permission_denied_for_staff(client):
    login(client, 'staff1', '123456')
    assert client.get('/payroll/records').status_code == 403


def test_save_salary_record_after_soft_delete(app_ctx, client):
    """同月单据曾被软删：再次保存应复用并恢复，不能因唯一约束报 500。"""
    with app_ctx.app_context():
        u = User.query.filter_by(username='admin').first()
        user_id = u.id
        db.session.add(SalaryProfile(user_id=user_id, monthly_base=10, hourly_rate=1.5))
        rec = SalaryRecord(user_id=user_id, period='2026-12', net_pay=1)
        db.session.add(rec)
        db.session.flush()
        rec.is_deleted = True
        db.session.commit()
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/payroll/records/new')
    resp = client.post('/payroll/records/new', data={
        'csrf_token': token, 'user_id': str(user_id), 'period': '2026-12',
        'overtime_hours': '1', 'allowance': '10000', 'deduction': '0', 'save': '1',
    }, follow_redirects=True)
    text = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert '薪资单已保存' in text
    assert '2026-12' in text
    with app_ctx.app_context():
        rows = SalaryRecord.query.execution_options(include_deleted=True).filter_by(
            user_id=user_id, period='2026-12').all()
        assert len(rows) == 1
        assert rows[0].is_deleted is False
        assert abs(float(rows[0].allowance) - 10000) < 0.01


def test_save_validation_failure_keeps_preview(app_ctx, client):
    """保存时字段校验失败也应保留预览，便于用户直接修正重试。"""
    with app_ctx.app_context():
        u = User.query.filter_by(username='admin').first()
        user_id = u.id
        db.session.add(SalaryProfile(user_id=user_id, monthly_base=10, hourly_rate=1.5))
        db.session.commit()
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/payroll/records/new')
    resp = client.post('/payroll/records/new', data={
        'csrf_token': token, 'user_id': str(user_id), 'period': '2026-12',
        'overtime_hours': '1', 'allowance': '-1', 'deduction': '0', 'save': '1',
    }, follow_redirects=True)
    text = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert '表单校验失败' in text
    assert '确认保存薪资单' in text
    assert '预览：EMP0001' in text


def test_save_salary_record_two_step(app_ctx, client):
    """生成预览 → 确认保存两步流程：保存后列表应出现该薪资单。"""
    with app_ctx.app_context():
        u = User.query.filter_by(username='admin').first()
        user_id = u.id
        db.session.add(SalaryProfile(user_id=user_id, monthly_base=10, hourly_rate=1.5))
        db.session.commit()
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/payroll/records/new')
    first = client.post('/payroll/records/new', data={
        'csrf_token': token, 'user_id': str(user_id), 'period': '2026-12',
        'overtime_hours': '1', 'allowance': '10000', 'deduction': '0', 'remark': '两步流程',
    }, follow_redirects=True)
    html = first.get_data(as_text=True)
    assert '确认保存薪资单' in html, html[:500]
    # 保存信号用隐藏字段承载，避免全局防重复提交禁用按钮后丢失 name/value
    assert '<input type="hidden" name="save" value="1">' in html
    assert '<button type="submit" class="btn btn-success">确认保存薪资单</button>' in html

    token2 = get_csrf(client, '/payroll/records/new')
    saved = client.post('/payroll/records/new', data={
        'csrf_token': token2, 'save': '1', 'user_id': str(user_id), 'period': '2026-12',
        'overtime_hours': '1', 'allowance': '10000', 'deduction': '0', 'remark': '两步流程',
    }, follow_redirects=True)
    text = saved.get_data(as_text=True)
    assert '薪资单已保存' in text, text[-1500:]
    assert '2026-12' in text, text[-1500:]
    with app_ctx.app_context():
        rec = SalaryRecord.query.filter_by(user_id=user_id, period='2026-12').first()
        assert rec is not None
        assert abs(float(rec.allowance) - 10000) < 0.01
