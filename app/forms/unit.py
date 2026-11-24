"""单位档案与单位换算表单。"""
from flask_wtf import FlaskForm
from wtforms import FloatField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, Optional

ZERO_CHOICE = (0, '-- 无 --')


def unit_name_choices(current=None):
    """返回「单位名称」选项列表，供所有按名称存单位的表单/模板共用。

    - 值用单位名称（产品/物料/单据明细存的都是名称快照）；
    - 只列启用单位，标签带单位编码；
    - 历史数据里不在单位档案的单位追加为兼容项，避免编辑旧记录时被迫改值。
    """
    from app.models.unit import Unit

    units = Unit.query.filter_by(is_active=True).order_by(Unit.code, Unit.id).all()
    choices = [(u.name, '%s（%s）' % (u.name, u.code)) for u in units]
    existing = {name for name, _ in choices}
    if current and current not in existing:
        choices.append((current, '%s（历史单位）' % current))
    return choices, existing


def fill_unit_name_choices(form, current=None) -> None:
    """按单位档案填充档案表单的「单位名称」下拉。"""
    choices, existing = unit_name_choices(current)
    form.unit.choices = choices
    if not form.unit.data and choices:
        form.unit.data = '个' if '个' in existing else choices[0][0]


def validate_unit_name(value, fallback=''):
    """校验单位名称是否来自单位档案（或档案当前单位的历史兼容值）。

    返回 (是否合法, 规范化单位名)。用于订单明细等按名称存快照的场景，
    防止绕过页面只读/下拉提交任意自由文本。
    """
    name = (value or '').strip() or (fallback or '').strip()
    if not name:
        return True, ''
    choices, _ = unit_name_choices(fallback)
    if name in {n for n, _ in choices}:
        return True, name
    return False, name


def fill_unit_conversion_choices(form) -> None:
    """运行时填充：物料/换算单位下拉（避免模块导入期查库）。"""
    from app.models.material import Material
    from app.models.unit import Unit
    form.material_id.choices = [
        (m.id, '%s（%s）' % (m.name, m.code))
        for m in Material.query.filter_by(is_active=True).order_by(Material.code).all()
    ]
    form.unit_id.choices = [
        (u.id, '%s（%s）' % (u.name, Unit.DIMENSION_LABELS.get(u.dimension, u.dimension)))
        for u in Unit.query.filter_by(is_active=True).order_by(Unit.code).all()
    ]


class UnitForm(FlaskForm):
    """计量单位主数据表单。"""
    code = StringField('单位编码', validators=[
        DataRequired(message='请输入单位编码'), Length(max=32)])
    name = StringField('单位名称', validators=[
        DataRequired(message='请输入单位名称'), Length(max=32)])
    dimension = SelectField('量纲', choices=[
        ('quantity', '数量'), ('weight', '重量'), ('length', '长度'), ('volume', '体积'),
    ], validators=[DataRequired(message='请选择量纲')])
    remark = StringField('备注', validators=[Optional(), Length(max=255)])
    submit = SubmitField('保存')


class UnitConversionForm(FlaskForm):
    """物料单位换算表单：1 单位 = factor 基本单位。"""
    material_id = SelectField('物料', coerce=int,
                              validators=[DataRequired(message='请选择物料')])
    unit_id = SelectField('换算单位', coerce=int,
                          validators=[DataRequired(message='请选择换算单位')])
    factor = FloatField('换算系数', validators=[
        DataRequired(message='请输入换算系数'),
        NumberRange(min=0.000001, message='换算系数必须大于0'),
    ])
    remark = StringField('备注', validators=[Optional(), Length(max=255)])
    submit = SubmitField('保存换算')
