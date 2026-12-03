# -*- coding: utf-8 -*-
"""加班申请单：跨天时长计算、提交/审批流转、数据权限、薪资带入与国际化。"""
from datetime import date, datetime, time

from conftest import get_csrf, login

from app import db
from app.models import Department, OvertimeRequest, User
from app.services.payroll_service import approved_overtime_hours


def _staff():
    return User.query.filter_by(username='staff1').first()


def _leader():
    return User.query.filter_by(username='leader1').first()


def _csrf(client, url, token_name='csrf_token'):
    return get_csrf(client, url)


def test_submit_overtime_with_cross_day_hours(client):
    """夜班 22:00–06:00 按跨天 8 小时落库，初始 pending。"""
    login(client, 'staff1', '123456')
    token = _csrf(client, '/attendance/overtime/new')
    resp = client.post('/attendance/overtime/new', data={
        'csrf_token': token,
        'work_date': '2026-01-05',
        'start_time': '22:00',
        'end_time': '06:00',
        'overtime_type': '工作日',
        'reason': '赶订单',
    }, follow_redirects=True)
    assert resp.status_code == 200
    record = OvertimeRequest.query.filter_by(reason='赶订单').first()
    assert record is not None
    assert record.hours == 8.0
    assert record.work_date == date(2026, 1, 5)
    assert record.status == 'pending'
    assert record.applicant_id == _staff().id
    assert record.department_id == _staff().department_id
    assert '加班申请已提交' in resp.get_data(as_text=True)


def test_overtime_form_rejects_equal_times(client):
    """起止时间相同不合法（服务端拒绝），不产生记录。"""
    login(client, 'staff1', '123456')
    token = _csrf(client, '/attendance/overtime/new')
    client.post('/attendance/overtime/new', data={
        'csrf_token': token,
        'work_date': '2026-01-05',
        'start_time': '09:00',
        'end_time': '09:00',
        'overtime_type': '工作日',
        'reason': '重复时间',
    })
    assert OvertimeRequest.query.filter_by(reason='重复时间').first() is None


def test_pending_overtime_flows_into_approvals(client):
    """提交后在【待我审批 → 加班审批】可见，与请假分栏不混。"""
    staff = _staff()
    record = OvertimeRequest(
        applicant_id=staff.id, department_id=staff.department_id,
        work_date=date(2026, 1, 5), start_time=time(18, 0), end_time=time(21, 0),
        hours=3, overtime_type='工作日', reason='待审加班', status='pending',
        created_at=datetime(2026, 1, 5, 10, 0))
    db.session.add(record)
    db.session.commit()

    login(client, 'leader1', '123456')
    leave_page = client.get('/attendance/leave/approvals').get_data(as_text=True)
    assert '请假审批' in leave_page and '加班审批' in leave_page
    assert '待审加班' not in leave_page  # 默认请假栏不混加班
    ot_page = client.get('/attendance/leave/approvals?kind=overtime').get_data(as_text=True)
    assert '待审加班' in ot_page
    assert '赵员工' in ot_page


def test_leader_can_approve_and_reject_overtime(client):
    """主管批准/驳回后写审批人、时间与意见，重复审批被拒绝。"""
    staff = _staff()
    rec = OvertimeRequest(
        applicant_id=staff.id, department_id=staff.department_id,
        work_date=date(2026, 1, 6), start_time=time(18, 0), end_time=time(20, 0),
        hours=2, overtime_type='工作日', reason='审批测试', status='pending',
        created_at=datetime(2026, 1, 6, 10, 0))
    db.session.add(rec)
    db.session.commit()
    oid = rec.id

    login(client, 'leader1', '123456')
    token = _csrf(client, '/attendance/leave/approvals?kind=overtime')
    resp = client.post('/attendance/overtime/%d/approve' % oid, data={
        'csrf_token': token, 'decision': 'approve', 'approve_comment': '同意加班',
    }, follow_redirects=True)
    assert resp.status_code == 200
    db.session.expire_all()
    updated = db.session.get(OvertimeRequest, oid)
    assert updated.status == 'approved'
    assert updated.approver_id == _leader().id
    assert updated.approved_at is not None and updated.approve_comment == '同意加班'

    token = _csrf(client, '/attendance/leave/approvals?kind=overtime')
    client.post('/attendance/overtime/%d/approve' % oid, data={
        'csrf_token': token, 'decision': 'reject', 'approve_comment': '重复',
    })
    db.session.expire_all()
    assert db.session.get(OvertimeRequest, oid).status == 'approved'


def test_out_of_scope_overtime_approval_403(client):
    """跨部门加班申请不可审批（部门数据权限收窄）。"""
    other = Department.query.filter_by(name='综合部').first()
    staff = _staff()
    rec = OvertimeRequest(
        applicant_id=staff.id, department_id=other.id,
        work_date=date(2026, 1, 7), start_time=time(18, 0), end_time=time(19, 0),
        hours=1, overtime_type='工作日', reason='越权审批', status='pending',
        created_at=datetime(2026, 1, 7, 10, 0))
    db.session.add(rec)
    db.session.commit()

    login(client, 'leader1', '123456')
    token = _csrf(client, '/attendance/leave/approvals?kind=overtime')
    resp = client.post('/attendance/overtime/%d/approve' % rec.id, data={
        'csrf_token': token, 'decision': 'approve', 'approve_comment': '',
    })
    assert resp.status_code == 403
    db.session.expire_all()
    assert db.session.get(OvertimeRequest, rec.id).status == 'pending'


