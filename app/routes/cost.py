"""成本路由：成本参数配置、工单/产品成本重算、成本记录列表。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.forms.cost import CostCalcForm, CostConfigForm, fill_cost_choices
from app.models.cost import CostConfig, CostRecord
from app.models.production import Product, WorkOrder
from app.services.cost_service import (
    calculate_product_cost, calculate_work_order_cost, save_record,
)
from app.services.log_service import log_operation
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required

bp = Blueprint('cost', __name__, url_prefix='/cost')


@bp.route('/config', methods=['GET', 'POST'])
@login_required
@permission_required('cost.manage')
def config():
    cfg = CostConfig.get_or_create()
    form = CostConfigForm(obj=cfg)
    if request.method == 'POST':
        if not form.validate_on_submit():
            flash('成本参数表单校验失败，请检查输入', 'danger')
        else:
            cfg.labor_rate = form.labor_rate.data
            cfg.remark = (form.remark.data or '').strip()
            cfg.updated_by = current_user.id
            from app.utils.time_utils import now
            cfg.updated_at = now()
            log_operation(module='cost', action='update', target_type='cost_config',
                          target_id=cfg.id, summary='保存人工费率 %s 元/小时' % cfg.labor_rate,
                          operator_id=current_user.id)
            db.session.commit()
            flash('成本参数已保存', 'success')
            return redirect(url_for('cost.config'))
    return render_template('cost/config.html', form=form, cfg=cfg)


@bp.route('/records')
@login_required
@permission_required('cost.view')
def record_list():
    pagination = paginate_latest(CostRecord.query, CostRecord,
                                 CostRecord.calculated_at.desc())
    return render_template('cost/record_list.html', pagination=pagination,
                           labels=CostRecord.SCOPE_LABELS)


def _build_preview(target, target_id, quantity):
    """按服务端口径重算预览（不写库）；目标无效返回 None。"""
    if target == 'work_order' and target_id:
        order = db.session.get(WorkOrder, target_id)
        if order:
            return calculate_work_order_cost(order)
    elif target == 'product' and target_id:
        product = db.session.get(Product, target_id)
        if product:
            return calculate_product_cost(product, quantity or 1)
    return None


@bp.route('/calculate', methods=['GET', 'POST'])
@login_required
@permission_required('cost.manage')
def calculate():
    form = CostCalcForm()
    fill_cost_choices(form)
    preview = None
    if request.method == 'POST':
        valid = form.validate_on_submit()
        if not valid:
            flash('成本重算表单校验失败，请检查核算对象后重试', 'danger')
        # 无论是否保存，都按提交参数重算预览，避免失败后结果丢失。
        preview = _build_preview(
            request.form.get('target'),
            request.form.get('work_order_id', type=int)
            if request.form.get('target') == 'work_order'
            else request.form.get('product_id', type=int),
            request.form.get('quantity', type=int),
        )
        if not valid:
            pass  # 预览已保留，用户可直接重试保存
        elif preview is None:
            flash('请选择有效的核算对象', 'danger')
        elif 'save' in request.form:
            rec = save_record(preview, current_user.id)
            db.session.flush()
            log_operation(module='cost', action='create', target_type='cost_record',
                          target_id=rec.id,
                          summary='核算 %s「%s」成本 ¥%s' % (
                              CostRecord.SCOPE_LABELS.get(preview['scope'], ''),
                              preview['target_name'], preview['total_cost']),
                          operator_id=current_user.id)
            db.session.commit()
            flash('成本核算结果已保存', 'success')
            return redirect(url_for('cost.record_list'))
    return render_template('cost/calculate.html', form=form, preview=preview,
                           labels=CostRecord.SCOPE_LABELS)
