"""考勤路由：打卡（含迟到判定落库）、个人记录、月度统计、部门汇总、请假/加班申请与审批。

数据权限按部门过滤；写操作（审批）显式校验目标部门在管辖范围内，否则 403。
"""
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.forms.attendance import ClockForm
from app.forms.leave import LeaveApplyForm, LeaveApproveForm
from app.forms.overtime import OvertimeApplyForm, OvertimeApproveForm
from app.models.attendance import AttendanceRecord
from app.models.leave import LeaveRequest
from app.models.overtime import OvertimeRequest
from app.models.org import Department
from app.models.user import User
from app.services import attendance_service
from app.services.bulk_delete_service import register_bulk_delete
from app.services.log_service import log_operation
from app.services.soft_delete_service import mark_deleted
from app.utils.data_scope import apply_dept_scope, visible_department_ids
from app.utils.pagination import paginate_items, paginate_latest
from app.utils.permissions import has_permission, permission_required
from app.utils.time_utils import now, today

bp = Blueprint('attendance', __name__, url_prefix='/attendance')


# 数据权限单一出口

def base_user_query():
    """可选员工 query：注入部门数据权限。"""
    return apply_dept_scope(User.query.filter_by(is_active=True), User.department_id, current_user)


def base_attendance_query():
    """打卡记录 query：按记录所属人的部门注入数据权限。"""
    query = AttendanceRecord.query
    scope = visible_department_ids(current_user)
    if scope is None:
        return query
    # 通过 user_id IN (SELECT id FROM users WHERE department_id IN scope) 收窄
    allowed_ids = db.session.query(User.id).filter(User.department_id.in_(scope or [-1]))
    return query.filter(AttendanceRecord.user_id.in_(allowed_ids))


def _overtime_hours(start_time, end_time) -> float:
    """加班时长：结束 ≤ 开始视为跨天到次日，服务端计算并保留 2 位。"""
    base = date(2000, 1, 1)
    start = datetime.combine(base, start_time)
    end = datetime.combine(base, end_time)
    if end <= start:
        end += timedelta(days=1)
    return round((end - start).total_seconds() / 3600.0, 2)


@bp.route('/clock', methods=['GET', 'POST'])
@login_required
@permission_required('attendance.clock')
def clock():
    """签到/签退大按钮（重复点击幂等）；按员工班次判定，跨天夜班签退归到上班日。"""
    from app.services import shift_service
    form = ClockForm()
    shift = shift_service.get_shift(user=current_user)
    work_date = today()
    record = AttendanceRecord.query.filter_by(user_id=current_user.id,
                                              work_date=work_date).first()
    if form.validate_on_submit():
        action = request.form.get('action', 'in')
        current_time = now()
        if action == 'in':
            record = AttendanceRecord.query.filter_by(user_id=current_user.id,
                                                      work_date=work_date).first()
            if record is None:
                record = AttendanceRecord(user_id=current_user.id, work_date=work_date,
                                          check_in_at=current_time)
                db.session.add(record)
                attendance_service.evaluate_record(record)
                db.session.commit()
                flash('签到成功：%s' % record.check_in_at.strftime('%H:%M:%S'), 'success')
            elif record.check_in_at is None:
                record.check_in_at = current_time
                attendance_service.evaluate_record(record)
                db.session.commit()
                flash('签到成功：%s' % record.check_in_at.strftime('%H:%M:%S'), 'success')
            else:
                flash('今日已签到，无需重复操作', 'info')
        else:  # out：跨天夜班凌晨签退归到上班日
            target_date = shift_service.resolve_check_out_work_date(shift, current_time)
            record = AttendanceRecord.query.filter_by(user_id=current_user.id,
                                                      work_date=target_date).first()
            if record is None or record.check_in_at is None:
                flash('请先签到再签退', 'warning')
            elif record.check_out_at is None:
                record.check_out_at = current_time
                attendance_service.evaluate_record(record)
                db.session.commit()
                flash('签退成功：%s（归属班次日期 %s）'
                      % (record.check_out_at.strftime('%H:%M:%S'), target_date.isoformat()),
                      'success')
            else:
                flash('今日已签退', 'info')
        return redirect(url_for('attendance.clock'))

    recent = (base_attendance_query().filter_by(user_id=current_user.id)
              .order_by(AttendanceRecord.work_date.desc()).limit(10).all())
    return render_template('attendance/clock.html', form=form, record=record,
                           work_date=work_date, recent=recent, shift=shift)


