"""采购路由：采购订单（供应商+物料明细）与收货单（确认入库、软删冲销）。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.forms.purchase import (
    PurchaseOrderForm, PurchaseReceiptForm, fill_purchase_order_choices,
    fill_receipt_choices, fill_supplier_choices,
)
from app.forms.unit import validate_unit_name
from app.models.material import Material
from app.models.partner import Supplier
from app.models.purchase import (
    PurchaseOrder, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem,
)
from app.models.unit import Unit
from app.services.bulk_delete_service import register_bulk_delete
from app.services.log_service import log_operation
from app.services.purchase_service import (
    PurchaseServiceError, confirm_receipt, create_order_no, create_receipt_no,
    restore_receipt, reverse_receipt,
)
from app.services.soft_delete_service import mark_deleted
from app.services.unit_service import UnitConversionError, resolve_base_quantity
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required
from app.utils.time_utils import today

bp = Blueprint('purchase', __name__, url_prefix='/purchase')


def _save_order_items(order) -> str:
    """按明细行物理替换订单明细；同一物料可多行（不同单位/单价）。

    新格式按「行索引」标识（row_index + material_id_<i> 等）；旧格式
    material_ids + qty_<物料id> 仍兼容历史脚本/测试，但不能表达重复物料。
    """
    picked = []
    if request.form.get('items_format') == 'row':
        for raw_idx in request.form.getlist('row_index'):
            idx = str(raw_idx)
            if not idx.isdigit():
                continue
            mid = request.form.get('material_id_%s' % idx, type=int)
            if not mid:
                return '第 %d 行请选择物料' % (len(picked) + 1)
            material = db.session.get(Material, mid)
            if material is None or not material.is_active:
                return '所选物料不存在或已停用'
            qty = request.form.get('qty_%s' % idx, type=int)
            price = request.form.get('price_%s' % idx, type=float)
            valid_unit, unit_name = validate_unit_name(
                request.form.get('unit_name_%s' % idx), material.unit or '')
            if not valid_unit:
                return '物料「%s」的单位必须取自单位档案' % material.name
            if not qty or qty <= 0:
                return '物料「%s」的订购数量必须大于 0' % material.name
            if price is None or price < 0:
                return '物料「%s」的单价必须大于等于 0' % material.name
            picked.append((mid, material.name, unit_name, qty, price, round(qty * price, 2)))
    else:
        seen = set()
        for mid in request.form.getlist('material_ids', type=int):
            if not mid or mid in seen:
                continue
            seen.add(mid)
            material = db.session.get(Material, mid)
            if material is None or not material.is_active:
                return '所选物料不存在或已停用'
            qty = request.form.get('qty_%d' % mid, type=int)
            price = request.form.get('price_%d' % mid, type=float)
            valid_unit, unit_name = validate_unit_name(
                request.form.get('unit_name_%d' % mid), material.unit or '')
            if not valid_unit:
                return '物料「%s」的单位必须取自单位档案' % material.name
            if not qty or qty <= 0:
                return '物料「%s」的订购数量必须大于 0' % material.name
            if price is None or price < 0:
                return '物料「%s」的单价必须大于等于 0' % material.name
            picked.append((mid, material.name, unit_name, qty, price, round(qty * price, 2)))
    PurchaseOrderItem.query.filter_by(order_id=order.id).delete(synchronize_session=False)
    db.session.add_all([
        PurchaseOrderItem(order_id=order.id, material_id=mid, material_name=name,
                          unit_name=unit_name, quantity=qty, unit_price=price, amount=amt)
        for mid, name, unit_name, qty, price, amt in picked
    ])
    db.session.expire(order, ['items'])
    order.refresh_total()
    return ''


# ---------------- 采购订单 ----------------

@bp.route('/orders')
@login_required
@permission_required('purchase.view')
def order_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = PurchaseOrder.query
    if keyword:
        query = query.filter(or_(PurchaseOrder.order_no.like('%%%s%%' % keyword),
                                 PurchaseOrder.supplier_name.like('%%%s%%' % keyword),
                                 PurchaseOrder.remark.like('%%%s%%' % keyword)))
    pagination = paginate_latest(query, PurchaseOrder)
    return render_template('purchase/order_list.html', pagination=pagination, keyword=keyword,
                           labels=PurchaseOrder.STATUS_LABELS)


@bp.route('/orders/new', methods=['GET', 'POST'])
@login_required
@permission_required('purchase.manage')
def order_new():
    form = PurchaseOrderForm()
    fill_supplier_choices(form)
    materials = Material.query.filter_by(is_active=True).order_by(Material.code).all()
    if request.method == 'GET':
        form.order_date.data = form.order_date.data or today()
        return render_template('purchase/order_form.html', form=form, order=None, materials=materials)
    if not form.validate_on_submit():
        flash('采购订单表单校验失败，请检查输入', 'danger')
        return render_template('purchase/order_form.html', form=form, order=None, materials=materials)
    supplier = db.session.get(Supplier, form.supplier_id.data) if form.supplier_id.data else None
    order = PurchaseOrder(
        order_no=create_order_no(),
        supplier_id=supplier.id if supplier else None,
        supplier_name=supplier.name if supplier else (form.supplier_name.data or '').strip(),
        order_date=form.order_date.data, delivery_date=form.delivery_date.data,
        status='pending', total_amount=0, remark=(form.remark.data or '').strip(),
        created_by=current_user.id,
    )
    db.session.add(order); db.session.flush()
    error = _save_order_items(order)
    if error:
        db.session.rollback()
        flash(error, 'danger')
        return render_template('purchase/order_form.html', form=form, order=None, materials=materials)
    log_operation(module='purchase', action='create', target_type='purchase_order',
                  target_id=order.id,
                  summary='创建采购订单 %s（%s）' % (order.order_no, order.supplier_name),
                  operator_id=current_user.id)
    db.session.commit()
    flash('采购订单 %s 已创建' % order.order_no, 'success')
    return redirect(url_for('purchase.order_list'))


@bp.route('/orders/<int:order_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('purchase.manage')
def order_edit(order_id):
    order = db.get_or_404(PurchaseOrder, order_id)
    form = PurchaseOrderForm(obj=order)
    fill_supplier_choices(form)
    materials = Material.query.filter_by(is_active=True).order_by(Material.code).all()
    if request.method == 'GET':
        return render_template('purchase/order_form.html', form=form, order=order,
                               materials=materials, items=order.items)
    if not form.validate_on_submit():
        flash('采购订单表单校验失败，请检查输入', 'danger')
        return render_template('purchase/order_form.html', form=form, order=order,
                               materials=materials, items=order.items)
    supplier = db.session.get(Supplier, form.supplier_id.data) if form.supplier_id.data else None
    order.supplier_id = supplier.id if supplier else None
    order.supplier_name = supplier.name if supplier else (form.supplier_name.data or '').strip()
    order.order_date = form.order_date.data
    order.delivery_date = form.delivery_date.data
    order.remark = (form.remark.data or '').strip()
    error = _save_order_items(order)
    if error:
        db.session.rollback()
        flash(error, 'danger')
        return redirect(url_for('purchase.order_edit', order_id=order_id))
    log_operation(module='purchase', action='update', target_type='purchase_order',
                  target_id=order.id, summary='保存采购订单 %s' % order.order_no,
                  operator_id=current_user.id)
    db.session.commit()
    flash('采购订单 %s 已保存' % order.order_no, 'success')
    return redirect(url_for('purchase.order_list'))


@register_bulk_delete('purchase_order', permission='purchase.manage', label='采购订单')
def _delete_purchase_order(order_id):
    """采购订单软删除统一 handler：单条路由与批量删除共用。"""
    order = db.get_or_404(PurchaseOrder, order_id)
    if any(r.status == 'confirmed' for r in order.receipts):
        return False, '该订单已有确认收货单，请先处理收货单再删除订单'
    order_no = order.order_no
    mark_deleted(order, module='purchase', target_type='purchase_order',
                 operator_id=current_user.id, summary='删除采购订单 %s' % order_no)
    return True, '采购订单 %s 已删除（可在回收站恢复）' % order_no


@bp.route('/orders/<int:order_id>/delete', methods=['POST'])
@login_required
@permission_required('purchase.manage')
def order_delete(order_id):
    ok, message = _delete_purchase_order(order_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('purchase.order_list'))


# ---------------- 收货单 ----------------

@bp.route('/receipts')
@login_required
@permission_required('purchase.view')
def receipt_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = PurchaseReceipt.query
    if keyword:
        query = query.filter(or_(PurchaseReceipt.receipt_no.like('%%%s%%' % keyword),
                                 PurchaseReceipt.supplier_name.like('%%%s%%' % keyword),
                                 PurchaseReceipt.remark.like('%%%s%%' % keyword)))
    pagination = paginate_latest(query, PurchaseReceipt)
    return render_template('purchase/receipt_list.html', pagination=pagination, keyword=keyword,
                           labels=PurchaseReceipt.STATUS_LABELS)


@bp.route('/receipts/<int:receipt_id>')
@login_required
@permission_required('purchase.view')
def receipt_detail(receipt_id):
    receipt = db.get_or_404(PurchaseReceipt, receipt_id)
    return render_template('purchase/receipt_detail.html', receipt=receipt,
                           labels=PurchaseReceipt.STATUS_LABELS)


@bp.route('/receipts/new', methods=['GET', 'POST'])
@login_required
@permission_required('purchase.manage')
def receipt_new():
    form = PurchaseReceiptForm()
    fill_purchase_order_choices(form)
    fill_receipt_choices(form)
    materials = Material.query.filter_by(is_active=True).order_by(Material.code).all()
    form_context = {
        'form': form, 'receipt': None,
        'materials': materials,
        'material_unit_map': {m.id: m.unit or '' for m in materials},
    }
    if request.method == 'GET':
        form.receipt_date.data = form.receipt_date.data or today()
        return render_template('purchase/receipt_form.html', **form_context)
    if not form.validate_on_submit():
        flash('收货单表单校验失败，请检查输入', 'danger')
        return render_template('purchase/receipt_form.html', **form_context)
    order = db.session.get(PurchaseOrder, form.purchase_order_id.data) if form.purchase_order_id.data else None
    receipt = PurchaseReceipt(
        receipt_no=create_receipt_no(),
        purchase_order_id=order.id if order else None,
        supplier_name=order.supplier_name if order else '',
        warehouse_id=form.warehouse_id.data, receipt_date=form.receipt_date.data,
        status='draft', remark=(form.remark.data or '').strip(), created_by=current_user.id,
    )
    if form.material_id.data and form.quantity.data:
        qty = request.form.get('quantity', type=int)
        if not qty or qty <= 0:
            flash('收货数量必须为正整数', 'danger')
            return render_template('purchase/receipt_form.html', **form_context)
        material = db.session.get(Material, form.material_id.data)
        unit = db.session.get(Unit, form.unit_id.data) if form.unit_id.data else None
        _conv = None
        try:
            if unit:
                base_qty, _conv, unit = resolve_base_quantity(material, unit.id, qty)
            else:
                base_qty = qty
        except UnitConversionError as exc:
            flash(str(exc), 'danger')
            return render_template('purchase/receipt_form.html', **form_context)
        db.session.add(PurchaseReceiptItem(
            receipt=receipt, material_id=material.id, material_name=material.name,
            quantity=base_qty, unit_id=unit.id if unit else None,
            unit_name=unit.name if unit else '', factor=(_conv.factor if unit and _conv else None),
            input_quantity=qty,
        ))
    db.session.add(receipt)
    log_operation(module='purchase', action='create', target_type='purchase_receipt',
                  target_id=receipt.id, summary='创建收货单 %s' % receipt.receipt_no,
                  operator_id=current_user.id)
    db.session.commit()
    flash('收货单 %s 已保存，请在详情页确认收货' % receipt.receipt_no, 'success')
    return redirect(url_for('purchase.receipt_detail', receipt_id=receipt.id))


@bp.route('/receipts/<int:receipt_id>/confirm', methods=['POST'])
@login_required
@permission_required('purchase.manage')
def receipt_confirm(receipt_id):
    receipt = db.get_or_404(PurchaseReceipt, receipt_id)
    try:
        confirm_receipt(receipt, current_user.id)
    except Exception as exc:
        flash('收货确认失败：%s' % exc, 'danger')
        return redirect(url_for('purchase.receipt_detail', receipt_id=receipt_id))
    flash('收货单 %s 已确认，库存已增加' % receipt.receipt_no, 'success')
    return redirect(url_for('purchase.receipt_detail', receipt_id=receipt_id))


@register_bulk_delete('purchase_receipt', permission='purchase.manage', label='收货单')
def _delete_purchase_receipt(receipt_id):
    """收货单软删除统一 handler：确认单先冲销库存，失败返回原文案。"""
    receipt = db.get_or_404(PurchaseReceipt, receipt_id)
    if receipt.status == 'confirmed':
        try:
            reverse_receipt(receipt, current_user.id)
        except Exception as exc:
            return False, '冲销库存失败：%s' % exc
    receipt_no = receipt.receipt_no
    mark_deleted(receipt, module='purchase', target_type='purchase_receipt',
                 operator_id=current_user.id, summary='删除收货单 %s' % receipt_no)
    return True, '收货单 %s 已删除（可在回收站恢复）' % receipt_no


@bp.route('/receipts/<int:receipt_id>/delete', methods=['POST'])
@login_required
@permission_required('purchase.manage')
def receipt_delete(receipt_id):
    ok, message = _delete_purchase_receipt(receipt_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('purchase.receipt_list'))
