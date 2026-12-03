"""成本表单：成本参数、成本重算。"""
from flask_wtf import FlaskForm
from wtforms import FloatField, IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Optional

ZERO_CHOICE = (0, '-- 请选择 --')


def fill_cost_choices(form) -> None:
    """填充核算对象下拉项。

    注意：提交阶段（保存预览结果）也必须让目标 id 出现在 choices 中，否则
    SelectField 会判 "Not a valid choice"，导致保存静默失败、预览结果丢失。
    因此当 form 已随请求提交时，把请求里的目标 id 补进选项（只读回显，不新增数据）。
    """
    from flask import request, has_request_context
    from app.models.production import Product, WorkOrder
    form.work_order_id.choices = [ZERO_CHOICE] + [
        (o.id, '%s（%s）' % (o.order_no, o.product_name))
        for o in WorkOrder.query.order_by(WorkOrder.id.desc()).limit(200).all()
    ]
    form.product_id.choices = [ZERO_CHOICE] + [
        (p.id, '%s %s' % (p.code, p.name))
        for p in Product.query.filter_by(is_active=True).order_by(Product.code).all()
    ]
    if not (has_request_context() and request.method == 'POST'):
        return
    # 提交的目标可能在下拉 200 条之外，或已完结/停用；补进选项保证校验通过。
    for field_name, model, label in (
        ('work_order_id', WorkOrder, lambda o: '%s（%s）' % (o.order_no, o.product_name)),
        ('product_id', Product, lambda p: '%s %s' % (p.code, p.name)),
    ):
        raw = request.form.get(field_name, type=int)
        if not raw:
            continue
        field = getattr(form, field_name)
        if any(choice_id == raw for choice_id, _ in field.choices):
            continue
        from app import db
        obj = db.session.get(model, raw)
        if obj is not None:
            field.choices.append((raw, label(obj)))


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
