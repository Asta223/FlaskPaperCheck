# -*- coding: utf-8 -*-
"""自定义报表路由：定义维护、执行预览与 CSV 导出。"""
from flask import (Blueprint, Response, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required

from app import db
from app.forms.report import CustomReportForm
from app.models.report import CustomReport
from app.services import report_service
from app.services.log_service import log_operation
from app.services.soft_delete_service import mark_deleted
from app.utils.i18n_context import t
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required

bp = Blueprint('report', __name__, url_prefix='/report')


def _fill_choices(form):
    form.base_table.choices = [(item['name'], item['label'])
                               for item in report_service.available_tables()]


@bp.route('/')
@login_required
@permission_required('report.view')
def report_list():
    """报表列表。"""
    pagination = paginate_latest(CustomReport.query, CustomReport)
    definition_map = {
        item.id: {
            'joins': report_service.loads_field(item.joins_json, 'joins'),
            'fields': report_service.loads_field(item.fields_json, 'fields'),
        }
        for item in pagination.items
    }
    return render_template('report/list.html', pagination=pagination,
                           definition_map=definition_map)


def _render_form(form, report=None):
    tables = report_service.available_tables()
    definition = _definition_of(report) if report else None
    return render_template('report/form.html', form=form, report=report,
                           tables=tables, definition=definition)


@bp.route('/new', methods=['GET', 'POST'])
@login_required
@permission_required('report.manage')
def report_new():
    """新建报表定义。"""
    form = CustomReportForm()
    _fill_choices(form)
    if request.method == 'POST':
        definition = report_service.definition_from_form(request.form)
        try:
            report_service.validate_definition(definition, form.max_rows.data or 1000)
        except report_service.ReportError as exc:
            flash(t('报表定义校验失败：') + str(exc), 'danger')
            return _render_form(form)
        if form.validate_on_submit():
            report = CustomReport(
                name=form.name.data.strip(), description=(form.description.data or '').strip(),
                base_table=definition['base_table'],
                joins_json=report_service.dumps(definition['joins']),
                fields_json=report_service.dumps(definition['fields']),
                filters_json=report_service.dumps(definition['filters']),
                sorts_json=report_service.dumps(definition['sorts']),
                max_rows=form.max_rows.data, created_by=current_user.id,
            )
            db.session.add(report)
            log_operation(module='report', action='create', target_type='custom_report',
                          target_id=None, summary='新建报表 %s' % report.name,
                          operator_id=current_user.id)
            db.session.commit()
            flash(t('报表已保存'), 'success')
            return redirect(url_for('report.report_list'))
    return _render_form(form)


@bp.route('/<int:report_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('report.manage')
def report_edit(report_id):
    """编辑报表定义。"""
    report = db.session.get(CustomReport, report_id)
    if report is None:
        from flask import abort
        abort(404)
    form = CustomReportForm(obj=report)
    _fill_choices(form)
    if request.method == 'POST':
        definition = report_service.definition_from_form(request.form)
        try:
            report_service.validate_definition(definition, form.max_rows.data or 1000)
        except report_service.ReportError as exc:
            flash(t('报表定义校验失败：') + str(exc), 'danger')
            return _render_form(form, report)
        if form.validate_on_submit():
            report.name = form.name.data.strip()
            report.description = (form.description.data or '').strip()
            report.base_table = definition['base_table']
            report.joins_json = report_service.dumps(definition['joins'])
            report.fields_json = report_service.dumps(definition['fields'])
            report.filters_json = report_service.dumps(definition['filters'])
            report.sorts_json = report_service.dumps(definition['sorts'])
            report.max_rows = form.max_rows.data
            log_operation(module='report', action='update', target_type='custom_report',
                          target_id=report.id, summary='编辑报表 %s' % report.name,
                          operator_id=current_user.id)
            db.session.commit()
            flash(t('报表已更新'), 'success')
            return redirect(url_for('report.report_list'))
    return _render_form(form, report)


@bp.route('/<int:report_id>/delete', methods=['POST'])
@login_required
@permission_required('report.manage')
def report_delete(report_id):
    """软删除报表定义（可在回收站恢复）。"""
    report = db.session.get(CustomReport, report_id)
    if report is None:
        from flask import abort
        abort(404)
    mark_deleted(report, module='report', target_type='custom_report',
                 operator_id=current_user.id, summary='删除报表 %s' % report.name)
    db.session.commit()
    flash(t('报表已删除，可在回收站恢复'), 'success')
    return redirect(url_for('report.report_list'))


def _definition_of(report):
    definition = {
        'base_table': report.base_table,
        'joins': report_service.loads_field(report.joins_json, 'joins'),
        'fields': report_service.loads_field(report.fields_json, 'fields'),
        'filters': report_service.loads_field(report.filters_json, 'filters'),
        'sorts': report_service.loads_field(report.sorts_json, 'sorts'),
    }
    return definition


@bp.route('/<int:report_id>/run')
@login_required
@permission_required('report.view')
def report_run(report_id):
    """执行报表并预览结果。"""
    report = db.session.get(CustomReport, report_id)
    if report is None:
        from flask import abort
        abort(404)
    definition = _definition_of(report)
    try:
        columns, rows = report_service.execute_report(definition, report.max_rows)
    except report_service.ReportError as exc:
        flash(t('报表执行失败：') + str(exc), 'danger')
        return redirect(url_for('report.report_list'))
    return render_template('report/run.html', report=report, columns=columns, rows=rows)


@bp.route('/<int:report_id>/export')
@login_required
@permission_required('report.view')
def report_export(report_id):
    """导出报表结果为 CSV。"""
    report = db.session.get(CustomReport, report_id)
    if report is None:
        from flask import abort
        abort(404)
    definition = _definition_of(report)
    try:
        columns, rows = report_service.execute_report(definition, report.max_rows)
    except report_service.ReportError as exc:
        flash(t('报表导出失败：') + str(exc), 'danger')
        return redirect(url_for('report.report_list'))
    log_operation(module='report', action='export', target_type='custom_report',
                  target_id=report.id, summary='导出报表 %s' % report.name,
                  operator_id=current_user.id)
    db.session.commit()
    filename = 'report_%d.csv' % report.id
    return Response(report_service.to_csv(columns, rows), mimetype='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="%s"' % filename})
