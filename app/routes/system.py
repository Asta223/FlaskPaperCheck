"""系统通用路由：操作日志、回收站、批量删除统一入口。"""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from app import db
from app.forms.attendance import AttendanceConfigForm, ShiftForm
from app.models.attendance import AttendanceRecord
from app.models.chat import ChatMessage
from app.models.cost import CostRecord
from app.models.file import FactoryFile, FileCategory
from app.models.help import FaqItem
from app.models.i18n import TranslationEntry
from app.models.leave import LeaveRequest
from app.models.overtime import OvertimeRequest
from app.models.material import Material, MaterialCategory
from app.models.org import Department
from app.models.shift import Shift
from app.models.partner import Customer, Supplier
from app.models.payroll import SalaryProfile, SalaryRecord
from app.models.production import (BomItem, DefectReason, Process, Product, ProcessRoute,
                                   ProcessRouteItem, WorkOrder, WorkOrderStep)
from app.models.rbac import Role
from app.models.purchase import PurchaseOrder, PurchaseReceipt
from app.models.quality import InspectionOrder
from app.models.stockops import Stocktaking, StockTransfer
from app.models.sales import DeliveryNote, SalesOrder
from app.models.system import OperationLog
from app.models.unit import Unit, UnitConversion
from app.models.user import User
from app.models.warehouse import StockDocument, Warehouse
from app.services import attendance_config_service, shift_service
from app.services.log_service import log_operation
from app.services.bulk_delete_service import register_bulk_delete, run_bulk_delete
from app.services.config_i18n import config_text as ct
from app.services.inventory_service import InsufficientStockError, restore_stock_document
from app.services.soft_delete_service import purge_record, restore_record
from app.utils.delete_guard import USER_PURGE_TABLES, find_references, format_references
from app.utils.i18n_context import t
from app.utils.pagination import paginate_items, paginate_latest
from app.utils.permissions import permission_required
from app.utils.time_utils import today

bp = Blueprint('system', __name__, url_prefix='/system')


def _describe(obj, type_key: str) -> str:
    """回收站展示摘要（短文本，便于管理员判断该不该恢复）。"""
    if type_key == 'user':
        return '%s（%s）' % (obj.display_name(), obj.employee_no)
    if type_key == 'work_order':
        return '%s %s' % (obj.order_no, obj.product_name)
    if type_key == 'work_order_step':
        return '%s（工单#%s）' % (ct(obj.name), obj.work_order_id)
    if type_key == 'material':
        return '%s %s' % (obj.code, obj.name)
    if type_key == 'cost_record':
        return '%s（¥%s）' % (obj.target_name, obj.total_cost)
    if type_key == 'salary_record':
        return '%s %s（实发 ¥%s）' % (
            obj.user.display_name() if obj.user else '#%s' % obj.user_id,
            obj.period, obj.net_pay)
    if type_key == 'stocktaking':
        return '%s（%s，%s）' % (obj.taking_no,
                               ct(obj.warehouse.name) if obj.warehouse else '未知仓库',
                               ct(Stocktaking.STATUS_LABELS.get(obj.status, obj.status)))
    if type_key == 'stock_transfer':
        return '%s %s ×%s' % (obj.transfer_no, obj.material_name, obj.quantity)
    if type_key == 'inspection_order':
        return '%s %s（%s）' % (
            obj.inspection_no, obj.object_name(),
            ct(InspectionOrder.RESULT_LABELS.get(obj.result, obj.result)))
    if type_key == 'salary_profile':
        return '%s 月薪 ¥%s' % (
            obj.user.display_name() if obj.user else '#%s' % obj.user_id, obj.monthly_base)
    if type_key == 'stock_document':
        return '%s %s ×%s' % (obj.doc_no, ct(StockDocument.DOC_TYPE_LABELS.get(obj.doc_type, '')),
                             obj.quantity)
    if type_key == 'file':
        return obj.name
    if type_key == 'attendance_record':
        return '%s %s' % (obj.user.display_name() if obj.user else '未知员工', obj.work_date)
    if type_key == 'leave_request':
        return '%s %s' % (obj.applicant.display_name() if obj.applicant else '未知员工',
                          ct(obj.leave_type))
    if type_key == 'chat_message':
        return '%s→%s：%s' % (obj.sender_id, obj.receiver_id, (obj.content or '')[:24])
    if type_key == 'help_faq':
        return obj.question
    if type_key == 'process':
        return '%s %s' % (obj.code, ct(obj.name))
    if type_key == 'product':
        return '%s %s%s' % (obj.code, obj.name, ('（%s）' % obj.spec) if obj.spec else '')
    if type_key in ('customer', 'supplier'):
        return '%s %s%s' % (obj.code, obj.name,
                            ('（%s）' % obj.contact) if obj.contact else '')
    return ct(getattr(obj, 'name', '')) or getattr(obj, 'code', '') or '#%s' % obj.id