@bp.route('/records')
@login_required
@permission_required('attendance.view')
def records():
    """个人打卡记录（view_all 可查看指定员工，但受数据权限收窄）。"""
    target_user = current_user
    if has_permission(current_user, 'attendance.view_all'):
        user_id = request.args.get('user_id', type=int)
        if user_id:
            candidate = db.session.get(User, user_id)
            # 数据权限收窄：目标必须落在可见部门内（superadmin 豁免）
            if candidate and _user_in_scope(candidate):
                target_user = candidate
    pagination = paginate_latest(base_attendance_query().filter_by(user_id=target_user.id),
                                 AttendanceRecord)
    can_select = has_permission(current_user, 'attendance.view_all')
    users = base_user_query().order_by(User.employee_no).all() if can_select else []
    return render_template('attendance/records.html', pagination=pagination,
                           target_user=target_user, can_select=can_select, users=users)


@register_bulk_delete('attendance_record', permission='attendance.view', label='打卡记录')
def _delete_attendance_record(record_id):
    """打卡记录软删除统一 handler：单条路由与批量删除共用。"""
    rec = db.get_or_404(AttendanceRecord, record_id)
    if rec.user_id != current_user.id:
        owner = db.session.get(User, rec.user_id)
        if not has_permission(current_user, 'attendance.view_all') or not _user_in_scope(owner):
            abort(403)
    date_str = rec.work_date.isoformat()
    owner_name = db.session.get(User, rec.user_id).display_name()
    mark_deleted(rec, module='attendance', target_type='attendance_record',
                 summary='删除 %s 的 %s 打卡记录，可在回收站恢复' % (owner_name, date_str))
    return True, '%s 的打卡记录已删除，可在回收站恢复' % date_str


@bp.route('/records/<int:record_id>/delete', methods=['POST'])
@login_required
@permission_required('attendance.view')
def record_delete(record_id):
    """软删除打卡记录：本人可删，主管可删管辖范围内员工的记录，回收站可恢复。"""
    owner_id = db.get_or_404(AttendanceRecord, record_id).user_id
    ok, message = _delete_attendance_record(record_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('attendance.records', user_id=owner_id))


def _user_in_scope(user) -> bool:
    """用户是否落在当前用户数据权限范围内（superadmin 或不收窄时放行）。"""
    scope = visible_department_ids(current_user)
    if scope is None:
        return True
    return user.department_id in scope


