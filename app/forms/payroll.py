"""薪资表单：薪资档案、月度薪资单生成、薪资单编辑。"""
from flask_wtf import FlaskForm
from wtforms import FloatField, HiddenField, IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Optional

ZERO_CHOICE = (0, '-- 请选择 --')


def fill_employee_choices(form) -> None:
    from app.models.user import User
    form.user_id.choices = [ZERO_CHOICE] + [
        (u.id, '%s %s' % (u.employee_no, u.name))
        for u in User.query.filter_by(is_active=True).order_by(User.employee_no).all()
    ]


class SalaryProfileForm(FlaskForm):
    user_id = SelectField('员工', coerce=int, validators=[DataRequired(message='请选择员工')])
    monthly_base = FloatField('月基本工资（元）', validators=[
        DataRequired(message='请输入月基本工资'), NumberRange(min=0, message='工资不能为负'),
    ])
    hourly_rate = FloatField('小时工资率（元/小时）', validators=[
        DataRequired(message='请输入小时工资率'), NumberRange(min=0, message='费率不能为负'),
    ])
    remark = StringField('备注', validators=[Optional()])
    submit = SubmitField('保存档案')


class SalaryRecordForm(FlaskForm):
    user_id = SelectField('员工', coerce=int, validators=[DataRequired(message='请选择员工')])
    period = StringField('薪资月份（YYYY-MM）', validators=[
        DataRequired(message='请输入薪资月份'),
    ])
    overtime_hours = FloatField('加班小时数', validators=[
        Optional(), NumberRange(min=0, message='加班小时不能为负'),
    ])
    allowance = FloatField('补贴（元）', validators=[
        Optional(), NumberRange(min=0, message='补贴不能为负'),
    ])
    deduction = FloatField('其他扣款（元）', validators=[
        Optional(), NumberRange(min=0, message='扣款不能为负'),
    ])
    remark = StringField('备注', validators=[Optional()])
    submit = SubmitField('生成薪资单')