# 键顺序即回收站下拉顺序
RECYCLE_REGISTRY = {
    'user': (User, '员工', 'hr', 'employee', ('username', 'employee_no')),
    'department': (Department, '部门', 'hr', 'department', ()),
    'role': (Role, '角色', 'rbac', 'role', ('code',)),
    'product': (Product, '产品档案', 'production', 'product', ('code', 'name')),
    'customer': (Customer, '客户档案', 'production', 'customer', ('code', 'name')),
    'supplier': (Supplier, '供应商档案', 'warehouse', 'supplier', ('code', 'name')),
    'process': (Process, '工序档案', 'production', 'process', ('code', 'name')),
    'process_route': (ProcessRoute, '工艺路线', 'production', 'process_route', ('code', 'name')),
    'defect_reason': (DefectReason, '不良原因', 'production', 'defect_reason', ('code', 'name')),
    'work_order': (WorkOrder, '生产工单', 'production', 'work_order', ('order_no',)),
    'work_order_step': (WorkOrderStep, '工单工序', 'production', 'work_order_step', ()),
    'material_category': (MaterialCategory, '物料分类', 'material', 'material_category', ()),
    'material': (Material, '物料', 'material', 'material', ('code',)),
    'unit': (Unit, '计量单位', 'material', 'unit', ('code', 'name')),
    'unit_conversion': (UnitConversion, '单位换算', 'material', 'unit_conversion', ()),
    'warehouse': (Warehouse, '仓库', 'warehouse', 'warehouse', ('name',)),
    'stock_document': (StockDocument, '出入库单', 'warehouse', 'stock_document', ('doc_no',)),
    'sales_order': (SalesOrder, '销售订单', 'sales', 'sales_order', ('order_no',)),
    'delivery_note': (DeliveryNote, '发货单', 'sales', 'delivery_note', ('delivery_no',)),
    'purchase_order': (PurchaseOrder, '采购订单', 'purchase', 'purchase_order', ('order_no',)),
    'purchase_receipt': (PurchaseReceipt, '收货单', 'purchase', 'purchase_receipt', ('receipt_no',)),
    'cost_record': (CostRecord, '成本记录', 'cost', 'cost_record', ()),
    'salary_profile': (SalaryProfile, '薪资档案', 'payroll', 'salary_profile', ('user_id',)),
    'salary_record': (SalaryRecord, '薪资单', 'payroll', 'salary_record', ()),
    'inspection_order': (InspectionOrder, '质检单', 'quality', 'inspection_order', ('inspection_no',)),
    'stocktaking': (Stocktaking, '盘点单', 'warehouse', 'stocktaking', ('taking_no',)),
    'stock_transfer': (StockTransfer, '调拨单', 'warehouse', 'stock_transfer', ('transfer_no',)),
    'file_category': (FileCategory, '文件分类', 'files', 'file_category', ()),
    'file': (FactoryFile, '文件', 'files', 'file', ()),
    'attendance_record': (AttendanceRecord, '打卡记录', 'attendance', 'attendance_record', ()),
    'leave_request': (LeaveRequest, '请假申请', 'attendance', 'leave_request', ()),
    'overtime_request': (OvertimeRequest, '加班申请', 'attendance', 'overtime_request', ()),
    'chat_message': (ChatMessage, '聊天消息', 'chat', 'chat_message', ()),
    'help_faq': (FaqItem, 'FAQ条目', 'help', 'help_faq', ('question',)),
    'translation_entry': (TranslationEntry, '字典词条', 'system', 'translation_entry', ('source',)),
    'shift': (Shift, '班次档案', 'system', 'shift', ('code', 'name')),
}