@bp.route('/monthly')
@login_required
@permission_required('attendance.view')
def monthly():
    """月度统计：个人视图 + 主管视角部门汇总（数据权限收窄）。"""
    year = request.args.get('year', today().year, type=int)
    month = request.args.get('month', today().month, type=int)
    can_view_all = has_permission(current_user, 'attendance.view_all')

    user_id = request.args.get('user_id', type=int)
    dept_id = request.args.get('dept_id', type=int)
    target_user = current_user
    if can_view_all and user_id:
        candidate = db.session.get(User, user_id)
        if candidate and _user_in_scope(candidate):
            target_user = candidate

    stats = attendance_service.monthly_stats(target_user, year, month)
    detail_pagination = paginate_items(stats['records'], page_param='detail_page',
                                       per_page_param='detail_per_page')

    # 部门汇总（view_all 或 attendance.summary.view，均受数据权限收窄）
    dept_rows = None
    can_summary = can_view_all or has_permission(current_user, 'attendance.summary.view')
    depts = []
    if can_summary:
        scope = visible_department_ids(current_user)
        dept_q = Department.query.filter_by(is_active=True)
        if scope is not None:
            dept_q = dept_q.filter(Department.id.in_(scope or [-1]))
        depts = dept_q.order_by(Department.sort_order).all()
        if dept_id:
            # 篡改的 dept_id 不在管辖范围 → 静默收窄为空，不报错、不越权
            allowed_dept_ids = {d.id for d in depts}
            if dept_id in allowed_dept_ids:
                members = (base_user_query().filter(User.department_id == dept_id)
                           .order_by(User.employee_no).all())
            else:
                members = []
            dept_rows = attendance_service.department_summary(members, year, month)
        return render_template('attendance/monthly.html', stats=stats, year=year, month=month,
                               can_view_all=can_view_all, can_summary=can_summary,
                               depts=depts, dept_id=dept_id, dept_rows=dept_rows,
                               target_user=target_user, users=_selectable_users(),
                               detail_pagination=detail_pagination)
    return render_template('attendance/monthly.html', stats=stats, year=year, month=month,
                           can_view_all=False, can_summary=False, depts=[], dept_id=None,
                           dept_rows=None, target_user=target_user, users=[],
                           detail_pagination=detail_pagination)


def _selectable_users():
    """view_all 用户可选择的员工下拉（数据权限收窄）。"""
    return base_user_query().order_by(User.employee_no).all()


@bp.route('/export/csv')
@login_required
@permission_required('system.export')
def export_csv():
    """导出考勤汇总 CSV：复用数据权限收窄 + 当前年月/部门筛选。"""
    from app.services.csv_specs import ATTENDANCE_HEADERS
    from app.services.export_service import guard_export_or_redirect, export_csv as _export_csv

    year = request.args.get('year', today().year, type=int)
    month = request.args.get('month', today().month, type=int)
    dept_id = request.args.get('dept_id', type=int)

    members = base_user_query().order_by(User.employee_no)
    if dept_id:
        scope = visible_department_ids(current_user)
        allowed = None if scope is None else set(scope or [])
        if allowed is None or dept_id in allowed:
            members = members.filter(User.department_id == dept_id)
        else:
            members = members.filter(db.false())

    rows = []
    for member in members.all():
        stats = attendance_service.monthly_stats(member, year, month)
        for rec in stats['records']:
            rows.append([
                member.department.name if member.department else '',
                member.display_name(),
                rec.work_date.strftime('%Y-%m-%d'),
                rec.check_in_at.strftime('%Y-%m-%d %H:%M') if rec.check_in_at else '',
                rec.check_out_at.strftime('%Y-%m-%d %H:%M') if rec.check_out_at else '',
                rec.day_status_labels,
                rec.late_minutes or 0,
                rec.early_leave_minutes or 0,
            ])
    guard = guard_export_or_redirect(rows, 'attendance.monthly', year=year, month=month)
    if guard is not None:
        return guard

    log_operation(module='attendance', action='export', target_type='attendance',
                  summary='导出考勤 %d-%02d 部门%s，共%d行' % (
                      year, month, dept_id or '全部', len(rows)))
    db.session.commit()
    return _export_csv(ATTENDANCE_HEADERS, rows, 'attendance_%d%02d' % (year, month))


@bp.route('/leave/new', methods=['GET', 'POST'])
@login_required
@permission_required('attendance.leave.apply')
def leave_new():
    """提交请假申请：申请人/部门自动带入，状态 pending。"""
    form = LeaveApplyForm()
    if form.validate_on_submit():
        start_at, end_at = form.start_at.data, form.end_at.data
        if end_at <= start_at:
            form.end_at.errors.append('结束时间必须晚于开始时间')
        else:
            days = round((end_at - start_at).total_seconds() / 86400.0, 4)
            leave_rec = LeaveRequest(
                applicant_id=current_user.id,
                department_id=current_user.department_id,
                leave_type=form.leave_type.data,
                start_at=start_at,
                end_at=end_at,
                days=days,
                reason=form.reason.data.strip(),
                status='pending',
                created_at=now(),
            )
            db.session.add(leave_rec)
            db.session.commit()
            flash('请假申请已提交，等待审批', 'success')
            return redirect(url_for('attendance.leave_list'))
    return render_template('attendance/leave_form.html', form=form)


