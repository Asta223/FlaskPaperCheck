"""仓储作业路由：库存盘点单与仓库间调拨单（含确认、冲销、软删）。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.forms.stockops import (
    StocktakingForm, StockTransferForm, fill_taking_choices, fill_transfer_choices,
)
from app.models.material import Material
from app.models.stockops import Stocktaking, StockTransfer
from app.models.warehouse import Warehouse
from app.services.bulk_delete_service import register_bulk_delete
from app.services.inventory_service import InsufficientStockError
from app.services.log_service import log_operation
from app.services.soft_delete_service import mark_deleted
from app.services.stockops_service import (
    StockOpsError, book_qty, confirm_taking, confirm_transfer, create_taking_no,
    create_transfer_no, reverse_taking, reverse_transfer, save_taking_items,
)
from app.services.unit_service import UnitConversionError, resolve_base_quantity
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required
from app.utils.time_utils import today

bp = Blueprint('stockops', __name__, url_prefix='/stockops')


def _taking_rows():
    """从平行数组读取盘点明细。"""
    ids = request.form.getlist('item_material_ids')
    actuals = request.form.getlist('item_actual_qty')
    rows = []
    for index, mid in enumerate(ids):
        rows.append({
            'material_id': mid,
            'actual_qty': actuals[index] if index < len(actuals) else '',
        })
    return rows


def _render_taking_form(form, taking, rows, error=''):
    if error:
        flash(error, 'danger')
    materials = Material.query.filter_by(is_active=True).order_by(Material.code).all()
    book_map = {}
    if form.warehouse_id.data:
        for m in materials:
            book_map[m.id] = book_qty(form.warehouse_id.data, m.id)
    return render_template('stockops/taking_form.html', form=form, taking=taking,
                           rows=rows, materials=materials, book_map=book_map,
                           unit_map={m.id: m.unit for m in materials})


# ---------------- 盘点单 ----------------

@bp.route('/takings')
@login_required
@permission_required('warehouse.view')
def taking_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = Stocktaking.query
    if keyword:
        query = query.filter(or_(Stocktaking.taking_no.like('%%%s%%' % keyword),
                                 Stocktaking.remark.like('%%%s%%' % keyword)))
    pagination = paginate_latest(query, Stocktaking)
    return render_template('stockops/taking_list.html', pagination=pagination, keyword=keyword,
                           labels=Stocktaking.STATUS_LABELS)


@bp.route('/takings/new', methods=['GET', 'POST'])
@login_required
@permission_required('warehouse.stocktake')
def taking_new():
    form = StocktakingForm()
    fill_taking_choices(form)
    if request.method == 'GET':
        form.taking_date.data = today()
        return _render_taking_form(form, None, [])
    if not form.validate_on_submit():
        return _render_taking_form(form, None, _taking_rows(), '盘点单表单校验失败，请检查输入')
    taking = Stocktaking(
        taking_no=create_taking_no(), warehouse_id=form.warehouse_id.data,
        taking_date=form.taking_date.data, status='draft',
        remark=(form.remark.data or '').strip(), created_by=current_user.id,
    )
    db.session.add(taking)
    db.session.flush()
    try:
        save_taking_items(taking, _taking_rows())
    except StockOpsError as exc:
        db.session.rollback()
        return _render_taking_form(form, None, _taking_rows(), str(exc))
    log_operation(module='warehouse', action='create', target_type='stocktaking',
                  target_id=taking.id, summary='创建盘点单 %s（%d 行）' % (
                      taking.taking_no, len(taking.items)), operator_id=current_user.id)
    db.session.commit()
    flash('盘点单 %s 已创建，确认后才调整库存' % taking.taking_no, 'success')
    return redirect(url_for('stockops.taking_detail', taking_id=taking.id))


@bp.route('/takings/<int:taking_id>')
@login_required
@permission_required('warehouse.view')
def taking_detail(taking_id):
    taking = db.get_or_404(Stocktaking, taking_id)
    return render_template('stockops/taking_detail.html', taking=taking,
                           labels=Stocktaking.STATUS_LABELS)


@bp.route('/takings/<int:taking_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('warehouse.stocktake')
def taking_edit(taking_id):
    taking = db.get_or_404(Stocktaking, taking_id)
    if taking.status != 'draft':
        flash('已确认的盘点单不能编辑', 'warning')
        return redirect(url_for('stockops.taking_detail', taking_id=taking.id))
    form = StocktakingForm(obj=taking)
    fill_taking_choices(form)
    if request.method == 'GET':
        rows = [{'material_id': i.material_id, 'actual_qty': i.actual_qty}
                for i in taking.items]
        return _render_taking_form(form, taking, rows)
    if not form.validate_on_submit():
        return _render_taking_form(form, taking, _taking_rows(), '盘点单表单校验失败，请检查输入')
    taking.warehouse_id = form.warehouse_id.data
    taking.taking_date = form.taking_date.data
    taking.remark = (form.remark.data or '').strip()
    try:
        save_taking_items(taking, _taking_rows())
    except StockOpsError as exc:
        db.session.rollback()
        return _render_taking_form(form, taking, _taking_rows(), str(exc))
    log_operation(module='warehouse', action='update', target_type='stocktaking',
                  target_id=taking.id, summary='编辑盘点单 %s' % taking.taking_no,
                  operator_id=current_user.id)
    db.session.commit()
    flash('盘点单 %s 已保存' % taking.taking_no, 'success')
    return redirect(url_for('stockops.taking_detail', taking_id=taking.id))


@bp.route('/takings/<int:taking_id>/confirm', methods=['POST'])
@login_required
@permission_required('warehouse.stocktake')
def taking_confirm(taking_id):
    taking = db.get_or_404(Stocktaking, taking_id)
    try:
        confirm_taking(taking, current_user.id)
    except (StockOpsError, InsufficientStockError) as exc:
        db.session.rollback()
        flash('确认盘点失败：%s' % exc, 'danger')
        return redirect(url_for('stockops.taking_detail', taking_id=taking.id))
    flash('盘点单 %s 已确认，库存与流水已更新' % taking.taking_no, 'success')
    return redirect(url_for('stockops.taking_detail', taking_id=taking.id))


@register_bulk_delete('taking', permission='warehouse.stocktake', label='盘点单')
def _delete_taking(taking_id):
    """盘点单软删除统一 handler：确认单先冲销差异，失败返回原文案。"""
    taking = db.get_or_404(Stocktaking, taking_id)
    if taking.status == 'confirmed':
        try:
            reverse_taking(taking, current_user.id)
        except Exception as exc:
            db.session.rollback()
            return False, '冲销盘点差异失败：%s' % exc
    taking_no = taking.taking_no
    mark_deleted(taking, module='warehouse', target_type='stocktaking',
                 operator_id=current_user.id, summary='删除盘点单 %s' % taking_no)
    return True, '盘点单 %s 已删除（可在回收站恢复）' % taking_no


@bp.route('/takings/<int:taking_id>/delete', methods=['POST'])
@login_required
@permission_required('warehouse.stocktake')
def taking_delete(taking_id):
    ok, message = _delete_taking(taking_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('stockops.taking_list'))


# ---------------- 调拨单 ----------------

@bp.route('/transfers')
@login_required
@permission_required('warehouse.view')
def transfer_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = StockTransfer.query
    if keyword:
        query = query.filter(or_(StockTransfer.transfer_no.like('%%%s%%' % keyword),
                                 StockTransfer.material_name.like('%%%s%%' % keyword),
                                 StockTransfer.remark.like('%%%s%%' % keyword)))
    pagination = paginate_latest(query, StockTransfer)
    return render_template('stockops/transfer_list.html', pagination=pagination, keyword=keyword,
                           labels=StockTransfer.STATUS_LABELS)


def _render_transfer_form(form, transfer, error=''):
    if error:
        flash(error, 'danger')
    materials = Material.query.filter_by(is_active=True).order_by(Material.code).all()
    return render_template('stockops/transfer_form.html', form=form, transfer=transfer,
                           materials=materials,
                           material_unit_map={m.id: m.unit or '' for m in materials})


def _bind_transfer(form, transfer) -> str:
    if form.from_wh_id.data == form.to_wh_id.data:
        return '调出仓库与调入仓库不能相同'
    material = db.session.get(Material, form.material_id.data)
    if material is None or not material.is_active:
        return '所选物料不存在或已停用'
    try:
        qty, conv, unit = resolve_base_quantity(
            material, form.unit_id.data or None, form.quantity.data)
    except UnitConversionError as exc:
        return str(exc)
    transfer.from_wh_id = form.from_wh_id.data
    transfer.to_wh_id = form.to_wh_id.data
    transfer.material_id = material.id
    transfer.material_name = material.name
    transfer.quantity = qty
    transfer.unit_id = unit.id if unit else None
    transfer.unit_name = unit.name if unit else ''
    transfer.factor = conv.factor if conv else None
    transfer.input_quantity = form.quantity.data
    transfer.transfer_date = form.transfer_date.data
    transfer.remark = (form.remark.data or '').strip()
    return ''


@bp.route('/transfers/new', methods=['GET', 'POST'])
@login_required
@permission_required('warehouse.stocktake')
def transfer_new():
    form = StockTransferForm()
    fill_transfer_choices(form)
    if request.method == 'GET':
        form.transfer_date.data = today()
        return _render_transfer_form(form, None)
    if not form.validate_on_submit():
        return _render_transfer_form(form, None, '调拨单表单校验失败，请检查输入')
    transfer = StockTransfer(transfer_no=create_transfer_no(), status='draft',
                             created_by=current_user.id)
    error = _bind_transfer(form, transfer)
    if error:
        return _render_transfer_form(form, None, error)
    db.session.add(transfer)
    log_operation(module='warehouse', action='create', target_type='stock_transfer',
                  target_id=0, summary='创建调拨单 %s：%s ×%s' % (
                      transfer.transfer_no, transfer.material_name, transfer.quantity),
                  operator_id=current_user.id)
    db.session.commit()
    flash('调拨单 %s 已创建，确认后才扣减/增加库存' % transfer.transfer_no, 'success')
    return redirect(url_for('stockops.transfer_detail', transfer_id=transfer.id))


@bp.route('/transfers/<int:transfer_id>')
@login_required
@permission_required('warehouse.view')
def transfer_detail(transfer_id):
    transfer = db.get_or_404(StockTransfer, transfer_id)
    return render_template('stockops/transfer_detail.html', transfer=transfer,
                           labels=StockTransfer.STATUS_LABELS)


@bp.route('/transfers/<int:transfer_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('warehouse.stocktake')
def transfer_edit(transfer_id):
    transfer = db.get_or_404(StockTransfer, transfer_id)
    if transfer.status != 'draft':
        flash('已确认的调拨单不能编辑', 'warning')
        return redirect(url_for('stockops.transfer_detail', transfer_id=transfer.id))
    form = StockTransferForm(obj=transfer)
    fill_transfer_choices(form)
    if request.method == 'GET':
        form.quantity.data = (transfer.input_quantity if transfer.input_quantity is not None
                              else transfer.quantity)
        return _render_transfer_form(form, transfer)
    if not form.validate_on_submit():
        return _render_transfer_form(form, transfer, '调拨单表单校验失败，请检查输入')
    error = _bind_transfer(form, transfer)
    if error:
        return _render_transfer_form(form, transfer, error)
    log_operation(module='warehouse', action='update', target_type='stock_transfer',
                  target_id=transfer.id, summary='编辑调拨单 %s' % transfer.transfer_no,
                  operator_id=current_user.id)
    db.session.commit()
    flash('调拨单 %s 已保存' % transfer.transfer_no, 'success')
    return redirect(url_for('stockops.transfer_detail', transfer_id=transfer.id))


@bp.route('/transfers/<int:transfer_id>/confirm', methods=['POST'])
@login_required
@permission_required('warehouse.stocktake')
def transfer_confirm(transfer_id):
    transfer = db.get_or_404(StockTransfer, transfer_id)
    try:
        confirm_transfer(transfer, current_user.id)
    except (StockOpsError, InsufficientStockError) as exc:
        db.session.rollback()
        flash('确认调拨失败：%s' % exc, 'danger')
        return redirect(url_for('stockops.transfer_detail', transfer_id=transfer.id))
    flash('调拨单 %s 已确认，两仓库存与流水已更新' % transfer.transfer_no, 'success')
    return redirect(url_for('stockops.transfer_detail', transfer_id=transfer.id))


@register_bulk_delete('transfer', permission='warehouse.stocktake', label='调拨单')
def _delete_transfer(transfer_id):
    """调拨单软删除统一 handler：确认单先冲销两仓库存，失败返回原文案。"""
    transfer = db.get_or_404(StockTransfer, transfer_id)
    if transfer.status == 'confirmed':
        try:
            reverse_transfer(transfer, current_user.id)
        except Exception as exc:
            db.session.rollback()
            return False, '冲销调拨失败：%s' % exc
    transfer_no = transfer.transfer_no
    mark_deleted(transfer, module='warehouse', target_type='stock_transfer',
                 operator_id=current_user.id, summary='删除调拨单 %s' % transfer_no)
    return True, '调拨单 %s 已删除（可在回收站恢复）' % transfer_no


@bp.route('/transfers/<int:transfer_id>/delete', methods=['POST'])
@login_required
@permission_required('warehouse.stocktake')
def transfer_delete(transfer_id):
    ok, message = _delete_transfer(transfer_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('stockops.transfer_list'))
