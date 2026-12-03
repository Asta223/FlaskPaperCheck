"""字典翻译录入表单。"""
from flask_wtf import FlaskForm
from wtforms import BooleanField, StringField, SubmitField
from wtforms.validators import DataRequired, Length


class TranslationEntryForm(FlaskForm):
    source = StringField('中文原文', validators=[DataRequired(), Length(max=255)])
    en = StringField('英文', validators=[Length(max=500)])
    ja = StringField('日文', validators=[Length(max=500)])
    ko = StringField('韩文', validators=[Length(max=500)])
    category = StringField('分类', validators=[Length(max=64)])
    is_active = BooleanField('启用', default=True)
    submit = SubmitField('保存')
