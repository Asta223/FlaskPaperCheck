"""质检表单：质检单主信息（检验项目明细在模板中以平行数组动态录入）。"""
from flask_wtf import FlaskForm
from wtforms import DateField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Optional

ZERO_CHOICE = (0, '-- 请选择 --')


def fill_quality_choices(form) -> None:
    """填充质检单所有下拉选项；仅展示未删除/在用主数据。"""
    from app.models.material import Material
    from app.models.partner import Supplier
    from app.models.production import DefectReason, Product, WorkOrder
    from app.models.user import User

    form.material_id.choices = [ZERO_CHOICE] + [
        (m.id, '%s %s' % (m.code, m.name))
        for m in Material.query.filter_by(is_active=True).order_by(Material.code).all()
    ]
    form.product_id.choices = [ZERO_CHOICE] + [
        (p.id, '%s %s' % (p.code, p.name))
        for p in Product.query.filter_by(is_active=True).order_by(Product.code).all()
    ]
    work_orders = []
    for o in WorkOrder.query.order_by(WorkOrder.id.desc()).limit(200).all():
        label = o.product_name or (o.product.name if o.product else '')
        work_orders.append((o.id, ('%s %s' % (o.order_no, label)).strip()))
    form.work_order_id.choices = [ZERO_CHOICE] + work_orders
    form.supplier_id.choices = [ZERO_CHOICE] + [
        (s.id, '%s %s' % (s.code, s.name))
        for s in Supplier.query.order_by(Supplier.code).all()
    ]
    form.inspector_id.choices = [ZERO_CHOICE] + [
        (u.id, '%s %s' % (u.employee_no, u.name))
        for u in User.query.filter_by(is_active=True).order_by(User.employee_no).all()
    ]
    form.defect_reason_id.choices = [ZERO_CHOICE] + [
        (r.id, '%s %s' % (r.code, r.name))
        for r in DefectReason.query.order_by(DefectReason.code).all()
    ]


class InspectionForm(FlaskForm):
    type = SelectField('检验类型', coerce=str, choices=[
        ('iqc', '来料检验(IQC)'), ('ipqc', '制程检验(IPQC)'), ('oqc', '出货检验(OQC)'),
    ])
    source_type = SelectField('来源类别', coerce=str, choices=[
        ('purchase', '采购来料'), ('production', '生产工单'),
        ('product', '成品入库'), ('other', '其他'),
    ])
    source_name = StringField('来源单号/说明', validators=[Optional()])
    material_id = SelectField('被检物料', coerce=int, validators=[Optional()])
    product_id = SelectField('被检产品', coerce=int, validators=[Optional()])
    work_order_id = SelectField('关联工单', coerce=int, validators=[Optional()])
    supplier_id = SelectField('关联供应商', coerce=int, validators=[Optional()])
    inspection_date = DateField('检验日期', validators=[DataRequired(message='请选择检验日期')])
    inspector_id = SelectField('检验员', coerce=int, validators=[Optional()])
    defect_reason_id = SelectField('不良原因（不合格必填）', coerce=int, validators=[Optional()])
    remark = StringField('备注', validators=[Optional()])
    submit = SubmitField('保存质检单')
