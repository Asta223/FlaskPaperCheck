"""加班表单：申请（日期/时段/类型/事由）、审批（意见）。"""
from flask_wtf import FlaskForm
from wtforms import DateField, SelectField, TextAreaField, TimeField, SubmitField
from wtforms.validators import DataRequired, Length, ValidationError

from app.utils.time_utils import today

OVERTIME_TYPES = [('工作日', '工作日'), ('周末', '周末'), ('法定节假日', '法定节假日')]


class OvertimeApplyForm(FlaskForm):
    """加班申请表单：结束时间 ≤ 开始时间视为跨天到次日。"""
    work_date = DateField('加班日期', format='%Y-%m-%d', default=today,
                          validators=[DataRequired(message='请选择加班日期')])
    start_time = TimeField('开始时间', format='%H:%M',
                           validators=[DataRequired(message='请选择开始时间')])
    end_time = TimeField('结束时间', format='%H:%M',
                         validators=[DataRequired(message='请选择结束时间')])
    overtime_type = SelectField('加班类型', choices=OVERTIME_TYPES,
                                validators=[DataRequired(message='请选择加班类型')])
    reason = TextAreaField('加班事由', validators=[DataRequired(message='请填写加班事由'),
                                                 Length(max=500)])
    submit = SubmitField('提交申请')

    def validate_end_time(self, field):
        """起止时间不能相同（跨天由 end<=start 表示，但相等无意义）。"""
        start = self.start_time.data
        if start and field.data and field.data == start:
            raise ValidationError('结束时间不能与开始时间相同')


class OvertimeApproveForm(FlaskForm):
    """审批意见表单（决定由 POST 字段 decision=approve/reject 指定）。"""
    approve_comment = TextAreaField('审批意见', validators=[Length(max=500)])
    submit = SubmitField('提交审批')
