# -*- coding: utf-8 -*-
"""标签模板表单。"""
from flask_wtf import FlaskForm
from wtforms import BooleanField, IntegerField, SelectField, SelectMultipleField, \
    StringField, SubmitField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange


class LabelTemplateForm(FlaskForm):
    """标签模板定义；展示字段使用多选下拉。"""
    name = StringField('模板名称', validators=[
        DataRequired(message='请输入模板名称'), Length(max=100, message='模板名称过长'),
    ])
    source_type = SelectField('业务对象', choices=[], validators=[
        DataRequired(message='请选择业务对象'),
    ])
    barcode_format = SelectField('编码类型', choices=[
        ('code128', '条形码 CODE128'), ('qr', '二维码 QR'),
    ], validators=[DataRequired(message='请选择编码类型')])
    title = StringField('标签标题', validators=[Length(max=80, message='标题过长')])
    field_keys = SelectMultipleField('展示字段', choices=[])
    width_mm = IntegerField('宽度(mm)', default=60, validators=[
        InputRequired(message='请输入宽度'), NumberRange(min=20, max=200, message='宽度需在 20~200mm'),
    ])
    height_mm = IntegerField('高度(mm)', default=40, validators=[
        InputRequired(message='请输入高度'), NumberRange(min=15, max=200, message='高度需在 15~200mm'),
    ])
    font_size = IntegerField('字号(px)', default=11, validators=[
        InputRequired(message='请输入字号'), NumberRange(min=8, max=24, message='字号需在 8~24px'),
    ])
    is_default = BooleanField('设为该业务对象默认模板')
    submit = SubmitField('保存模板')


class PrintForm(FlaskForm):
    """打印页仅用 CSRF 令牌，业务对象与记录由平行表单行提交。"""
