"""考勤表单：打卡、后台班次参数与班次档案。"""
import json

from flask_wtf import FlaskForm
from wtforms import BooleanField, IntegerField, StringField, SubmitField
from wtforms.validators import DataRequired, InputRequired, NumberRange, Regexp


class ClockForm(FlaskForm):
    """打卡表单（动作由 POST 字段 action=in/out 指定）。"""
    submit = SubmitField('打卡')


class AttendanceConfigForm(FlaskForm):
    """后台班次参数：上下班时间与迟到/早退宽限分钟。"""
    shift_start = StringField('上班时间', validators=[
        DataRequired(), Regexp(r'^([01]\d|2[0-3]):[0-5]\d$', message='请输入 HH:MM 格式')])
    shift_end = StringField('下班时间', validators=[
        DataRequired(), Regexp(r'^([01]\d|2[0-3]):[0-5]\d$', message='请输入 HH:MM 格式')])
    # InputRequired 只校验“是否提交了该字段”，0 是合法宽限值；DataRequired 会把 0 当空值
    late_grace_min = IntegerField('迟到宽限（分钟）', validators=[
        InputRequired(message='请输入迟到宽限分钟数'), NumberRange(min=0, max=240)])
    early_grace_min = IntegerField('早退宽限（分钟）', validators=[
        InputRequired(message='请输入早退宽限分钟数'), NumberRange(min=0, max=240)])
    submit = SubmitField('保存设置')


class ShiftForm(FlaskForm):
    """班次档案：名称、编码、上下班、宽限、休息时段（文本 HH:MM-HH:MM 逗号分隔）。"""
    name = StringField('班次名称', validators=[DataRequired()])
    code = StringField('班次编码', validators=[DataRequired(),
                                          Regexp(r'^[a-z][a-z0-9_]*$', message='编码须为小写字母/数字/下划线')])
    start_time = StringField('上班时间', validators=[
        DataRequired(), Regexp(r'^([01]\d|2[0-3]):[0-5]\d$', message='请输入 HH:MM 格式')])
    end_time = StringField('下班时间', validators=[
        DataRequired(), Regexp(r'^([01]\d|2[0-3]):[0-5]\d$', message='请输入 HH:MM 格式')])
    late_grace_min = IntegerField('迟到宽限（分钟）', validators=[
        InputRequired(message='请输入迟到宽限分钟数'), NumberRange(min=0, max=240)])
    early_grace_min = IntegerField('早退宽限（分钟）', validators=[
        InputRequired(message='请输入早退宽限分钟数'), NumberRange(min=0, max=240)])
    rest_text = StringField('休息时段（如 12:00-13:00,00:00-00:30，留空无休息）')
    is_cross_day = BooleanField('跨天班次（下班时间在次日）')
    submit = SubmitField('保存班次')

    @staticmethod
    def parse_rest(text):
        """把 '12:00-13:00,00:00-00:30' 解析为 JSON 字符串；非法项忽略。"""
        import re
        pattern = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$')
        ranges = []
        for chunk in str(text or '').split(','):
            m = pattern.match(chunk.strip())
            if m:
                ranges.append({'start': '%s:%s' % (m.group(1), m.group(2)),
                               'end': '%s:%s' % (m.group(3), m.group(4))})
        return json.dumps(ranges, ensure_ascii=False)

    @staticmethod
    def format_rest(rest_list):
        """把休息时段列表格式化为文本框内容。"""
        return ','.join('%s-%s' % (r.get('start', ''), r.get('end', ''))
                        for r in rest_list if isinstance(r, dict))
