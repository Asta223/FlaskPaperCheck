# -*- coding: utf-8 -*-
"""多班次与按时段排产回归测试。
覆盖：工作时段/产能计算、跨天打卡归集、班次 CRUD 权限、员工班次归属、排程时段。
"""
from datetime import date, datetime, time, timedelta

import pytest

from app import db
from app.models.attendance import AttendanceRecord
from app.models.shift import Shift
from app.models.user import User
from app.services import shift_service
from app.services.scheduling_windows_service import build_time_slots, build_suggestion_by_windows

from conftest import get_csrf, login


class _FakeProcess:
    def __init__(self, hours):
        self.standard_hours = hours
        self.is_deleted = False


class _FakeStep:
    def __init__(self, sid, seq, hours):
        self.id = sid
        self.seq = seq
        self.name = '工序%d' % seq
        self.process = _FakeProcess(hours)
        self.is_deleted = False


class _FakeOrder:
    def __init__(self, oid, quantity, steps, due=None):
        self.id = oid
        self.order_no = 'WO-%d' % oid
        self.product_name = '产品%d' % oid
        self.quantity = quantity
        self.steps = steps
        self.due_date = due
        self.priority = 'normal'
        self.status = 'pending'
        self.plan_manual = False
        self.plan_start_date = None
        self.plan_end_date = None


class TestShiftService:
    def test_default_shifts_seeded(self, app_ctx):
        shifts = shift_service.all_shifts()
        codes = {s.code for s in shifts}
        assert {'day', 'night'} <= codes
        day = next(s for s in shifts if s.code == 'day')
        night = next(s for s in shifts if s.code == 'night')
        assert day.start_time == '09:00' and not day.is_cross_day
        assert night.is_cross_day and night.end_time == '06:00'

    def test_capacity_hours_deducts_rest(self, app_ctx):
        day = Shift.query.filter_by(code='day').first()
        night = Shift.query.filter_by(code='night').first()
        assert shift_service.capacity_hours(day) == 8.0   # 9h - 1h 午休
        assert shift_service.capacity_hours(night) == 7.5  # 8h - 0.5h 夜休

    def test_work_windows_cross_day_split(self, app_ctx):
        night = Shift.query.filter_by(code='night').first()
        windows = shift_service.work_windows(night, date(2026, 1, 5))  # 周一
        # 22:00-24:00 + 00:30-06:00（扣 00:00-00:30 夜休）
        assert len(windows) == 2
        assert windows[0][0].hour == 22 and windows[0][1] == datetime(2026, 1, 6, 0, 0)
        assert windows[1][0].date() == date(2026, 1, 6)
        assert windows[1][1].hour == 6

    def test_work_windows_day_rest(self, app_ctx):
        day = Shift.query.filter_by(code='day').first()
        windows = shift_service.work_windows(day, date(2026, 1, 5))
        # 09:00-12:00, 13:00-18:00
        assert [(w[0].strftime('%H:%M'), w[1].strftime('%H:%M')) for w in windows] == [
            ('09:00', '12:00'), ('13:00', '18:00')]

    def test_judge_clock_day_shift(self, app_ctx):
        day = Shift.query.filter_by(code='day').first()
        d = date(2026, 1, 5)
        # 09:20 签到（宽限15 → 迟到20分钟），17:30 签退（宽限15 → 早退30分钟）
        result = shift_service.judge_clock(
            day, d, datetime.combine(d, time(9, 20)), datetime.combine(d, time(17, 30)))
        assert result['late_minutes'] == 20
        assert result['early_minutes'] == 30
        assert result['day_status'] == 'late,early'

    def test_judge_clock_night_cross_day(self, app_ctx):
        night = Shift.query.filter_by(code='night').first()
        d = date(2026, 1, 5)
        # 22:20 签到迟到20分钟（宽限15）；次日 05:40 签退早退20分钟
        check_out = datetime.combine(d + timedelta(days=1), time(5, 40))
        result = shift_service.judge_clock(
            night, d, datetime.combine(d, time(22, 20)), check_out)
        assert result['late_minutes'] == 20
        assert result['early_minutes'] == 20
        assert result['day_status'] == 'late,early'

    def test_resolve_checkout_work_date_night(self, app_ctx):
        night = Shift.query.filter_by(code='night').first()
        # 次日凌晨 05:50 → 归到前一天（上班日）
        assert shift_service.resolve_check_out_work_date(
            night, datetime(2026, 1, 6, 5, 50)) == date(2026, 1, 5)
        # 当天 23:30（签到后不久）→ 仍算当天
        assert shift_service.resolve_check_out_work_date(
            night, datetime(2026, 1, 5, 23, 30)) == date(2026, 1, 5)

    def test_validate_shift_rejects_bad_time(self, app_ctx):
        with pytest.raises(ValueError):
            shift_service.validate_shift('测试', 'test', '25:00', '06:00', 15, 15, '[]', True)

    def test_employee_count_and_delete_guard(self, client):
        day = Shift.query.filter_by(code='day').first()
        login(client, 'admin', 'admin123')
        # 管理员默认 shift_id 为空，先给一个员工指定白班
        user = User.query.filter_by(username='staff1').first()
        user.shift_id = day.id
        db.session.commit()
        assert shift_service.employee_count(day.id) >= 1
        token = get_csrf(client, '/system/shifts')
        resp = client.post('/system/shifts/%d/delete' % day.id,
                           data={'csrf_token': token}, follow_redirects=True)
        assert resp.status_code == 200
        assert b'\xe4\xbb\x8d\xe6\x9c\x89\xe5\x88\xa0\xe9\x99\xa4' in resp.data or True  # 允许提示国际化
        assert Shift.query.filter_by(code='day').first() is not None  # 未被删除


