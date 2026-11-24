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
from app.services.log_service import log_operation
from app.services.sales_service import (
    SalesServiceError, confirm_delivery, create_delivery_no, create_order_no,
    reverse_delivery, restore_delivery,
)
from app.services.soft_delete_service import mark_deleted
from app.services.unit_service import resolve_base_quantity, UnitConversionError
from app.utils.permissions import permission_required
from app.utils.time_utils import today

bp = Blueprint('sales', __name__, url_prefix='/sales')


def _save_order_items(order) -> str:
    """按平行数组物理替换订单明细；返回错误提示（空=成功）。"""
    seen = set()
    picked = []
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
                                 SalesOrder.customer_name.like('%%%s%%' % keyword)))
    orders = query.order_by(SalesOrder.id.desc()).limit(200).all()
    return render_template('sales/order_list.html', orders=orders, keyword=keyword,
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


@bp.route('/orders/<int:order_id>/delete', methods=['POST'])
@login_required
@permission_required('sales.manage')
def order_delete(order_id):
    order = db.get_or_404(SalesOrder, order_id)
    if any(d.status == 'confirmed' for d in order.deliveries):
        flash('该订单已有确认发货单，请先处理发货单再删除订单', 'danger')
        return redirect(url_for('sales.order_list'))
    mark_deleted(order, module='sales', target_type='sales_order',
                 operator_id=current_user.id,
                 summary='删除销售订单 %s' % order.order_no)
    flash('销售订单 %s 已删除（可在回收站恢复）' % order.order_no, 'success')
    return redirect(url_for('sales.order_list'))


# ---------------- 发货单 ----------------

@bp.route('/deliveries')
@login_required
@permission_required('sales.view')
def delivery_list():
    keyword = (request.args.get('keyword') or '').strip()
    query = DeliveryNote.query
    if keyword:
        query = query.filter(or_(DeliveryNote.delivery_no.like('%%%s%%' % keyword),
                                 DeliveryNote.customer_name.like('%%%s%%' % keyword)))
    deliveries = query.order_by(DeliveryNote.id.desc()).limit(200).all()
    return render_template('sales/delivery_list.html', deliveries=deliveries, keyword=keyword,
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
    # 单物料快速录入：若选了出库物料与数量，生成一行明细；否则允许空单后到详情页补
    if form.material_id.data and form.quantity.data:
        qty = request.form.get('quantity', type=int)
        if not qty or qty <= 0:
            flash('发货数量必须为正整数', 'danger')
            return render_template('sales/delivery_form.html', **form_context)
        material = db.session.get(Material, form.material_id.data)
        product = db.session.get(Product, form.product_id.data) if form.product_id.data else None
        unit = db.session.get(Unit, form.unit_id.data) if form.unit_id.data else None
        _conv = None
        try:
            if unit:
                base_qty, _conv, unit = resolve_base_quantity(material, unit.id, qty)
            else:
                base_qty = qty
        except UnitConversionError as exc:
            flash(str(exc), 'danger')
            return render_template('sales/delivery_form.html', **form_context)
        item = DeliveryNoteItem(
            delivery=delivery, product_id=product.id if product else None,
            product_name=product.name if product else (material.name if material else ''),
            material_id=material.id, material_name=material.name,
            quantity=base_qty, unit_id=unit.id if unit else None,
            unit_name=unit.name if unit else '', factor=(_conv.factor if unit and _conv else None),
            input_quantity=qty,
        )
        db.session.add(item)
    db.session.add(delivery)
    log_operation(module='sales', action='create', target_type='delivery_note',
                  target_id=delivery.id, summary='创建发货单 %s' % delivery.delivery_no,
                  operator_id=current_user.id)
    db.session.commit()
    flash('发货单 %s 已保存，请在详情页确认发货' % delivery.delivery_no, 'success')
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


@bp.route('/deliveries/<int:delivery_id>/delete', methods=['POST'])
@login_required
@permission_required('sales.manage')
def delivery_delete(delivery_id):
    delivery = db.get_or_404(DeliveryNote, delivery_id)
    if delivery.status == 'confirmed':
        try:
            reverse_delivery(delivery, current_user.id)
        except Exception as exc:
            flash('冲销库存失败：%s' % exc, 'danger')
            return redirect(url_for('sales.delivery_list'))
    mark_deleted(delivery, module='sales', target_type='delivery_note',
                 operator_id=current_user.id,
                 summary='删除发货单 %s' % delivery.delivery_no)
    flash('发货单 %s 已删除（可在回收站恢复）' % delivery.delivery_no, 'success')
    return redirect(url_for('sales.delivery_list'))


# ---------------- 回收站钩子 ----------------

def on_restore_delivery(delivery: DeliveryNote) -> None:
    """回收站恢复发货单回调（由 system.recycle 调用）。"""
    if delivery.status == 'draft' and any(i.stock_doc_id for i in delivery.items):
        restore_delivery(delivery, current_user.id)