@bp.route('/leave/list')
@login_required
def leave_list():
    """我的单据：本人请假与加班统一入口，?kind=leave|overtime 切换页签。"""
    kind = request.args.get('kind', 'leave')
    if kind not in ('leave', 'overtime'):
        kind = 'leave'
    if kind == 'overtime':
        if not has_permission(current_user, 'attendance.overtime.apply'):
            abort(403)
        pagination = paginate_latest(
            OvertimeRequest.query.filter_by(applicant_id=current_user.id), OvertimeRequest)
        approved_hours = db.session.query(func.coalesce(func.sum(OvertimeRequest.hours), 0)).filter(
            OvertimeRequest.applicant_id == current_user.id,
            OvertimeRequest.status == 'approved',
        ).scalar()
        return render_template('attendance/leave_list.html', pagination=pagination,
                               view='mine', kind='overtime',
                               approved_hours=round(float(approved_hours or 0), 2),
                               status_labels=OvertimeRequest.STATUS_LABELS)
    if not has_permission(current_user, 'attendance.leave.apply'):
        abort(403)
    pagination = paginate_latest(LeaveRequest.query.filter_by(applicant_id=current_user.id),
                                 LeaveRequest)
    return render_template('attendance/leave_list.html', pagination=pagination,
                           view='mine', kind='leave', status_labels=LeaveRequest.STATUS_LABELS)


@bp.route('/leave/approvals')
@login_required
def leave_approvals():
    """待我审批：请假与加班两类 pending 申请同页分栏，均按本部门（含子部门）收窄。

    权限：请假审批与加班审批任一即可进入；只有加班审批权限时自动落到加班栏。
    """
    can_leave = has_permission(current_user, 'attendance.leave.approve')
    can_overtime = has_permission(current_user, 'attendance.overtime.approve')
    if not (can_leave or can_overtime):
        abort(403)

    kind = request.args.get('kind', 'leave')
    if kind not in ('leave', 'overtime'):
        kind = 'leave'
    if kind == 'leave' and not can_leave and can_overtime:
        return redirect(url_for('attendance.leave_approvals', kind='overtime'))
    if kind == 'overtime' and not can_overtime:
        abort(403)

    scope = visible_department_ids(current_user)
    pagination = None
    overtime_pagination = None
    if kind == 'leave':
        query = LeaveRequest.query.filter_by(status='pending')
        if scope is not None:
            query = query.filter(LeaveRequest.department_id.in_(scope or [-1]))
        pagination = paginate_latest(query, LeaveRequest)
    else:
        query = OvertimeRequest.query.filter_by(status='pending')
        if scope is not None:
            query = query.filter(OvertimeRequest.department_id.in_(scope or [-1]))
        overtime_pagination = paginate_latest(
            query, OvertimeRequest, page_param='ot_page', per_page_param='ot_per_page')

    return render_template('attendance/leave_list.html',
                           pagination=pagination, overtime_pagination=overtime_pagination,
                           view='approvals', kind=kind,
                           can_leave=can_leave, can_overtime=can_overtime,
                           status_labels=LeaveRequest.STATUS_LABELS,
                           overtime_status_labels=OvertimeRequest.STATUS_LABELS,
                           approve_form=LeaveApproveForm(),
                           overtime_approve_form=OvertimeApproveForm())


