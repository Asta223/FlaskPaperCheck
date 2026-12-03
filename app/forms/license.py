# -*- coding: utf-8 -*-
"""软件授权表单：导入许可文件、登记分期付款。"""
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import DecimalField, StringField, SubmitField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange


class LicenseImportForm(FlaskForm):
    """上传实施方签发的许可文件（JSON）。"""
    license_file = FileField('许可文件（.json）', validators=[
        FileRequired(message='请选择许可文件'),
        FileAllowed(['json'], message='许可文件必须是 JSON 格式'),
    ])
    submit = SubmitField('导入许可')


class LicensePaymentForm(FlaskForm):
    """登记一期分期付款。"""
    period = StringField('付款期间', validators=[
        DataRequired(message='请输入付款期间'),
        Length(max=16, message='付款期间过长'),
    ])
    amount = DecimalField('付款金额', validators=[
        InputRequired(message='请输入付款金额'),
        NumberRange(min=0.01, message='付款金额必须大于 0'),
    ])
    remark = StringField('备注', validators=[Length(max=200, message='备注过长')])
    submit = SubmitField('登记付款')
