"""质检路由：IQC/IPQC/OQC 质检单创建、编辑、查看与软删。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.forms.quality import InspectionForm, fill_quality_choices
from app.models.material import Material
from app.models.partner import Supplier
from app.models.production import DefectReason, Product, WorkOrder
from app.models.quality import InspectionOrder
from app.models.user import User
from app.services.bulk_delete_service import register_bulk_delete
from app.services.log_service import log_operation
from app.services.quality_service import (
    QualityServiceError, create_inspection_no, save_inspection_items,
)
from app.services.soft_delete_service import mark_deleted
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required
from app.utils.time_utils import today

bp = Blueprint('quality', __name__, url_prefix='/quality')


def _form_rows():
    """从平行数组读取检验项目明细。"""
    names = request.form.getlist('item_names')
    standards = request.form.getlist('item_standards')
    measureds = request.form.getlist('item_measured')
    results = request.form.getlist('item_results')
    remarks = request.form.getlist('item_remarks')

    def at(items, index):
        return items[index] if index < len(items) else ''

    return [{
        'item_name': at(names, i), 'standard': at(standards, i),
        'measured': at(measureds, i), 'result': at(results, i),
        'remark': at(remarks, i),
    } for i in range(len(names))]


def _bind_order(order, form) -> str:
    """把表单值写入质检单对象，返回错误提示（空=成功）。"""
    material = db.session.get(Material, form.material_id.data) if form.material_id.data else None
    product = db.session.get(Product, form.product_id.data) if form.product_id.data else None
    if material and product:
        return '被检物料与被检产品只能选择其一'
    if not material and not product:
        return '请选择被检物料或被检产品'
    if material and material.is_active is False:
        return '所选物料已停用'
    if product and product.is_active is False:
        return '所选产品已停用'

    work_order = (db.session.get(WorkOrder, form.work_order_id.data)
                  if form.work_order_id.data else None)
    supplier = (db.session.get(Supplier, form.supplier_id.data)
                if form.supplier_id.data else None)
    inspector = (db.session.get(User, form.inspector_id.data)
                 if form.inspector_id.data else None)
    reason = (db.session.get(DefectReason, form.defect_reason_id.data)
              if form.defect_reason_id.data else None)

    order.type = form.type.data
    order.source_type = form.source_type.data
    order.source_name = (form.source_name.data or '').strip()
    if not order.source_name:
        if work_order:
            order.source_name = work_order.order_no
        elif supplier:
            order.source_name = supplier.name
        elif material:
            order.source_name = material.name
        elif product:
            order.source_name = product.name
    order.material_id = material.id if material else None
    order.material_name = material.name if material else ''
    order.product_id = product.id if product else None
    order.product_name = product.name if product else ''
    order.work_order_id = work_order.id if work_order else None
    order.supplier_id = supplier.id if supplier else None
    order.inspection_date = form.inspection_date.data
    order.inspector_id = inspector.id if inspector else None
    order.defect_reason_id = reason.id if reason else None
    order.remark = (form.remark.data or '').strip()
    return ''


def _render_form(form, order, items, error=''):
    if error:
        flash(error, 'danger')
    return render_template('quality/inspection_form.html', form=form, order=order, items=items,
                           type_labels=InspectionOrder.TYPE_LABELS)


@bp.route('/inspections')
@login_required
@permission_required('quality.view')
def inspection_list():
    type_code = (request.args.get('type') or '').strip()
    result = (request.args.get('result') or '').strip()
    keyword = (request.args.get('keyword') or '').strip()
    query = InspectionOrder.query
    if type_code:
        query = query.filter(InspectionOrder.type == type_code)
    if result:
        query = query.filter(InspectionOrder.result == result)
    if keyword:
        like = '%%%s%%' % keyword
        query = query.filter(or_(InspectionOrder.inspection_no.like(like),
                                 InspectionOrder.source_name.like(like),
                                 InspectionOrder.material_name.like(like),
                                 InspectionOrder.product_name.like(like),
                                 InspectionOrder.remark.like(like)))
    pagination = paginate_latest(query, InspectionOrder)
    return render_template('quality/inspection_list.html', pagination=pagination,
                           type_code=type_code, result=result, keyword=keyword,
                           type_labels=InspectionOrder.TYPE_LABELS,
                           result_labels=InspectionOrder.RESULT_LABELS)


@bp.route('/inspections/new', methods=['GET', 'POST'])
@login_required
@permission_required('quality.manage')
def inspection_new():
    form = InspectionForm()
    fill_quality_choices(form)
    if request.method == 'GET':
        form.inspection_date.data = today()
        return _render_form(form, None, [])
    if not form.validate_on_submit():
        return _render_form(form, None, _form_rows(), '质检单表单校验失败，请检查输入')
    order = InspectionOrder(inspection_no=create_inspection_no(), result='pending',
                            created_by=current_user.id)
    error = _bind_order(order, form)
    if error:
        return _render_form(form, None, _form_rows(), error)
    db.session.add(order)
    db.session.flush()
    try:
        save_inspection_items(order, _form_rows())
    except QualityServiceError as exc:
        db.session.rollback()
        return _render_form(form, None, _form_rows(), str(exc))
    log_operation(module='quality', action='create', target_type='inspection_order',
                  target_id=order.id,
                  summary='创建%s %s：%s（%s）' % (
                      InspectionOrder.TYPE_LABELS.get(order.type, order.type),
                      order.inspection_no, order.object_name(),
                      InspectionOrder.RESULT_LABELS.get(order.result, '')),
                  operator_id=current_user.id)
    db.session.commit()
    flash('质检单 %s 已创建（判定：%s）' % (
        order.inspection_no, InspectionOrder.RESULT_LABELS.get(order.result, '')), 'success')
    return redirect(url_for('quality.inspection_list'))


@bp.route('/inspections/<int:inspection_id>')
@login_required
@permission_required('quality.view')
def inspection_detail(inspection_id):
    order = db.get_or_404(InspectionOrder, inspection_id)
    return render_template('quality/inspection_detail.html', order=order,
                           type_labels=InspectionOrder.TYPE_LABELS,
                           result_labels=InspectionOrder.RESULT_LABELS)


@bp.route('/inspections/<int:inspection_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('quality.manage')
def inspection_edit(inspection_id):
    order = db.get_or_404(InspectionOrder, inspection_id)
    form = InspectionForm(obj=order)
    fill_quality_choices(form)
    if request.method == 'GET':
        return _render_form(form, order, order.items)
    if not form.validate_on_submit():
        return _render_form(form, order, _form_rows(), '质检单表单校验失败，请检查输入')
    error = _bind_order(order, form)
    if error:
        return _render_form(form, order, _form_rows(), error)
    try:
        save_inspection_items(order, _form_rows())
    except QualityServiceError as exc:
        db.session.rollback()
        return _render_form(form, order, _form_rows(), str(exc))
    log_operation(module='quality', action='update', target_type='inspection_order',
                  target_id=order.id, summary='编辑质检单 %s，判定 %s' % (
                      order.inspection_no, InspectionOrder.RESULT_LABELS.get(order.result, '')),
                  operator_id=current_user.id)
    db.session.commit()
    flash('质检单 %s 已保存' % order.inspection_no, 'success')
    return redirect(url_for('quality.inspection_detail', inspection_id=order.id))


@register_bulk_delete('inspection', permission='quality.manage', label='质检单')
def _delete_inspection(inspection_id):
    """质检单软删除统一 handler：纯软删，单条路由与批量删除共用。"""
    order = db.get_or_404(InspectionOrder, inspection_id)
    mark_deleted(order, module='quality', target_type='inspection_order',
                 operator_id=current_user.id,
                 summary='删除质检单 %s（%s）' % (order.inspection_no, order.object_name()))
    return True, '质检单已删除（可在回收站恢复）'


@bp.route('/inspections/<int:inspection_id>/delete', methods=['POST'])
@login_required
@permission_required('quality.manage')
def inspection_delete(inspection_id):
    ok, message = _delete_inspection(inspection_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('quality.inspection_list'))