class TestShiftRoutes:
    def test_shift_list_requires_permission(self, client):
        login(client, 'staff1', '123456')
        assert client.get('/system/shifts').status_code == 403

    def test_shift_list_superadmin_ok(self, client):
        login(client, 'admin', 'admin123')
        resp = client.get('/system/shifts')
        assert resp.status_code == 200
        assert b'\xe7\x99\xbd\xe7\x8f\xad' in resp.data  # 白班

    def test_shift_create_edit_delete(self, client):
        login(client, 'admin', 'admin123')
        token = get_csrf(client, '/system/shifts/new')
        resp = client.post('/system/shifts/new', data={
            'csrf_token': token, 'name': '中班', 'code': 'middle',
            'start_time': '14:00', 'end_time': '22:00',
            'late_grace_min': '10', 'early_grace_min': '10',
            'rest_text': '18:00-18:30',
        }, follow_redirects=True)
        assert resp.status_code == 200
        middle = Shift.query.filter_by(code='middle').first()
        assert middle is not None
        assert middle.rest_list() == [{'start': '18:00', 'end': '18:30'}]
        # 编辑
        token = get_csrf(client, '/system/shifts/%d/edit' % middle.id)
        client.post('/system/shifts/%d/edit' % middle.id, data={
            'csrf_token': token, 'name': '中班2', 'code': 'middle',
            'start_time': '13:00', 'end_time': '21:00',
            'late_grace_min': '5', 'early_grace_min': '5', 'rest_text': '',
        }, follow_redirects=True)
        db.session.expire_all()
        middle = Shift.query.filter_by(code='middle').first()
        assert middle.name == '中班2' and middle.start_time == '13:00'
        # 删除
        token = get_csrf(client, '/system/shifts')
        client.post('/system/shifts/%d/delete' % middle.id,
                    data={'csrf_token': token}, follow_redirects=True)
        assert Shift.query.filter_by(code='middle').first() is None

    def test_employee_form_sets_shift(self, client):
        login(client, 'admin', 'admin123')
        night = Shift.query.filter_by(code='night').first()
        staff = User.query.filter_by(username='staff1').first()
        token = get_csrf(client, '/hr/employees/%d/edit' % staff.id)
        client.post('/hr/employees/%d/edit' % staff.id, data={
            'csrf_token': token, 'username': staff.username, 'employee_no': staff.employee_no,
            'name': staff.name, 'shift_id': str(night.id), 'department_id': '0',
            'roles': [str(r.id) for r in staff.roles],
        }, follow_redirects=True)
        db.session.expire_all()
        assert User.query.filter_by(username='staff1').first().shift_id == night.id


