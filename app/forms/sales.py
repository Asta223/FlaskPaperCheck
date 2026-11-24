"""销售表单：销售订单、发货单。明细用平行数组字段（见 routes/sales.py）。"""
from flask_wtf import FlaskForm
from wtforms import DateField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, Optional

ZERO_CHOICE = (0, '-- 无 --')


def fill_customer_choices(form) -> None:
    from app.models.partner import Customer
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.code, Customer.id).all()
    form.customer_id.choices = [ZERO_CHOICE] + [
        (c.id, '%s %s' % (c.code, c.name)) for c in customers
    ]
    # id→精确名称映射，供页面 JS 在选择客户档案时自动带出名称
    # （不从下拉文本正则抠名字，避免客户名含空格/括号时解析错）。
    form.customer_name_map = {c.id: c.name for c in customers}


def fill_order_choices(form) -> None:
    from app.models.sales import SalesOrder
    form.sales_order_id.choices = [ZERO_CHOICE] + [
        (o.id, '%s（%s）' % (o.order_no, o.customer_name))
        for o in SalesOrder.query.filter(SalesOrder.status.in_(['pending', 'partial']))
        .order_by(SalesOrder.id.desc()).limit(200).all()
    ]


def fill_delivery_choices(form) -> None:
    from app.models.material import Material
    from app.models.production import Product
    from app.models.unit import Unit
    from app.models.warehouse import Warehouse
    form.warehouse_id.choices = [
        (w.id, w.name) for w in Warehouse.query.filter_by(is_active=True).order_by(Warehouse.id).all()
    ]
    form.product_id.choices = [ZERO_CHOICE] + [
        (p.id, '%s %s' % (p.code, p.name))
        for p in Product.query.filter_by(is_active=True).order_by(Product.code).all()
    ]
    form.material_id.choices = [ZERO_CHOICE] + [
        (m.id, '%s %s' % (m.code, m.name))
        for m in Material.query.filter_by(is_active=True).order_by(Material.code).all()
    ]
    form.unit_id.choices = [ZERO_CHOICE] + [
        (u.id, u.name) for u in Unit.query.filter_by(is_active=True).order_by(Unit.code).all()
    ]


class SalesOrderForm(FlaskForm):
    customer_id = SelectField('客户', coerce=int, validators=[Optional()], default=0)
    customer_name = StringField('客户名称', validators=[Optional(), Length(max=128)])
    order_date = DateField('下单日期', validators=[Optional()], format='%Y-%m-%d')
    delivery_date = DateField('交货日期', validators=[Optional()], format='%Y-%m-%d')
    remark = StringField('备注', validators=[Optional(), Length(max=500)])
    submit = SubmitField('保存订单')


class DeliveryNoteForm(FlaskForm):
    sales_order_id = SelectField('销售订单', coerce=int, validators=[Optional()], default=0)
    warehouse_id = SelectField('发货仓库', coerce=int,
                               validators=[DataRequired(message='请选择发货仓库')])
    delivery_date = DateField('发货日期', validators=[Optional()], format='%Y-%m-%d')
    product_id = SelectField('产品', coerce=int, validators=[Optional()], default=0)
    material_id = SelectField('出库物料', coerce=int, validators=[Optional()], default=0)
    unit_id = SelectField('单位', coerce=int, validators=[Optional()], default=0)
    quantity = StringField('发货数量', validators=[Optional()])
    remark = StringField('备注', validators=[Optional(), Length(max=500)])
    submit = SubmitField('保存发货单')
