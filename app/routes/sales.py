"""销售路由：销售订单（客户+产品明细）与发货单（确认出库、软删冲销）。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.forms.sales import (
    DeliveryNoteForm, SalesOrderForm, fill_customer_choices, fill_delivery_choices,
    fill_order_choices,
)
from app.forms.unit import validate_unit_name
from app.models.material import Material
from app.models.partner import Customer
from app.models.production import Product
from app.models.sales import DeliveryNote, DeliveryNoteItem, SalesOrder, SalesOrderItem
from app.models.unit import Unit
from app.services.bulk_delete_service import register_bulk_delete
from app.services.log_service import log_operation
from app.services.sales_service import (
    SalesServiceError, confirm_delivery, create_delivery_no, create_order_no,
    reverse_delivery, restore_delivery,
)
from app.services.soft_delete_service import mark_deleted
from app.services.unit_service import resolve_base_quantity, UnitConversionError
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required
from app.utils.time_utils import today

bp = Blueprint('sales', __name__, url_prefix='/sales')


def _save_order_items(order) -> str:
    """按明细行物理替换订单明细；返回错误提示（空=成功）。

    新格式按「行索引」标识每一行（row_index + product_id_<i> 等），
    同一产品可以有多行（不同单位/单价）；旧格式 product_ids + qty_<产品id>
    仍兼容历史脚本/测试，但不能表达重复产品。
    """
    picked = []
    if request.form.get('items_format') == 'row':
        for raw_idx in request.form.getlist('row_index'):
            idx = str(raw_idx)
            if not idx.isdigit():
                continue
            pid = request.form.get('product_id_%s' % idx, type=int)
            if not pid:
                return '第 %d 行请选择产品' % (len(picked) + 1)
            product = db.session.get(Product, pid)
            if product is None or not product.is_active:
                return '所选产品不存在或已停用'
            qty = request.form.get('qty_%s' % idx, type=int)
            price = request.form.get('price_%s' % idx, type=float)
            valid_unit, unit_name = validate_unit_name(
                request.form.get('unit_name_%s' % idx), product.unit or '')
            if not valid_unit:
                return '产品「%s」的单位必须取自单位档案' % product.name
            if not qty or qty <= 0:
                return '产品「%s」的订购数量必须大于 0' % product.name
            if price is None or price < 0:
                return '产品「%s」的单价必须大于等于 0' % product.name
            picked.append((pid, product.name, unit_name, qty, price, round(qty * price, 2)))
    else:
        seen = set()
        for pid in request.form.getlist('product_ids', type=int):
            if not pid or pid in seen:
                continue
            seen.add(pid)
            product = db.session.get(Product, pid)
            if product is None or not product.is_active:
                return '所选产品不存在或已停用'
            qty = request.form.get('qty_%d' % pid, type=int)
            price = request.form.get('price_%d' % pid, type=float)
            valid_unit, unit_name = validate_unit_name(
                request.form.get('unit_name_%d' % pid), product.unit or '')
            if not valid_unit:
                return '产品「%s」的单位必须取自单位档案' % product.name
            if not qty or qty <= 0:
                return '产品「%s」的订购数量必须大于 0' % product.name
            if price is None or price < 0:
                return '产品「%s」的单价必须大于等于 0' % product.name
            amount = round(qty * price, 2)
            picked.append((pid, product.name, unit_name, qty, price, amount))
    SalesOrderItem.query.filter_by(order_id=order.id).delete(synchronize_session=False)
    db.session.add_all([
        SalesOrderItem(order_id=order.id, product_id=pid, product_name=name,
                       unit_name=unit_name, quantity=qty, unit_price=price, amount=amt)
        for pid, name, unit_name, qty, price, amt in picked
    ])
    db.session.expire(order, ['items'])
    order.refresh_total()
    return ''


# ---------------- 销售订单 ----------------

@bp.route('/orders')
@login_required
@permission_required('sales.view')
def order_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = SalesOrder.query
    if keyword:
        query = query.filter(or_(SalesOrder.order_no.like('%%%s%%' % keyword),
                                 SalesOrder.customer_name.like('%%%s%%' % keyword),
                                 SalesOrder.remark.like('%%%s%%' % keyword)))
    pagination = paginate_latest(query, SalesOrder)
    return render_template('sales/order_list.html', pagination=pagination, keyword=keyword,
                           labels=SalesOrder.STATUS_LABELS)


@bp.route('/orders/new', methods=['GET', 'POST'])
@login_required
@permission_required('sales.manage')
def order_new():
    form = SalesOrderForm()
    fill_customer_choices(form)
    products = Product.query.filter_by(is_active=True).order_by(Product.code).all()
    if request.method == 'GET':
        if not form.order_date.data:
            form.order_date.data = today()
        return render_template('sales/order_form.html', form=form, order=None, products=products)
    if not form.validate_on_submit():
        flash('销售订单表单校验失败，请检查输入', 'danger')
        return render_template('sales/order_form.html', form=form, order=None, products=products)
    customer = db.session.get(Customer, form.customer_id.data) if form.customer_id.data else None
    order = SalesOrder(
        order_no=create_order_no(),
        customer_id=customer.id if customer else None,
        customer_name=(customer.name if customer else (form.customer_name.data or '').strip()),
        order_date=form.order_date.data, delivery_date=form.delivery_date.data,
        status='pending', total_amount=0, remark=(form.remark.data or '').strip(),
        created_by=current_user.id,
    )
    db.session.add(order)
    db.session.flush()
    error = _save_order_items(order)
    if error:
        db.session.rollback()
        flash(error, 'danger')
        return render_template('sales/order_form.html', form=form, order=None, products=products)
    log_operation(module='sales', action='create', target_type='sales_order',
                  target_id=order.id, summary='创建销售订单 %s（%s）' % (order.order_no, order.customer_name),
                  operator_id=current_user.id)
    db.session.commit()
    flash('销售订单 %s 已创建' % order.order_no, 'success')
    return redirect(url_for('sales.order_list'))


@bp.route('/orders/<int:order_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('sales.manage')
def order_edit(order_id):
    order = db.get_or_404(SalesOrder, order_id)
    form = SalesOrderForm(obj=order)
    fill_customer_choices(form)
    products = Product.query.filter_by(is_active=True).order_by(Product.code).all()
    if request.method == 'GET':
        return render_template('sales/order_form.html', form=form, order=order, products=products,
                               items=order.items)
    if not form.validate_on_submit():
        flash('销售订单表单校验失败，请检查输入', 'danger')
        return render_template('sales/order_form.html', form=form, order=order, products=products,
                               items=order.items)
    customer = db.session.get(Customer, form.customer_id.data) if form.customer_id.data else None
    order.customer_id = customer.id if customer else None
    order.customer_name = customer.name if customer else (form.customer_name.data or '').strip()
    order.order_date = form.order_date.data
    order.delivery_date = form.delivery_date.data
    order.remark = (form.remark.data or '').strip()
    error = _save_order_items(order)
    if error:
        db.session.rollback()
        flash(error, 'danger')
        return redirect(url_for('sales.order_edit', order_id=order_id))
    log_operation(module='sales', action='update', target_type='sales_order',
                  target_id=order.id, summary='保存销售订单 %s' % order.order_no,
                  operator_id=current_user.id)
    db.session.commit()
    flash('销售订单 %s 已保存' % order.order_no, 'success')
    return redirect(url_for('sales.order_list'))


@register_bulk_delete('sales_order', permission='sales.manage', label='销售订单')
def _delete_sales_order(order_id):
    """销售订单软删除统一 handler：单条路由与批量删除共用。"""
    order = db.get_or_404(SalesOrder, order_id)
    if any(d.status == 'confirmed' for d in order.deliveries):
        return False, '该订单已有确认发货单，请先处理发货单再删除订单'
    order_no = order.order_no
    mark_deleted(order, module='sales', target_type='sales_order',
                 operator_id=current_user.id,
                 summary='删除销售订单 %s' % order_no)
    return True, '销售订单 %s 已删除（可在回收站恢复）' % order_no


@bp.route('/orders/<int:order_id>/delete', methods=['POST'])
@login_required
@permission_required('sales.manage')
def order_delete(order_id):
    ok, message = _delete_sales_order(order_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('sales.order_list'))


# ---------------- 发货单 ----------------

def _delivery_order_payload(order_ids) -> dict:
    """给新建页 JS 用的订单未发明细（含 BOM 默认出库物料与单件用量）。"""
    from app.models.production import BomItem

    if not order_ids:
        return {}
    orders = SalesOrder.query.filter(SalesOrder.id.in_(order_ids)).all()
    product_ids = [it.product_id for o in orders for it in o.items if it.product_id]
    bom_by_product = {}
    if product_ids:
        for bom in BomItem.query.filter(BomItem.product_id.in_(set(product_ids))).all():
            bom_by_product.setdefault(bom.product_id, bom)
    payload = {}
    for order in orders:
        rows = []
        for it in order.items:
            if it.is_deleted:
                continue
            remaining = max(0, (it.quantity or 0) - (it.shipped_qty or 0))
            if remaining <= 0:
                continue
            bom = bom_by_product.get(it.product_id)
            rows.append({
                'item_id': it.id,
                'product_id': it.product_id or 0,
                'product_name': it.product_name,
                'unit_name': it.unit_name or '',
                'ordered_qty': it.quantity or 0,
                'shipped_qty': it.shipped_qty or 0,
                'remaining_qty': remaining,
                'material_id': bom.material_id if bom else 0,
                'usage': float(bom.quantity) if bom and bom.quantity else 1.0,
            })
        payload[str(order.id)] = {
            'order_no': order.order_no,
            'customer_name': order.customer_name,
            'items': rows,
        }
    return payload


def _save_delivery_items(delivery, order) -> str:
    """按平行数组保存发货明细（支持一单多行；返回错误提示，空=成功）。"""
    indexes = request.form.getlist('row_index')
    if not indexes:
        return '请至少选择一条发货明细'
    saved = 0
    for raw_idx in indexes:
        idx = str(raw_idx)
        if not idx.isdigit():
            continue
        line_no = saved + 1
        source = request.form.get('source_%s' % idx, '')
        material_id = request.form.get('material_id_%s' % idx, type=int)
        unit_id = request.form.get('unit_id_%s' % idx, type=int) or 0
        input_qty = request.form.get('qty_%s' % idx, type=int)
        if not material_id:
            return '第 %d 行请选择出库物料' % line_no
        material = db.session.get(Material, material_id)
        if material is None or not material.is_active:
            return '第 %d 行出库物料不存在或已停用' % line_no
        if not unit_id:
            return '第 %d 行请选择单位档案中的单位' % line_no
        unit = db.session.get(Unit, unit_id)
        if unit is None or not unit.is_active:
            return '第 %d 行单位必须取自单位档案' % line_no
        if not input_qty or input_qty <= 0:
            return '第 %d 行出库数量必须大于 0' % line_no

        product_id = 0
        product_name = ''
        order_item_id = None
        order_quantity = None
        if source == 'order':
            oi_id = request.form.get('order_item_id_%s' % idx, type=int)
            if not oi_id or order is None:
                return '第 %d 行订单明细无效' % line_no
            oi = db.session.get(SalesOrderItem, oi_id)
            if oi is None or oi.is_deleted or oi.order_id != order.id:
                return '第 %d 行订单明细与所选销售订单不一致' % line_no
            remaining = max(0, (oi.quantity or 0) - (oi.shipped_qty or 0))
            product_qty = request.form.get('product_qty_%s' % idx, type=int)
            if not product_qty or product_qty <= 0:
                return '产品「%s」本次发货数量必须大于 0' % oi.product_name
            if product_qty > remaining:
                return '产品「%s」本次发货数不能超过未发数量 %d' % (oi.product_name, remaining)
            product_id = oi.product_id or 0
            product_name = oi.product_name
            order_item_id = oi.id
            order_quantity = product_qty
        else:
            product_id = request.form.get('product_id_%s' % idx, type=int) or 0
            if product_id:
                product = db.session.get(Product, product_id)
                if product is None or not product.is_active:
                    return '第 %d 行产品不存在或已停用' % line_no
                product_name = product.name

        try:
            base_qty, conv, resolved_unit = resolve_base_quantity(material, unit.id, input_qty)
        except UnitConversionError as exc:
            return '第 %d 行：%s' % (line_no, exc)
        db.session.add(DeliveryNoteItem(
            delivery=delivery, sales_order_item_id=order_item_id,
            product_id=product_id or None, product_name=product_name,
            material_id=material.id, material_name=material.name,
            quantity=base_qty, unit_id=resolved_unit.id if resolved_unit else None,
            unit_name=resolved_unit.name if resolved_unit else '',
            factor=(conv.factor if conv else None), input_quantity=input_qty,
            order_quantity=order_quantity,
        ))
        saved += 1
    if not saved:
        return '请至少选择一条发货明细'
    return ''


@bp.route('/deliveries')
@login_required
@permission_required('sales.view')
def delivery_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = DeliveryNote.query
    if keyword:
        query = query.filter(or_(DeliveryNote.delivery_no.like('%%%s%%' % keyword),
                                 DeliveryNote.customer_name.like('%%%s%%' % keyword),
                                 DeliveryNote.remark.like('%%%s%%' % keyword)))
    pagination = paginate_latest(query, DeliveryNote)
    return render_template('sales/delivery_list.html', pagination=pagination, keyword=keyword,
                           labels=DeliveryNote.STATUS_LABELS)


@bp.route('/deliveries/<int:delivery_id>')
@login_required
@permission_required('sales.view')
def delivery_detail(delivery_id):
    delivery = db.get_or_404(DeliveryNote, delivery_id)
    return render_template('sales/delivery_detail.html', delivery=delivery,
                           labels=DeliveryNote.STATUS_LABELS)


@bp.route('/deliveries/new', methods=['GET', 'POST'])
@login_required
@permission_required('sales.manage')
def delivery_new():
    form = DeliveryNoteForm()
    fill_order_choices(form)
    fill_delivery_choices(form)
    materials = Material.query.filter_by(is_active=True).order_by(Material.code).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.code).all()
    form_context = {
        'form': form, 'delivery': None,
        'materials': materials, 'products': products,
        'material_unit_map': {m.id: m.unit or '' for m in materials},
        'product_unit_map': {p.id: p.unit or '' for p in products},
        # 一单多行：订单未发明细由服务端注入，JS 按选择带出产品行
        'order_payload': _delivery_order_payload(
            [v for v, _ in form.sales_order_id.choices if v]),
        'material_options': [
            {'id': m.id, 'label': '%s %s' % (m.code, m.name), 'unit': m.unit or ''}
            for m in materials
        ],
        'product_options': [
            {'id': p.id, 'label': '%s %s' % (p.code, p.name), 'unit': p.unit or ''}
            for p in products
        ],
        'unit_options': [
            {'id': u.id, 'name': u.name} for u in
            Unit.query.filter_by(is_active=True).order_by(Unit.code).all()
        ],
    }
    if request.method == 'GET':
        if not form.delivery_date.data:
            form.delivery_date.data = today()
        return render_template('sales/delivery_form.html', **form_context)
    if not form.validate_on_submit():
        flash('发货单表单校验失败，请检查输入', 'danger')
        return render_template('sales/delivery_form.html', **form_context)
    order = db.session.get(SalesOrder, form.sales_order_id.data) if form.sales_order_id.data else None
    delivery = DeliveryNote(
        delivery_no=create_delivery_no(),
        sales_order_id=order.id if order else None,
        customer_name=order.customer_name if order else '',
        warehouse_id=form.warehouse_id.data, delivery_date=form.delivery_date.data,
        status='draft', remark=(form.remark.data or '').strip(), created_by=current_user.id,
    )
    error = _save_delivery_items(delivery, order)
    if error:
        db.session.rollback()
        flash(error, 'danger')
        return render_template('sales/delivery_form.html', **form_context)
    db.session.add(delivery)
    db.session.flush()
    log_operation(module='sales', action='create', target_type='delivery_note',
                  target_id=delivery.id, summary='创建发货单 %s（%d 行）' % (
                      delivery.delivery_no, len(delivery.items)),
                  operator_id=current_user.id)
    db.session.commit()
    flash('发货单 %s 已保存（%d 行明细），请在详情页确认发货' % (
        delivery.delivery_no, len(delivery.items)), 'success')
    return redirect(url_for('sales.delivery_detail', delivery_id=delivery.id))


@bp.route('/deliveries/<int:delivery_id>/confirm', methods=['POST'])
@login_required
@permission_required('sales.manage')
def delivery_confirm(delivery_id):
    delivery = db.get_or_404(DeliveryNote, delivery_id)
    try:
        confirm_delivery(delivery, current_user.id)
    except (SalesServiceError, Exception) as exc:
        flash('发货确认失败：%s' % exc, 'danger')
        return redirect(url_for('sales.delivery_detail', delivery_id=delivery_id))
    flash('发货单 %s 已确认，库存已扣减' % delivery.delivery_no, 'success')
    return redirect(url_for('sales.delivery_detail', delivery_id=delivery_id))


@register_bulk_delete('delivery_note', permission='sales.manage', label='发货单')
def _delete_delivery_note(delivery_id):
    """发货单软删除统一 handler：确认单先冲销库存，失败返回原文案。"""
    delivery = db.get_or_404(DeliveryNote, delivery_id)
    if delivery.status == 'confirmed':
        try:
            reverse_delivery(delivery, current_user.id)
        except Exception as exc:
            return False, '冲销库存失败：%s' % exc
    delivery_no = delivery.delivery_no
    mark_deleted(delivery, module='sales', target_type='delivery_note',
                 operator_id=current_user.id,
                 summary='删除发货单 %s' % delivery_no)
    return True, '发货单 %s 已删除（可在回收站恢复）' % delivery_no


@bp.route('/deliveries/<int:delivery_id>/delete', methods=['POST'])
@login_required
@permission_required('sales.manage')
def delivery_delete(delivery_id):
    ok, message = _delete_delivery_note(delivery_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('sales.delivery_list'))


# ---------------- 回收站钩子 ----------------

def on_restore_delivery(delivery: DeliveryNote) -> None:
    """回收站恢复发货单回调（由 system.recycle 调用）。"""
    if delivery.status == 'draft' and any(i.stock_doc_id for i in delivery.items):
        restore_delivery(delivery, current_user.id)
