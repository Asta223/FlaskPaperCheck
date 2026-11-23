"""仓储作业表单：盘点单、调拨单（盘点明细以平行数组动态录入）。"""
from flask_wtf import FlaskForm
from wtforms import DateField, IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Optional

ZERO_CHOICE = (0, '-- 请选择 --')


def _warehouse_choices():
    from app.models.warehouse import Warehouse
    return [(w.id, w.name) for w in Warehouse.query.filter_by(is_active=True)
            .order_by(Warehouse.id).all()]


def fill_taking_choices(form) -> None:
    form.warehouse_id.choices = _warehouse_choices()


def fill_transfer_choices(form) -> None:
    from app.models.material import Material
    from app.models.unit import Unit

    choices = _warehouse_choices()
    form.from_wh_id.choices = choices
    form.to_wh_id.choices = choices
    form.material_id.choices = [ZERO_CHOICE] + [
        (m.id, '%s %s' % (m.code, m.name))
        for m in Material.query.filter_by(is_active=True).order_by(Material.code).all()
    ]
    form.unit_id.choices = [ZERO_CHOICE] + [
        (u.id, u.name) for u in Unit.query.filter_by(is_active=True).order_by(Unit.code).all()
    ]


class StocktakingForm(FlaskForm):
    warehouse_id = SelectField('盘点仓库', coerce=int, validators=[DataRequired(message='请选择仓库')])
    taking_date = DateField('盘点日期', validators=[DataRequired(message='请选择盘点日期')])
    remark = StringField('备注', validators=[Optional()])
    submit = SubmitField('保存盘点单')


class StockTransferForm(FlaskForm):
    from_wh_id = SelectField('调出仓库', coerce=int, validators=[DataRequired(message='请选择调出仓库')])
    to_wh_id = SelectField('调入仓库', coerce=int, validators=[DataRequired(message='请选择调入仓库')])
    material_id = SelectField('物料', coerce=int, validators=[DataRequired(message='请选择物料')])
    unit_id = SelectField('单位', coerce=int, validators=[Optional()], default=0)
    quantity = IntegerField('调拨数量', validators=[
        DataRequired(message='请输入调拨数量'), NumberRange(min=1, message='数量必须大于0'),
    ])
    transfer_date = DateField('调拨日期', validators=[DataRequired(message='请选择调拨日期')])
    remark = StringField('备注', validators=[Optional()])
    submit = SubmitField('保存调拨单')
