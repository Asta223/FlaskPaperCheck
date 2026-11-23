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
