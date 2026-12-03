# -*- coding: utf-8 -*-
"""软件授权后台：查看授权状态、机器码、导入许可、分期登记与结清换永久。"""
import json

from flask import Blueprint, Response, flash, redirect, request, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app import db
from app.forms.license import LicenseImportForm, LicensePaymentForm
from app.services.license_service import (LicenseError, current_license, current_status,
                                          import_license, machine_fingerprint,
                                          record_payment, convert_to_perpetual)
from app.utils.i18n_context import t
from app.utils.permissions import permission_required

bp = Blueprint('license', __name__, url_prefix='/system/license')


@bp.route('/')
@login_required
@permission_required('system.license.view')
def status():
    """授权状态总览。"""
    return _render_status()


def _render_status():
    from flask import render_template
    rec = current_license()
    return render_template('license/status.html',
                           status=current_status(), license=rec,
                           import_form=LicenseImportForm(),
                           payment_form=LicensePaymentForm(),
                           payments=(rec.payments if rec else []))


@bp.route('/machine')
@login_required
@permission_required('system.license.view')
def machine_code():
    """下载服务器机器码，交实施方签发许可文件。"""
    body = 'FACTORY-MGMT MACHINE CODE\n%s\n' % machine_fingerprint()
    return Response(body, mimetype='text/plain; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename=machine_code.txt'})


@bp.route('/import', methods=['POST'])
@login_required
@permission_required('system.license.manage')
def import_file():
    """导入签发方提供的 JSON 许可文件。"""
    form = LicenseImportForm()
    if not form.validate_on_submit():
        flash(t('许可文件上传失败：') + '；'.join(
            message for messages in form.errors.values() for message in messages), 'danger')
        return redirect(url_for('license.status'))
    upload = form.license_file.data
    try:
        upload.seek(0)
        data = json.loads(upload.read().decode('utf-8-sig'))
        import_license(data, operator_id=current_user.id)
    except (LicenseError, ValueError, UnicodeDecodeError, OSError) as exc:
        flash(t('许可导入失败：') + str(exc), 'danger')
    else:
        flash(t('许可导入成功，授权状态已更新'), 'success')
    return redirect(url_for('license.status'))


@bp.route('/payment', methods=['POST'])
@login_required
@permission_required('system.license.manage')
def record_payment_view():
    """登记一期分期付款。"""
    form = LicensePaymentForm()
    rec = current_license()
    if not form.validate_on_submit():
        flash(t('付款登记失败：') + '；'.join(
            message for messages in form.errors.values() for message in messages), 'danger')
        return redirect(url_for('license.status'))
    try:
        record_payment(rec.id if rec else 0, form.period.data, float(form.amount.data),
                       operator_id=current_user.id, remark=form.remark.data)
    except LicenseError as exc:
        flash(t('付款登记失败：') + str(exc), 'danger')
    else:
        flash(t('付款已登记'), 'success')
        if rec and rec.payment_mode == 'installment' and (
                float(rec.paid_amount or 0) + 0.001 >= float(rec.total_amount or 0)):
            flash(t('分期款项已结清，可将其替换为永久授权'), 'info')
    return redirect(url_for('license.status'))


@bp.route('/perpetual', methods=['POST'])
@login_required
@permission_required('system.license.manage')
def convert_perpetual_view():
    """结清后把按月授权替换为永久授权（保留业务数据）。"""
    try:
        convert_to_perpetual(operator_id=current_user.id)
    except LicenseError as exc:
        flash(t('换发永久授权失败：') + str(exc), 'danger')
    else:
        flash(t('已换发永久授权，系统功能不再受到期日限制'), 'success')
    return redirect(url_for('license.status'))
