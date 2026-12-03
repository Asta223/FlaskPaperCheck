# -*- coding: utf-8 -*-
"""自定义报表定义表单（关联/字段/条件/排序行由模板动态增删）。"""
from flask_wtf import FlaskForm
from wtforms import IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange


class CustomReportForm(FlaskForm):
    """报表基本信息；动态行通过 request.form.getlist 读取。"""
    name = StringField('报表名称', validators=[
        DataRequired(message='请输入报表名称'),
        Length(max=100, message='报表名称过长'),
    ])
    description = StringField('用途说明', validators=[
        Length(max=500, message='说明过长'),
    ])
    base_table = SelectField('主表', choices=[], validators=[
        DataRequired(message='请选择主表'),
    ])
    max_rows = IntegerField('单次最多返回行数', default=1000, validators=[
        InputRequired(message='请输入返回行数'),
        NumberRange(min=1, max=5000, message='返回行数需在 1~5000 之间'),
    ])
    submit = SubmitField('保存报表')
