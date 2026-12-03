"""薪资路由：薪资档案 CRUD、月度薪资单生成/查看/软删。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from app import db
from app.forms.payroll import (
    SalaryProfileForm, SalaryRecordForm, fill_employee_choices,
)
from app.models.payroll import SalaryProfile, SalaryRecord
from app.models.user import User
from app.services.log_service import log_operation
from app.services.bulk_delete_service import register_bulk_delete
from app.services.payroll_service import (
    PayrollServiceError, approved_overtime_hours, calculate_salary, upsert_record,
)
from app.services.soft_delete_service import mark_deleted
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required
from app.utils.time_utils import now

bp = Blueprint('payroll', __name__, url_prefix='/payroll')


@bp.route('/profiles')
@login_required
@permission_required('payroll.view')
def profile_list():
    from app.forms.payroll import SalaryProfileForm
    pagination = paginate_latest(SalaryProfile.query, SalaryProfile)
    form = SalaryProfileForm()
    fill_employee_choices(form)
    return render_template('payroll/profile_list.html', pagination=pagination, form=form)


@bp.route('/profiles/new', methods=['POST'])
@login_required
@permission_required('payroll.manage')
def profile_new():
    form = SalaryProfileForm()
    fill_employee_choices(form)
    if not form.validate_on_submit():
        flash('薪资档案表单校验失败', 'danger')
        return redirect(url_for('payroll.profile_list'))
    if SalaryProfile.query.filter_by(user_id=form.user_id.data).first():
        flash('该员工已有薪资档案，请直接编辑', 'warning')
        return redirect(url_for('payroll.profile_list'))
    profile = SalaryProfile(
        user_id=form.user_id.data, monthly_base=form.monthly_base.data,
        hourly_rate=form.hourly_rate.data, remark=(form.remark.data or '').strip(),
        updated_by=current_user.id, updated_at=now(),
    )
    db.session.add(profile)
    log_operation(module='payroll', action='create', target_type='salary_profile',
                  target_id=0, summary='创建薪资档案 user#%s 月薪 %s' % (
                      profile.user_id, profile.monthly_base), operator_id=current_user.id)
    db.session.commit()
    flash('薪资档案已创建', 'success')
    return redirect(url_for('payroll.profile_list'))


@bp.route('/profiles/<int:profile_id>/edit', methods=['POST'])
@login_required
@permission_required('payroll.manage')
def profile_edit(profile_id):
    profile = db.get_or_404(SalaryProfile, profile_id)
    form = SalaryProfileForm(obj=profile)
    fill_employee_choices(form)
    if not form.validate_on_submit():
        flash('薪资档案表单校验失败', 'danger')
        return redirect(url_for('payroll.profile_list'))
    profile.monthly_base = form.monthly_base.data
    profile.hourly_rate = form.hourly_rate.data
    profile.remark = (form.remark.data or '').strip()
    profile.updated_by = current_user.id
    profile.updated_at = now()
    db.session.commit()
    flash('薪资档案已保存', 'success')
    return redirect(url_for('payroll.profile_list'))


@register_bulk_delete('salary_profile', permission='payroll.manage', label='薪资档案')
def _delete_salary_profile(profile_id):
    """薪资档案软删除统一 handler：单条路由与批量删除共用。"""
    profile = db.get_or_404(SalaryProfile, profile_id)
    mark_deleted(profile, module='payroll', target_type='salary_profile',
                 operator_id=current_user.id, summary='删除薪资档案 user#%s' % profile.user_id)
    return True, '薪资档案已删除（可在回收站恢复）'


@bp.route('/profiles/<int:profile_id>/delete', methods=['POST'])
@login_required
@permission_required('payroll.manage')
def profile_delete(profile_id):
    ok, message = _delete_salary_profile(profile_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('payroll.profile_list'))


@bp.route('/records')
@login_required
@permission_required('payroll.view')
def record_list():
    period = (request.args.get('period') or '').strip()
    query = SalaryRecord.query
    if period:
        query = query.filter(SalaryRecord.period == period)
    pagination = paginate_latest(query, SalaryRecord)
    periods = [r[0] for r in db.session.query(SalaryRecord.period).distinct().all() if r[0]]
    periods.sort(reverse=True)
    return render_template('payroll/record_list.html', pagination=pagination, period=period,
                           periods=periods)


def _build_salary_preview(form):
    """按提交参数重算预览（不写库）：返回 (preview, 错误文案, 自动带入提示)。"""
    user = db.session.get(User, form.user_id.data)
    profile = SalaryProfile.query.filter_by(user_id=form.user_id.data).first()
    period = (form.period.data or '').strip()
    if user is None or profile is None:
        return None, '请选择员工并确认其薪资档案已建立', None
    try:
        manual_ot = form.overtime_hours.data or 0
        approved_ot = approved_overtime_hours(user.id, period)
        note = None
        if manual_ot == 0 and approved_ot > 0:
            overtime_hours = approved_ot
            note = '已自动带入 %s 月已批准加班 %s 小时（手工填写可覆盖）' % (period, approved_ot)
        else:
            overtime_hours = manual_ot
        preview = calculate_salary(
            user.id, period, profile,
            overtime_hours=overtime_hours,
            allowance=form.allowance.data or 0,
            deduction=form.deduction.data or 0,
        )
        preview['employee_name'] = '%s %s' % (user.employee_no, user.name)
        return preview, None, note
    except PayrollServiceError as exc:
        return None, str(exc), None


@bp.route('/records/new', methods=['GET', 'POST'])
@login_required
@permission_required('payroll.manage')
def record_new():
    form = SalaryRecordForm()
    fill_employee_choices(form)
    preview = None
    if request.method == 'POST':
        valid = form.validate_on_submit()
        if not valid:
            flash('薪资单表单校验失败，请检查输入后重试', 'danger')
        # 与成本重算一致：任何 POST 都按提交参数重算预览，失败也保留结果供用户修正。
        preview, error, note = _build_salary_preview(form)
        if error:
            flash(error, 'danger')
        elif note:
            flash(note, 'info')
        if valid and preview is not None and 'save' in request.form:
            existing = (SalaryRecord.query.execution_options(include_deleted=True)
                        .filter_by(user_id=form.user_id.data,
                                   period=preview['period']).first())
            action = ('restore' if existing is not None and existing.is_deleted
                      else 'create' if existing is None else 'update')
            upsert_record(preview, current_user.id, (form.remark.data or '').strip())
            log_operation(module='payroll', action=action,
                          target_type='salary_record', target_id=0,
                          summary='%s %s 薪资单：实发 ¥%s' % (
                              preview['employee_name'], preview['period'], preview['net_pay']),
                          operator_id=current_user.id)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash('保存失败：该员工该月份薪资单已存在，请返回列表刷新后重试', 'danger')
            else:
                flash('%s %s 薪资单已保存' % (
                    preview['employee_name'], preview['period']), 'success')
                return redirect(url_for('payroll.record_list', period=preview['period']))
    else:
        form.period.data = now().strftime('%Y-%m')
    return render_template('payroll/record_form.html', form=form, preview=preview)


@bp.route('/records/<int:record_id>')
@login_required
@permission_required('payroll.view')
def record_detail(record_id):
    record = db.get_or_404(SalaryRecord, record_id)
    return render_template('payroll/record_detail.html', record=record)


@register_bulk_delete('salary_record', permission='payroll.manage', label='薪资单')
def _delete_salary_record(record_id):
    """薪资单软删除统一 handler：单条路由与批量删除共用。"""
    record = db.get_or_404(SalaryRecord, record_id)
    mark_deleted(record, module='payroll', target_type='salary_record',
                 operator_id=current_user.id,
                 summary='删除薪资单 user#%s %s' % (record.user_id, record.period))
    return True, '薪资单已删除（可在回收站恢复）'


@bp.route('/records/<int:record_id>/delete', methods=['POST'])
@login_required
@permission_required('payroll.manage')
def record_delete(record_id):
    period = db.get_or_404(SalaryRecord, record_id).period
    ok, message = _delete_salary_record(record_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('payroll.record_list', period=period))
