# -*- coding: utf-8 -*-
"""标签打印路由：模板维护 + 按业务对象选择记录并打印条码/二维码标签。"""
import json

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.forms.label import LabelTemplateForm, PrintForm
from app.models.label import LabelTemplate
from app.services import label_service
from app.services.log_service import log_operation
from app.services.soft_delete_service import mark_deleted
from app.utils.i18n_context import t
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required

bp = Blueprint('label', __name__, url_prefix='/label')


def _template_context(form, template=None):
    return {
        'all_fields': {key: label_service.field_choices(key)
                       for key in label_service.SOURCE_FIELDS},
        'selected_keys': (label_service.field_keys(template)
                          if template else (form.field_keys.data or [])),
        'source_labels': LabelTemplate.SOURCE_LABELS,
    }


def _fill_choices(form):
    form.source_type.choices = label_service.source_choices()
    form.field_keys.choices = label_service.field_choices(form.source_type.data or 'material')


@bp.route('/')
@login_required
@permission_required('label.view')
def template_list():
    """标签模板列表。"""
    pagination = paginate_latest(LabelTemplate.query, LabelTemplate)
    return render_template('label/template_list.html', pagination=pagination,
                           source_labels=LabelTemplate.SOURCE_LABELS)


@bp.route('/template/new', methods=['GET', 'POST'])
@login_required
@permission_required('label.manage')
def template_new():
    """新建标签模板。"""
    form = LabelTemplateForm()
    _fill_choices(form)
    if form.validate_on_submit():
        template = LabelTemplate(
            name=form.name.data.strip(), source_type=form.source_type.data,
            barcode_format=form.barcode_format.data, title=(form.title.data or '').strip(),
            field_keys=json.dumps(form.field_keys.data or [], ensure_ascii=False),
            width_mm=form.width_mm.data, height_mm=form.height_mm.data,
            font_size=form.font_size.data, is_default=bool(form.is_default.data),
            created_by=current_user.id,
        )
        if template.is_default:
            LabelTemplate.query.filter_by(source_type=template.source_type,
                                          is_default=True).update({'is_default': False})
        db.session.add(template)
        log_operation(module='label', action='create', target_type='label_template',
                      summary='新建标签模板 %s' % template.name, operator_id=current_user.id)
        db.session.commit()
        flash(t('标签模板已保存'), 'success')
        return redirect(url_for('label.template_list'))
    return render_template('label/template_form.html', form=form, template=None,
                           **_template_context(form))


@bp.route('/template/<int:template_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('label.manage')
def template_edit(template_id):
    """编辑标签模板。"""
    template = db.session.get(LabelTemplate, template_id)
    if template is None:
        abort(404)
    form = LabelTemplateForm(obj=template)
    _fill_choices(form)
    if request.method == 'GET':
        form.field_keys.data = label_service.field_keys(template)
    if form.validate_on_submit():
        template.name = form.name.data.strip()
        template.source_type = form.source_type.data
        template.barcode_format = form.barcode_format.data
        template.title = (form.title.data or '').strip()
        template.field_keys = json.dumps(form.field_keys.data or [], ensure_ascii=False)
        template.width_mm = form.width_mm.data
        template.height_mm = form.height_mm.data
        template.font_size = form.font_size.data
        template.is_default = bool(form.is_default.data)
        if template.is_default:
            LabelTemplate.query.filter(LabelTemplate.source_type == template.source_type,
                                       LabelTemplate.id != template.id,
                                       LabelTemplate.is_default.is_(True)).update(
                {'is_default': False})
        log_operation(module='label', action='update', target_type='label_template',
                      target_id=template.id, summary='编辑标签模板 %s' % template.name,
                      operator_id=current_user.id)
        db.session.commit()
        flash(t('标签模板已更新'), 'success')
        return redirect(url_for('label.template_list'))
    return render_template('label/template_form.html', form=form, template=template,
                           **_template_context(form, template))


@bp.route('/template/<int:template_id>/delete', methods=['POST'])
@login_required
@permission_required('label.manage')
def template_delete(template_id):
    """软删除标签模板（可在回收站恢复）。"""
    template = db.session.get(LabelTemplate, template_id)
    if template is None:
        abort(404)
    mark_deleted(template, module='label', target_type='label_template',
                 operator_id=current_user.id, summary='删除标签模板 %s' % template.name)
    db.session.commit()
    flash(t('标签模板已删除，可在回收站恢复'), 'success')
    return redirect(url_for('label.template_list'))


@bp.route('/print', methods=['GET', 'POST'])
@login_required
@permission_required('label.view')
def print_labels():
    """选择记录并生成可打印标签；GET 为选择页，POST 为打印页。"""
    form = PrintForm()
    source_type = request.values.get('source_type', 'material')
    templates = LabelTemplate.query.filter_by(source_type=source_type).all()
    template_id = request.values.get('template_id', type=int)
    if template_id is None:
        preferred = label_service.default_template(source_type)
        template_id = preferred.id if preferred else None
    template = db.session.get(LabelTemplate, template_id) if template_id else None
    if template is None and templates:
        template = templates[0]

    if request.method == 'POST':
        ids = request.form.getlist('ids')
        records = label_service.find_records(source_type, ids)
        if not records:
            flash(t('请先选择要打印的记录'), 'warning')
            return redirect(url_for('label.print_labels', source_type=source_type))
        if template is None:
            flash(t('请先为该业务对象维护标签模板'), 'warning')
            return redirect(url_for('label.print_labels', source_type=source_type))
        keys = label_service.field_keys(template)
        labels = []
        for record in records:
            labels.append({
                'title': template.title or record['label'],
                'fields': [(label_service.field_choices(source_type)[i][1],
                            record['fields'].get(key, ''))
                           for i, (key, _) in enumerate(label_service.field_choices(source_type))
                           if key in keys],
                'svg': label_service.barcode_svg(record['barcode_value'],
                                                 template.barcode_format),
                'barcode_value': record['barcode_value'],
            })
        log_operation(module='label', action='print', target_type='label_template',
                      target_id=template.id,
                      summary='打印 %d 个%s标签' % (len(labels),
                                                   LabelTemplate.SOURCE_LABELS.get(
                                                       source_type, source_type)),
                      operator_id=current_user.id)
        db.session.commit()
        return render_template('label/print.html', form=form, labels=labels,
                               template=template, source_type=source_type)

    records = label_service.source_records(source_type)
    return render_template('label/select.html', form=form, source_type=source_type,
                           sources=label_service.source_choices(), records=records,
                           templates=templates, selected_template=template)