@bp.route('/leave/<int:leave_id>/approve', methods=['POST'])
@login_required
@permission_required('attendance.leave.approve')
def leave_approve(leave_id):
    """审批请假：批准/驳回（单级终态）。目标不在管辖部门或非法决策 → 403/拒绝。"""
    leave_rec = db.get_or_404(LeaveRequest, leave_id)
    scope = visible_department_ids(current_user)
    if scope is not None and leave_rec.department_id not in scope:
        abort(403)
    if leave_rec.status != 'pending':
        flash('该申请已处理，不能重复审批', 'warning')
        return redirect(url_for('attendance.leave_approvals'))

    form = LeaveApproveForm()
    decision = request.form.get('decision', '')
    if decision not in ('approve', 'reject'):
        abort(400)
    if not form.validate_on_submit():
        flash('审批意见格式不正确', 'danger')
        return redirect(url_for('attendance.leave_approvals'))

    leave_rec.status = 'approved' if decision == 'approve' else 'rejected'
    leave_rec.approver_id = current_user.id
    leave_rec.approved_at = now()
    leave_rec.approve_comment = form.approve_comment.data or ''
    log_operation(module='attendance', action='approve', target_type='leave_request',
                  target_id=leave_rec.id,
                  summary='%s请假申请#%s（%s）' % (
                      '批准' if decision == 'approve' else '驳回',
                      leave_rec.id, leave_rec.applicant.display_name()))
    db.session.commit()
    flash('已%s' % ('批准' if decision == 'approve' else '驳回'), 'success')
    return redirect(url_for('attendance.leave_approvals'))


@register_bulk_delete('leave_request', permission='attendance.leave.apply', label='请假申请')
def _delete_leave_request(leave_id):
    """请假申请软删除统一 handler：单条路由与批量删除共用。"""
    leave_rec = db.get_or_404(LeaveRequest, leave_id)
    applicant = db.session.get(User, leave_rec.applicant_id)
    allowed = leave_rec.applicant_id == current_user.id or (
        has_permission(current_user, 'attendance.leave.approve')
        and applicant is not None and _user_in_scope(applicant)
    )
    if not allowed:
        abort(403)
    lid = leave_rec.id
    applicant_name = applicant.display_name() if applicant else '未知员工'
    mark_deleted(leave_rec, module='attendance', target_type='leave_request',
                 summary='删除 %s 的请假申请#%s，可在回收站恢复' % (applicant_name, lid))
    return True, '请假申请 #%s 已删除，可在回收站恢复' % lid


@bp.route('/leave/<int:leave_id>/delete', methods=['POST'])
@login_required
@permission_required('attendance.leave.apply')
def leave_delete(leave_id):
    """软删除请假申请：申请人本人可删；审批人可删管辖范围内的申请，回收站可恢复。"""
    ok, message = _delete_leave_request(leave_id)
    flash(message, 'success' if ok else 'danger')
    # 审批人从待办页删除则回待办页；本人删除则回我的单据
    from_approvals = request.referrer and '/leave/approvals' in request.referrer
    return redirect(url_for('attendance.leave_approvals' if from_approvals
                            else 'attendance.leave_list'))


# ---------------- 加班申请单 ----------------

@bp.route('/overtime/new', methods=['GET', 'POST'])
@login_required
@permission_required('attendance.overtime.apply')
def overtime_new():
    """提交加班申请：日期/时段/类型/事由，时长服务端计算，状态 pending。"""
    form = OvertimeApplyForm()
    if form.validate_on_submit():
        hours = _overtime_hours(form.start_time.data, form.end_time.data)
        if hours <= 0:
            form.end_time.errors.append('加班时长必须大于 0')
        else:
            record = OvertimeRequest(
                applicant_id=current_user.id,
                department_id=current_user.department_id,
                work_date=form.work_date.data,
                start_time=form.start_time.data,
                end_time=form.end_time.data,
                hours=hours,
                overtime_type=form.overtime_type.data,
                reason=form.reason.data.strip(),
                status='pending',
                created_at=now(),
            )
            db.session.add(record)
            db.session.commit()
            flash('加班申请已提交，等待审批', 'success')
            return redirect(url_for('attendance.overtime_list'))
    return render_template('attendance/overtime_form.html', form=form)