def test_employee_without_approve_permission_cannot_open_approvals(client):
    """普通员工没有加班/请假审批权限，待我审批 403。"""
    login(client, 'staff1', '123456')
    assert client.get('/attendance/leave/approvals').status_code == 403
    assert client.get('/attendance/leave/approvals?kind=overtime').status_code == 403


def test_my_overtime_shows_approved_hours_and_bulk_controls(client):
    """我的加班展示累计已批准小时与批量删除控件。"""
    staff = _staff()
    db.session.add(OvertimeRequest(
        applicant_id=staff.id, department_id=staff.department_id,
        work_date=date(2026, 1, 8), start_time=time(18, 0), end_time=time(20, 30),
        hours=2.5, overtime_type='周末', reason='已批准加班', status='approved',
        created_at=datetime(2026, 1, 8, 10, 0)))
    db.session.commit()

    login(client, 'staff1', '123456')
    html = client.get('/attendance/overtime/list').get_data(as_text=True)
    assert '已批准加班' in html and '2.5' in html
    assert 'bulkForm-overtime_request' in html
    assert '加班申请单' in html


def test_approved_overtime_hours_feed_payroll(client):
    """当月已批准加班小时数可被薪资单自动带入。"""
    staff = _staff()
    db.session.add(OvertimeRequest(
        applicant_id=staff.id, department_id=staff.department_id,
        work_date=date(2026, 1, 9), start_time=time(18, 0), end_time=time(21, 0),
        hours=3, overtime_type='工作日', reason='薪资带入', status='approved',
        created_at=datetime(2026, 1, 9, 10, 0)))
    db.session.add(OvertimeRequest(
        applicant_id=staff.id, department_id=staff.department_id,
        work_date=date(2026, 2, 9), start_time=time(18, 0), end_time=time(20, 0),
        hours=2, overtime_type='工作日', reason='其他月份', status='approved',
        created_at=datetime(2026, 2, 9, 10, 0)))
    db.session.commit()
    assert approved_overtime_hours(staff.id, '2026-01') == 3.0
    assert approved_overtime_hours(staff.id, '2026-02') == 2.0

    from app.models.payroll import SalaryProfile
    if SalaryProfile.query.filter_by(user_id=staff.id).first() is None:
        db.session.add(SalaryProfile(user_id=staff.id, monthly_base=6000, hourly_rate=30))
        db.session.commit()

    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/payroll/records/new')
    resp = client.post('/payroll/records/new', data={
        'csrf_token': token, 'user_id': staff.id, 'period': '2026-01',
        'overtime_hours': 0, 'allowance': 0, 'deduction': 0, 'save': '1',
    }, follow_redirects=True)
    assert resp.status_code == 200
    from app.models.payroll import SalaryRecord
    rec = SalaryRecord.query.filter_by(user_id=staff.id, period='2026-01').first()
    assert rec is not None and rec.overtime_hours == 3.0


def test_overtime_menu_and_i18n(client):
    """菜单授予加班申请权限的角色；英文界面有完整词条。"""
    login(client, 'staff1', '123456')
    html = client.get('/').get_data(as_text=True)
    assert '加班申请单' in html
    login(client, 'admin', 'admin123')
    html = client.get('/?lang=en').get_data(as_text=True)
    assert 'Overtime Request' in html
    assert 'Overtime' in client.get('/attendance/overtime/list?lang=en').get_data(as_text=True)


def test_my_documents_page_tabs_and_buttons(client):
    """我的单据页：页签顺序为我的请假/我的加班/待我审批，两个申请按钮都在。"""
    login(client, 'staff1', '123456')
    html = client.get('/attendance/leave/list').get_data(as_text=True)
    assert '我的单据' in html
    positions = [html.index('>我的请假</a>'), html.index('>我的加班</a>'),
                 html.index('>待我审批</a>')]
    assert positions == sorted(positions)
    assert 'href="/attendance/leave/list?kind=overtime"' in html
    assert 'href="/attendance/leave/new"' in html
    assert 'href="/attendance/overtime/new"' in html


def test_my_overtime_tab_shows_own_records(client):
    """我的加班页签展示本人申请与累计已批准小时，而非审批人视图。"""
    staff = _staff()
    db.session.add(OvertimeRequest(
        applicant_id=staff.id, department_id=staff.department_id,
        work_date=date(2026, 1, 10), start_time=time(18, 0), end_time=time(20, 30),
        hours=2.5, overtime_type='工作日', reason='页签加班记录', status='approved',
        created_at=datetime(2026, 1, 10, 10, 0)))
    db.session.commit()

    login(client, 'staff1', '123456')
    html = client.get('/attendance/leave/list?kind=overtime').get_data(as_text=True)
    assert '页签加班记录' in html and '2.5' in html
    assert '累计已批准加班' in html
    assert 'bulkForm-overtime_request' in html
    assert 'class="nav-link active" href="/attendance/leave/list?kind=overtime"' in html
    assert 'otApproveForm-' not in html  # 本人视图不带审批按钮


def test_workbench_approval_entry_is_unified(client):
    """工作台入口改为待我审批（兼顾请假/加班），点击进入审批页签。"""
    login(client, 'leader1', '123456')
    html = client.get('/').get_data(as_text=True)
    assert '待我审批' in html
    assert '待我审批请假' not in html
    assert 'href="/attendance/leave/approvals"' in html
    assert '我的单据' in html
    assert '我的请假' not in html