@bp.route('/attendance-config', methods=['GET', 'POST'])
@login_required
@permission_required('system.attendance.manage')
def attendance_config():
    """考勤班次设置：修改上下班时间与宽限分钟，考勤判定与 FAQ 立即同步。"""
    settings = attendance_config_service.current_settings()
    form = AttendanceConfigForm(data=settings)
    if form.validate_on_submit():
        try:
            attendance_config_service.save_settings(
                form.shift_start.data, form.shift_end.data,
                form.late_grace_min.data, form.early_grace_min.data)
        except ValueError as exc:
            form.shift_start.errors.append(str(exc))
        else:
            flash('考勤班次已保存，迟到早退判定与知识库说明已同步更新。', 'success')
            return redirect(url_for('system.attendance_config'))
    return render_template(
        'system/attendance_config.html', form=form,
        rule_preview=attendance_config_service.rule_sentence(),
        values=attendance_config_service.rule_values(),
    )


@bp.route('/shifts')
@login_required
@permission_required('system.attendance.manage')
def shift_list():
    """班次档案列表。"""
    shifts = shift_service.all_shifts()
    counts = {s.id: shift_service.employee_count(s.id) for s in shifts}
    return render_template('system/shift_list.html', shifts=shifts, counts=counts)


@bp.route('/shifts/new', methods=['GET', 'POST'])
@login_required
@permission_required('system.attendance.manage')
def shift_new():
    """新增班次。"""
    form = ShiftForm()
    if form.validate_on_submit():
        try:
            fields = shift_service.validate_shift(
                form.name.data, form.code.data, form.start_time.data, form.end_time.data,
                form.late_grace_min.data, form.early_grace_min.data,
                ShiftForm.parse_rest(form.rest_text.data), form.is_cross_day.data)
        except ValueError as exc:
            form.name.errors.append(str(exc))
        else:
            shift = Shift(**fields)
            db.session.add(shift)
            log_operation(module='system', action='create', target_type='shift',
                          summary='新增班次：%s（%s–%s）' % (fields['name'], fields['start_time'], fields['end_time']))
            db.session.commit()
            flash('班次已新增，员工档案可选择该班次。', 'success')
            return redirect(url_for('system.shift_list'))
    return render_template('system/shift_form.html', form=form, title='新增班次')