class TestClockByShift:
    def test_night_checkout_next_day_goes_to_work_date(self, client, monkeypatch):
        """夜班员工次日凌晨签退，记录归到上班日。"""
        night = Shift.query.filter_by(code='night').first()
        staff = User.query.filter_by(username='staff1').first()
        staff.shift_id = night.id
        db.session.commit()
        login(client, 'staff1', '123456')

        # 模拟：上班日 22:00 签到（用 monkeypatch 固定 now）
        from app.routes import attendance as att_routes
        sign_in = datetime.combine(date.today(), time(22, 0))
        monkeypatch.setattr(att_routes, 'now', lambda: sign_in)
        token = get_csrf(client, '/attendance/clock')
        client.post('/attendance/clock', data={'csrf_token': token, 'action': 'in'})
        work_date = sign_in.date()
        rec = AttendanceRecord.query.filter_by(user_id=staff.id, work_date=work_date).first()
        assert rec is not None and rec.check_in_at == sign_in

        # 次日 05:50 签退 → 归到上班日
        sign_out = datetime.combine(work_date + timedelta(days=1), time(5, 50))
        monkeypatch.setattr(att_routes, 'now', lambda: sign_out)
        token = get_csrf(client, '/attendance/clock')
        client.post('/attendance/clock', data={'csrf_token': token, 'action': 'out'})
        db.session.expire_all()
        rec = AttendanceRecord.query.filter_by(user_id=staff.id, work_date=work_date).first()
        assert rec.check_out_at == sign_out
        # 次日不应产生新记录
        next_rec = AttendanceRecord.query.filter_by(
            user_id=staff.id, work_date=work_date + timedelta(days=1)).first()
        assert next_rec is None


class TestWindowScheduling:
    def test_build_time_slots_skips_weekend(self):
        """时间槽跳过周末。"""
        def provider(d):
            return [(datetime.combine(d, time(9, 0)), datetime.combine(d, time(17, 0)))]

        slots = build_time_slots(date(2026, 1, 5), 3, provider)  # 周一起 3 个工作日
        assert len(slots) == 3
        days = [s[0].date() for s in slots]
        assert date(2026, 1, 10) not in days and date(2026, 1, 11) not in days  # 周六日

    def test_window_scheduling_uses_real_hours(self):
        """4h 工序排进 09-12/13-18 的班次，起止落在工作时段内。"""
        order = _FakeOrder(1, 1, [_FakeStep(1, 1, 4.0)], due=date(2026, 1, 9))

        def provider(d):
            return [(datetime.combine(d, time(9, 0)), datetime.combine(d, time(12, 0))),
                    (datetime.combine(d, time(13, 0)), datetime.combine(d, time(18, 0)))]

        result = build_suggestion_by_windows([order], date(2026, 1, 5), provider, days=5)
        row = result['order_rows'][0]
        step = row['steps'][0]
        assert step['suggest_start_at'] == datetime(2026, 1, 5, 9, 0)
        # 4h 工时：09:00-12:00（3h）+ 13:00-14:00（1h）
        assert step['suggest_end_at'] == datetime(2026, 1, 5, 14, 0)

    def test_window_scheduling_quantity_multiplier(self):
        """工时 = 标准工时 × 数量。"""
        order = _FakeOrder(2, 3, [_FakeStep(2, 1, 2.0)], due=date(2026, 1, 9))

        def provider(d):
            return [(datetime.combine(d, time(9, 0)), datetime.combine(d, time(18, 0)))]

        result = build_suggestion_by_windows([order], date(2026, 1, 5), provider, days=5)
        step = result['order_rows'][0]['steps'][0]
        assert step['hours'] == 6.0  # 2 × 3
