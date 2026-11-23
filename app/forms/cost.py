"""成本表单：成本参数、成本重算。"""
from flask_wtf import FlaskForm
from wtforms import FloatField, IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Optional

ZERO_CHOICE = (0, '-- 请选择 --')


def fill_cost_choices(form) -> None:
    from app.models.production import Product, WorkOrder
    form.work_order_id.choices = [ZERO_CHOICE] + [
        (o.id, '%s（%s）' % (o.order_no, o.product_name))
        for o in WorkOrder.query.order_by(WorkOrder.id.desc()).limit(200).all()
    ]
    form.product_id.choices = [ZERO_CHOICE] + [
        (p.id, '%s %s' % (p.code, p.name))
        for p in Product.query.filter_by(is_active=True).order_by(Product.code).all()
    ]


class CostConfigForm(FlaskForm):
    labor_rate = FloatField('人工费率（元/小时）', validators=[
        DataRequired(message='请输入人工费率'), NumberRange(min=0, message='费率不能为负'),
    ])
    remark = StringField('备注', validators=[Optional()])
    submit = SubmitField('保存参数')


class CostCalcForm(FlaskForm):
    target = SelectField('核算对象', choices=[('work_order', '生产工单'), ('product', '产品')])
    work_order_id = SelectField('生产工单', coerce=int, validators=[Optional()], default=0)
    product_id = SelectField('产品', coerce=int, validators=[Optional()], default=0)
    quantity = IntegerField('核算数量（产品用）', validators=[Optional()], default=1)
    submit = SubmitField('重新核算')