@bp.route('/shifts/<int:shift_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('system.attendance.manage')
def shift_edit(shift_id):
    """编辑班次。"""
    shift = db.session.get(Shift, shift_id)
    if shift is None:
        abort(404)
    form = ShiftForm(obj=shift)
    if request.method == 'GET':
        form.rest_text.data = ShiftForm.format_rest(shift.rest_list())
        form.is_cross_day.data = bool(shift.is_cross_day)
    if form.validate_on_submit():
        try:
            fields = shift_service.validate_shift(
                form.name.data, form.code.data, form.start_time.data, form.end_time.data,
                form.late_grace_min.data, form.early_grace_min.data,
                ShiftForm.parse_rest(form.rest_text.data), form.is_cross_day.data,
                exclude_id=shift.id)
        except ValueError as exc:
            form.name.errors.append(str(exc))
        else:
            for key, value in fields.items():
                setattr(shift, key, value)
            log_operation(module='system', action='update', target_type='shift',
                          target_id=shift.id,
                          summary='修改班次：%s（%s–%s）' % (fields['name'], fields['start_time'], fields['end_time']))
            db.session.commit()
            flash('班次已保存，相关员工打卡与排程按新时段生效。', 'success')
            return redirect(url_for('system.shift_list'))
    return render_template('system/shift_form.html', form=form, title='编辑班次', shift=shift)


@bp.route('/shifts/<int:shift_id>/delete', methods=['POST'])
@login_required
@permission_required('system.attendance.manage')
def shift_delete(shift_id):
    """软删除班次；被员工引用时拒绝。"""
    shift = db.session.get(Shift, shift_id)
    if shift is None:
        abort(404)
    count = shift_service.employee_count(shift.id)
    if count > 0:
        flash('该班次仍有 %d 名员工使用，请先到员工档案改派班次后再删除。' % count, 'warning')
        return redirect(url_for('system.shift_list'))
    shift.soft_delete()
    log_operation(module='system', action='delete', target_type='shift', target_id=shift.id,
                  summary='删除班次：%s' % shift.name)
    db.session.commit()
    flash('班次已删除，可在回收站恢复。', 'success')
    return redirect(url_for('system.shift_list'))


@bp.route('/logs')
@login_required
@permission_required('system.log.view')
def operation_logs():
    """操作日志：按模块/操作人/时间区间/动作筛选，倒序分页，只读。"""
    module = (request.args.get('module') or '').strip()
    action = (request.args.get('action') or '').strip()
    operator_id = request.args.get('operator_id', type=int)
    # 首次进入默认今天；用户显式清空（date_from=）则不过滤，可查看全部历史
    date_from = request.args.get('date_from')
    date_from = (date_from or '').strip() if date_from is not None else today().isoformat()
    date_to = request.args.get('date_to')
    date_to = (date_to or '').strip() if date_to is not None else today().isoformat()

    query = OperationLog.query
    if module:
        query = query.filter(OperationLog.module == module)
    if action:
        query = query.filter(OperationLog.action == action)
    if operator_id:
        query = query.filter(OperationLog.operator_id == operator_id)
    if date_from:
        query = query.filter(OperationLog.created_at >= date_from + ' 00:00:00')
    if date_to:
        query = query.filter(OperationLog.created_at <= date_to + ' 23:59:59')
    pagination = paginate_latest(query, OperationLog)

    modules = [row[0] for row in db.session.query(OperationLog.module)
               .distinct().all() if row[0]]
    modules.sort(key=lambda m: OperationLog.MODULE_LABELS.get(m, m))
    operators = User.query.filter(User.id.in_(
        db.session.query(OperationLog.operator_id).filter(OperationLog.operator_id.isnot(None))
    )).order_by(User.employee_no).all()

    return render_template(
        'system/operation_log.html',
        pagination=pagination,
        module=module, action=action, operator_id=operator_id,
        date_from=date_from, date_to=date_to,
        modules=modules, operators=operators,
        module_labels=OperationLog.MODULE_LABELS,
        action_labels=OperationLog.ACTION_LABELS,
    )


@bp.route('/recycle')
@login_required
@permission_required('system.recycle')
def recycle():
    """回收站：按类型列出is_deleted=True的记录（显式绕过全局软删过滤）。"""
    type_key = request.args.get('type', '')
    if type_key and type_key not in RECYCLE_REGISTRY:
        type_key = ''
    rows = []
    counts = {}
    for key, (model, label, _module, _target, _unique) in RECYCLE_REGISTRY.items():
        query = model.query.execution_options(include_deleted=True).filter_by(is_deleted=True)
        counts[key] = query.count()
        if type_key and key != type_key:
            continue
        for obj in query.order_by(model.id.desc()).limit(200).all():
            rows.append({
                'type': key, 'label': label, 'id': obj.id,
                'desc': _describe(obj, key),
            })
    rows.sort(key=lambda r: r['id'], reverse=True)
    pagination = paginate_items(rows)
    return render_template('system/recycle.html', pagination=pagination,
                           registry=RECYCLE_REGISTRY, counts=counts, type_key=type_key)


def _include_deleted_get(model, obj_id):
    """按主键取已删除记录（绕过全局过滤）。"""
    stmt = select(model).where(model.id == obj_id).execution_options(include_deleted=True)
    return db.session.execute(stmt).scalar_one_or_none()


def _restore_conflict(model, obj, unique_fields) -> str:
    """恢复前校验唯一性；已删除记录不占用唯一键，只与未删除记录冲突。"""
    include_deleted = model in (WorkOrder, StockDocument)
    for field in unique_fields:
        value = getattr(obj, field, None)
        if not value:
            continue
        query = model.query
        if include_deleted:
            query = query.execution_options(include_deleted=True)
        exists = query.filter(getattr(model, field) == value).first()
        if exists is not None and exists.id != obj.id:
            return '%s=%s 已被其他记录占用' % (field, value)
    if model is AttendanceRecord:
        other = (AttendanceRecord.query
                 .filter_by(user_id=obj.user_id, work_date=obj.work_date).first())
        if other is not None and other.id != obj.id:
            return '该员工当天已有未删除的打卡记录'
    return ''


@bp.route('/recycle/<type_key>/<int:obj_id>/restore', methods=['POST'])
@login_required
@permission_required('system.recycle')
def recycle_restore(type_key, obj_id):
    """从回收站恢复记录；恢复单据时重新入账库存。"""
    cfg = RECYCLE_REGISTRY.get(type_key)
    if cfg is None:
        abort(404)
    model, label, module, target_type, unique_fields = cfg
    obj = _include_deleted_get(model, obj_id)
    if obj is None:
        abort(404)
    if not obj.is_deleted:
        flash('该记录未处于删除状态', 'warning')
        return redirect(url_for('system.recycle', type=type_key))

    conflict = _restore_conflict(model, obj, unique_fields)
    if conflict:
        flash('无法恢复：%s' % conflict, 'danger')
        return redirect(url_for('system.recycle', type=type_key))

    if model is StockDocument:
        if db.session.get(Warehouse, obj.warehouse_id) is None or \
                db.session.get(Material, obj.material_id) is None:
            flash('仓库或物料已被删除/停用，无法恢复该单据', 'danger')
            return redirect(url_for('system.recycle', type=type_key))
        try:
            restore_stock_document(obj, current_user.id)
        except InsufficientStockError as exc:
            db.session.rollback()
            flash('库存不足（当前余量 %d），无法恢复该出库单' % exc.available, 'danger')
            return redirect(url_for('system.recycle', type=type_key))

    if model in (Stocktaking, StockTransfer) and obj.status == 'confirmed':
        # 已确认的盘点/调拨单：删除时已冲销，恢复时重新入账（同事务）
        from app.services.stockops_service import restore_taking, restore_transfer
        try:
            if model is Stocktaking:
                for item in obj.items:
                    if db.session.get(Material, item.material_id) is None:
                        raise ValueError('盘点物料已被删除/停用，无法恢复该盘点单')
                restore_taking(obj, current_user.id)
            else:
                if (db.session.get(Warehouse, obj.from_wh_id) is None or
                        db.session.get(Warehouse, obj.to_wh_id) is None or
                        db.session.get(Material, obj.material_id) is None):
                    raise ValueError('仓库或物料已被删除/停用，无法恢复该调拨单')
                restore_transfer(obj, current_user.id)
        except InsufficientStockError as exc:
            db.session.rollback()
            flash('库存不足（当前余量 %d），无法恢复该单据' % exc.available, 'danger')
            return redirect(url_for('system.recycle', type=type_key))
        except Exception as exc:
            db.session.rollback()
            flash('恢复失败：%s' % exc, 'danger')
            return redirect(url_for('system.recycle', type=type_key))

    if model is DeliveryNote and obj.status == 'draft' and any(i.stock_doc_id for i in obj.items):
        # 已确认发货单：恢复时重新出库（内部同事务提交），失败则中止
        from app.services.sales_service import restore_delivery
        from app.services.inventory_service import InsufficientStockError as StockErr
        try:
            restore_delivery(obj, current_user.id)
        except StockErr as exc:
            db.session.rollback()
            flash('库存不足（当前余量 %d），无法恢复该发货单' % exc.available, 'danger')
            return redirect(url_for('system.recycle', type=type_key))
    if model is PurchaseReceipt and obj.status == 'draft' and any(i.stock_doc_id for i in obj.items):
        from app.services.purchase_service import restore_receipt
        try:
            restore_receipt(obj, current_user.id)
        except Exception as exc:
            db.session.rollback()
            flash('恢复收货单失败：%s' % exc, 'danger')
            return redirect(url_for('system.recycle', type=type_key))

    desc = _describe(obj, type_key)
    restore_record(obj, module=module, target_type=target_type,
                   summary='从回收站恢复%s：%s' % (label, desc))
    if model is TranslationEntry:
        from app.services.i18n_service import invalidate_cache
        invalidate_cache()
    if model is ProcessRoute:
        # 明细随路线一起软删，恢复时同步恢复（明细编辑本身是物理替换）
        for item in (ProcessRouteItem.query
                     .execution_options(include_deleted=True)
                     .filter_by(route_id=obj.id).all()):
            item.is_deleted = False
    elif model is Product:
        # BOM 明细随产品一起软删，恢复时同步恢复
        for item in (BomItem.query
                     .execution_options(include_deleted=True)
                     .filter_by(product_id=obj.id).all()):
            item.is_deleted = False
    if model in (ProcessRoute, Product):
        db.session.commit()
    flash('%s「%s」已恢复' % (label, desc), 'success')
    return redirect(url_for('system.recycle', type=type_key))


def _purge_recycle_obj(model, obj, type_key, label, module, target_type):
    """彻底删除守卫 + 执行，返回 (ok, message, flash_category)；单条与批量共用。"""
    if not obj.is_deleted:
        return False, '只能彻底删除回收站中已删除的记录', 'warning'
    if model is User and obj.id == current_user.id:
        return False, '不能彻底删除当前登录账号', 'danger'

    # 活引用一律拒绝（含出入库单据等无 is_deleted 的审计/业务表）
    if model is User:
        extra_ignore = USER_PURGE_TABLES
    elif model is ProcessRoute:
        extra_ignore = ('process_route_items',)
    elif model is Product:
        extra_ignore = ('bom_items',)
    else:
        extra_ignore = ()
    refs = find_references(obj, extra_ignore=extra_ignore)
    if refs:
        return False, '无法彻底删除：%s「%s」仍被 %s 引用，请先处理关联数据' % (
            label, _describe(obj, type_key), format_references(refs)), 'danger'

    desc = _describe(obj, type_key)
    purge_record(obj, module=module, target_type=target_type,
                 summary='管理员从回收站彻底删除%s：%s（不可恢复）' % (label, desc))
    return True, '%s「%s」已彻底删除，无法恢复' % (label, desc), 'warning'


@register_bulk_delete('recycle', permission='system.recycle', label='彻底删除')
def _purge_recycle_record(obj_ref):
    """回收站彻底删除统一 handler：批量勾选值为复合字符串 "type_key:obj_id"。"""
    parts = str(obj_ref).split(':', 1)
    if len(parts) != 2:
        return False, '非法记录编号：%s' % obj_ref
    type_key, raw_id = parts
    try:
        obj_id = int(raw_id)
    except (TypeError, ValueError):
        return False, '非法记录编号：%s' % obj_ref
    cfg = RECYCLE_REGISTRY.get(type_key)
    if cfg is None:
        return False, '未知记录类型：%s' % type_key
    model, label, module, target_type, _unique = cfg
    obj = _include_deleted_get(model, obj_id)
    if obj is None:
        return False, '记录不存在：%s' % obj_ref
    ok, message, _category = _purge_recycle_obj(model, obj, type_key, label, module, target_type)
    return ok, message


@bp.route('/recycle/<type_key>/<int:obj_id>/purge', methods=['POST'])
@login_required
@permission_required('system.recycle')
def recycle_purge(type_key, obj_id):
    """回收站彻底删除（物理删除，不可恢复）：管理员专用，写 purge 操作日志。

    仅允许删除已软删的记录；仍被未删除业务数据引用时拒绝（附属关联/可空外键
    由 purge_record 统一清理或置空），防止误删引发外键断链。
    """
    cfg = RECYCLE_REGISTRY.get(type_key)
    if cfg is None:
        abort(404)
    model, label, module, target_type, _unique = cfg
    obj = _include_deleted_get(model, obj_id)
    if obj is None:
        abort(404)
    ok, message, category = _purge_recycle_obj(model, obj, type_key, label, module, target_type)
    flash(message, category)
    return redirect(url_for('system.recycle', type=type_key))


@bp.route('/bulk-delete', methods=['POST'])
@login_required
def bulk_delete():
    """批量删除统一入口：逐条执行已注册 handler，部分成功并汇总失败原因。"""
    target_type = request.form.get('target_type', '')
    ids = request.form.getlist('ids')
    back = request.form.get('return_to', '')
    # 开放重定向防护：只接受本站绝对路径
    if not back.startswith('/') or back.startswith('//') or back.startswith('/\\'):
        back = url_for('main.index')

    if not ids:
        flash('请先选择要删除的记录', 'warning')
        return redirect(back)

    result = run_bulk_delete(target_type, ids)
    if result is None:
        abort(400)
    flash('批量删除完成：成功 %d 条，失败 %d 条' % (result.succeeded, result.failed),
          'success' if result.failed == 0 else 'warning')
    for ok, message in result.messages:
        if not ok:
            flash(message, 'danger')
    return redirect(back)


@bp.route('/archive')
@login_required
@permission_required('system.archive.manage')
def archive_index():
    """数据归档后台：查看终态数据、可归档量与已归档记录。"""
    from app.services import archive_service
    key = request.args.get('key', 'work_order')
    if key not in archive_service.ARCHIVE_RULES:
        key = 'work_order'
    days = request.args.get('days', type=int) or archive_service.default_days()
    rows = archive_service.overview(days)
    archived = (archive_service.archived_query(key)
                .order_by(archive_service.ARCHIVE_RULES[key]['model'].archived_at.desc())
                .limit(200).all())

    def label_of(record):
        for attribute in ('order_no', 'inspection_no', 'name', 'period', 'work_date'):
            if hasattr(record, attribute):
                return getattr(record, attribute)
        return '#%s' % record.id

    archived_view = [{'id': item.id, 'label': label_of(item),
                      'archived_at': item.archived_at} for item in archived]
    return render_template('system/archive.html', rows=rows, key=key,
                           keys=archive_service.ARCHIVE_RULES, days=days,
                           archived=archived_view)


@bp.route('/archive/apply', methods=['POST'])
@login_required
@permission_required('system.archive.manage')
def archive_apply():
    """归档符合条件的终态记录。"""
    from app.services import archive_service
    key = request.form.get('key', '')
    days = request.form.get('days', type=int) or archive_service.default_days()
    ids = request.form.getlist('ids')
    try:
        count = archive_service.apply_archive(key, ids, days, current_user.id)
    except (KeyError, ValueError) as exc:
        flash(t('归档操作失败：') + str(exc), 'danger')
    else:
        flash(t('已归档 %s 条记录，默认查询不再显示；可在本页恢复。') % count, 'success')
    return redirect(url_for('system.archive_index', key=key, days=days))


@bp.route('/archive/restore', methods=['POST'])
@login_required
@permission_required('system.archive.manage')
def archive_restore():
    """恢复单条归档记录。"""
    from app.services import archive_service
    key = request.form.get('key', '')
    record_id = request.form.get('record_id', type=int)
    days = request.form.get('days', type=int) or archive_service.default_days()
    try:
        restored = archive_service.restore(key, record_id, current_user.id)
    except (KeyError, ValueError, TypeError) as exc:
        flash(t('恢复失败：') + str(exc), 'danger')
    else:
        flash(t('已恢复该记录') if restored else t('未找到该归档记录'),
              'success' if restored else 'warning')
    return redirect(url_for('system.archive_index', key=key, days=days))


@bp.route('/archive/restore-batch', methods=['POST'])
@login_required
@permission_required('system.archive.manage')
def archive_restore_batch():
    """批量恢复选中的归档记录；逐条判定失败项并汇总提示。"""
    from app.services import archive_service
    key = request.form.get('key', '')
    days = request.form.get('days', type=int) or archive_service.default_days()
    ids = request.form.getlist('ids')
    try:
        restored, failed = archive_service.restore_many(key, ids, current_user.id)
    except (KeyError, ValueError, TypeError) as exc:
        flash(t('批量恢复失败：') + str(exc), 'danger')
    else:
        if restored:
            message = t('已批量恢复 %d 条归档记录') % restored
            if failed:
                message += t('，%d 条未恢复（编号无效或已不在归档区）') % failed
            flash(message, 'warning' if failed else 'success')
        else:
            flash(t('未找到可恢复的归档记录'), 'warning')
    return redirect(url_for('system.archive_index', key=key, days=days))


@bp.route('/health')
@login_required
@permission_required('system.log.view')
def health():
    """运行状态：并发闸门、限流计数与授权状态，供管理员现场排障。"""
    from flask import jsonify
    from app.utils.overload import guard
    from app.services import license_service
    payload = guard.metrics()
    payload['license'] = {
        'enforced': bool(current_app.config.get('LICENSE_ENFORCE', False)),
        'read_only': license_service.current_status()['read_only'],
    }
    return jsonify(payload)
