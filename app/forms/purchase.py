"""采购表单：采购订单、收货单。明细用平行数组字段。"""
from flask_wtf import FlaskForm
from wtforms import DateField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, Optional

ZERO_CHOICE = (0, '-- 无 --')


def fill_supplier_choices(form) -> None:
    from app.models.partner import Supplier
    form.supplier_id.choices = [ZERO_CHOICE] + [
        (s.id, '%s %s' % (s.code, s.name))
        for s in Supplier.query.filter_by(is_active=True).order_by(Supplier.code).all()
    ]


def fill_material_choices(form) -> None:
    from app.models.material import Material
    form.material_id.choices = [ZERO_CHOICE] + [
        (m.id, '%s %s' % (m.code, m.name))
        for m in Material.query.filter_by(is_active=True).order_by(Material.code).all()
    ]


def fill_purchase_order_choices(form) -> None:
    from app.models.purchase import PurchaseOrder
    form.purchase_order_id.choices = [ZERO_CHOICE] + [
        (o.id, '%s（%s）' % (o.order_no, o.supplier_name))
        for o in PurchaseOrder.query.filter(PurchaseOrder.status.in_(['pending', 'partial']))
        .order_by(PurchaseOrder.id.desc()).limit(200).all()
    ]


def fill_receipt_choices(form) -> None:
    from app.models.material import Material
    from app.models.unit import Unit
    from app.models.warehouse import Warehouse
    form.warehouse_id.choices = [
        (w.id, w.name) for w in Warehouse.query.filter_by(is_active=True).order_by(Warehouse.id).all()
    ]
    form.material_id.choices = [ZERO_CHOICE] + [
        (m.id, '%s %s' % (m.code, m.name))
        for m in Material.query.filter_by(is_active=True).order_by(Material.code).all()
    ]
    form.unit_id.choices = [ZERO_CHOICE] + [
        (u.id, u.name) for u in Unit.query.filter_by(is_active=True).order_by(Unit.code).all()
    ]


class PurchaseOrderForm(FlaskForm):
    supplier_id = SelectField('供应商', coerce=int, validators=[Optional()], default=0)
    supplier_name = StringField('供应商名称', validators=[Optional(), Length(max=128)])
    order_date = DateField('下单日期', validators=[Optional()], format='%Y-%m-%d')
    delivery_date = DateField('预计到货日期', validators=[Optional()], format='%Y-%m-%d')
    remark = StringField('备注', validators=[Optional(), Length(max=500)])
    submit = SubmitField('保存订单')


class PurchaseReceiptForm(FlaskForm):
    purchase_order_id = SelectField('采购订单', coerce=int, validators=[Optional()], default=0)
    warehouse_id = SelectField('收货仓库', coerce=int,
                               validators=[DataRequired(message='请选择收货仓库')])
    receipt_date = DateField('收货日期', validators=[Optional()], format='%Y-%m-%d')
    material_id = SelectField('入库物料', coerce=int, validators=[Optional()], default=0)
    unit_id = SelectField('单位', coerce=int, validators=[Optional()], default=0)
    quantity = StringField('收货数量', validators=[Optional()])
    remark = StringField('备注', validators=[Optional(), Length(max=500)])
    submit = SubmitField('保存收货单')