@bp.route('/overtime/list')
@login_required
@permission_required('attendance.overtime.apply')
def overtime_list():
    """我的加班：本人全部申请 + 已批准小时数汇总。"""
    query = OvertimeRequest.query.filter_by(applicant_id=current_user.id)
    pagination = paginate_latest(query, OvertimeRequest)
    approved_hours = db.session.query(func.coalesce(func.sum(OvertimeRequest.hours), 0)).filter(
        OvertimeRequest.applicant_id == current_user.id,
        OvertimeRequest.status == 'approved',
    ).scalar()
    return render_template('attendance/overtime_list.html', pagination=pagination,
                           approved_hours=round(float(approved_hours or 0), 2),
                           status_labels=OvertimeRequest.STATUS_LABELS)


@bp.route('/overtime/<int:overtime_id>/approve', methods=['POST'])
@login_required
@permission_required('attendance.overtime.approve')
def overtime_approve(overtime_id):
    """审批加班：批准/驳回（单级终态），越部门 403，重复处理拒绝。"""
    record = db.get_or_404(OvertimeRequest, overtime_id)
    scope = visible_department_ids(current_user)
    if scope is not None and record.department_id not in scope:
        abort(403)
    if record.status != 'pending':
        flash('该申请已处理，不能重复审批', 'warning')
        return redirect(url_for('attendance.leave_approvals', kind='overtime'))

    form = OvertimeApproveForm()
    decision = request.form.get('decision', '')
    if decision not in ('approve', 'reject'):
        abort(400)
    if not form.validate_on_submit():
        flash('审批意见格式不正确', 'danger')
        return redirect(url_for('attendance.leave_approvals', kind='overtime'))

    record.status = 'approved' if decision == 'approve' else 'rejected'
    record.approver_id = current_user.id
    record.approved_at = now()
    record.approve_comment = form.approve_comment.data or ''
    log_operation(module='attendance', action='approve', target_type='overtime_request',
                  target_id=record.id,
                  summary='%s加班申请#%s（%s）' % (
                      '批准' if decision == 'approve' else '驳回',
                      record.id, record.applicant.display_name()))
    db.session.commit()
    flash('已%s' % ('批准' if decision == 'approve' else '驳回'), 'success')
    return redirect(url_for('attendance.leave_approvals', kind='overtime'))


@register_bulk_delete('overtime_request', permission='attendance.overtime.apply', label='加班申请')
def _delete_overtime_request(overtime_id):
    """加班申请软删除统一 handler：单条与批量删除共用。"""
    record = db.get_or_404(OvertimeRequest, overtime_id)
    applicant = db.session.get(User, record.applicant_id)
    allowed = record.applicant_id == current_user.id or (
        has_permission(current_user, 'attendance.overtime.approve')
        and applicant is not None and _user_in_scope(applicant)
    )
    if not allowed:
        abort(403)
    oid = record.id
    applicant_name = applicant.display_name() if applicant else '未知员工'
    mark_deleted(record, module='attendance', target_type='overtime_request',
                 summary='删除 %s 的加班申请#%s，可在回收站恢复' % (applicant_name, oid))
    return True, '加班申请 #%s 已删除，可在回收站恢复' % oid


@bp.route('/overtime/<int:overtime_id>/delete', methods=['POST'])
@login_required
@permission_required('attendance.overtime.apply')
def overtime_delete(overtime_id):
    """软删除加班申请：本人可删，审批人可删管辖范围内的申请。"""
    ok, message = _delete_overtime_request(overtime_id)
    flash(message, 'success' if ok else 'danger')
    from_approvals = request.referrer and '/approvals' in request.referrer
    return redirect(url_for('attendance.leave_approvals', kind='overtime') if from_approvals
                    else url_for('attendance.overtime_list'))

