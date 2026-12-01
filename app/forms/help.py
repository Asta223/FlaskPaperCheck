"""FAQ 知识库条目表单（管理端录入/编辑）。

分类输入由模板用 datalist 提供候选，允许直接输入新分类；提问入口走 GET，无需表单。
"""
from flask_wtf import FlaskForm
from wtforms import BooleanField, IntegerField, StringField, SubmitField, TextAreaField
from wtforms.validators import InputRequired, Length, NumberRange, Optional


class FaqItemForm(FlaskForm):
    """FAQ 条目录入表单：字段与 FaqItem 模型一一对应。"""

    question = StringField('问题', validators=[
        InputRequired(message='请输入问题'),
        Length(max=255, message='问题不能超过255个字符'),
    ])
    answer = TextAreaField('答案', validators=[
        InputRequired(message='请输入答案'),
        Length(max=5000, message='答案不能超过5000个字符'),
    ])
    category = StringField('分类', default='通用', validators=[
        Optional(), Length(max=32, message='分类不能超过32个字符'),
    ])
    keywords = StringField('关键词', validators=[
        Optional(), Length(max=500, message='关键词不能超过500个字符'),
    ])
    sort_weight = IntegerField('排序权重', default=50, validators=[
        InputRequired(message='请输入排序权重'),
        NumberRange(min=0, max=100, message='排序权重需在0到100之间'),
    ])
    is_active = BooleanField('启用', default=True)
    submit = SubmitField('保存')
