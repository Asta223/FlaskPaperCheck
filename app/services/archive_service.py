# -*- coding: utf-8 -*-
"""按状态归档：终态业务数据移出默认查询，可在归档后台恢复。

口径：
- 只有「终态 + 超过保留天数」的记录才会被归档，进行中单据不会被归档；
- 归档不是删除：记录仍在库中，报表/导出可按需包含，业务页面默认不查；
- 全局 ORM 过滤在 app/models/mixins.py，任何查询默认排除 archived_at 非空行。
"""
from datetime import date, timedelta

from flask import current_app

from app import db
from app.models.attendance import AttendanceRecord
from app.models.leave import LeaveRequest
from app.models.overtime import OvertimeRequest
from app.models.payroll import SalaryRecord
from app.models.production import WorkOrder
from app.models.purchase import PurchaseOrder
from app.models.quality import InspectionOrder
from app.models.sales import SalesOrder
from app.utils.i18n_context import t
from app.utils.time_utils import now

ARCHIVE_RULES = {
    'work_order': {'label': '生产工单', 'model': WorkOrder,
                   'status_field': 'status', 'statuses': ('completed', 'accepted'),
                   'date_field': 'created_at'},
    'sales_order': {'label': '销售订单', 'model': SalesOrder,
                    'status_field': 'status', 'statuses': ('shipped', 'cancelled'),
                    'date_field': 'created_at'},
    'purchase_order': {'label': '采购订单', 'model': PurchaseOrder,
                       'status_field': 'status', 'statuses': ('received', 'cancelled'),
                       'date_field': 'created_at'},
    'inspection': {'label': '质检单', 'model': InspectionOrder,
                   'status_field': 'result', 'statuses': ('pass', 'fail'),
                   'date_field': 'inspection_date'},
    'leave': {'label': '请假单', 'model': LeaveRequest,
              'status_field': 'status', 'statuses': ('approved', 'rejected'),
              'date_field': 'created_at'},
    'overtime': {'label': '加班申请单', 'model': OvertimeRequest,
                 'status_field': 'status', 'statuses': ('approved', 'rejected'),
                 'date_field': 'created_at'},
    'salary': {'label': '薪资单', 'model': SalaryRecord,
               'status_field': None, 'statuses': (), 'date_field': 'period'},
    'attendance': {'label': '打卡记录', 'model': AttendanceRecord,
                   'status_field': None, 'statuses': (), 'date_field': 'work_date'},
}


def default_days() -> int:
    return int(current_app.config.get('ARCHIVE_AFTER_DAYS', 180))


def cutoff_for(days: int = None):
    """返回保留期截止点；字符串月份字段单独转换。"""
    days = default_days() if days is None else int(days)
    if days < 0:
        raise ValueError(t('保留天数不能为负数'))
    return date.today() - timedelta(days=days)


def candidate_query(key: str, days: int = None):
    """符合归档条件的记录查询（终态 + 超期 + 未归档）。"""
    rule = ARCHIVE_RULES.get(key)
    if rule is None:
        raise KeyError(t('未知的归档类型：%s') % key)
    model = rule['model']
    query = model.query
    if rule['status_field'] and rule['statuses']:
        query = query.filter(getattr(model, rule['status_field']).in_(rule['statuses']))
    field = getattr(model, rule['date_field'])
    cutoff = cutoff_for(days)
    if rule['date_field'] == 'period':
        cutoff = cutoff.strftime('%Y-%m')
    return query.filter(field < cutoff)


def archived_query(key: str):
    """已归档记录查询（绕过归档过滤，仍遵守软删除过滤）。"""
    rule = ARCHIVE_RULES.get(key)
    if rule is None:
        raise KeyError(t('未知的归档类型：%s') % key)
    model = rule['model']
    return (model.query.execution_options(include_archived=True)
            .filter(model.archived_at.isnot(None)))


def overview(days: int = None) -> list:
    """归档后台总览：每类总量、可归档量与已归档量。"""
    rows = []
    for key, rule in ARCHIVE_RULES.items():
        model = rule['model']
        rows.append({
            'key': key, 'label': rule['label'],
            'total': model.query.count(),
            'candidates': candidate_query(key, days).count(),
            'archived': archived_query(key).count(),
        })
    return rows


def apply_archive(key: str, ids=None, days: int = None, operator_id=None) -> int:
    """归档符合条件的记录；传 ids 时只归档其中的可归档项，返回实际条数。"""
    query = candidate_query(key, days)
    if ids:
        try:
            values = [int(value) for value in ids]
        except (TypeError, ValueError):
            raise ValueError(t('记录编号不合法'))
        query = query.filter(ARCHIVE_RULES[key]['model'].id.in_(values))
    records = query.all()
    stamp = now()
    for record in records:
        record.archived_at = stamp
    if records:
        from app.services.log_service import log_operation
        log_operation(module='archive', action='archive', target_type=key,
                      target_id=None,
                      summary='归档 %s %d 条' % (ARCHIVE_RULES[key]['label'], len(records)),
                      operator_id=operator_id)
        db.session.commit()
    return len(records)


def restore(key: str, record_id: int, operator_id=None) -> bool:
    """把单条归档记录恢复到默认查询。"""
    rule = ARCHIVE_RULES.get(key)
    if rule is None:
        raise KeyError(t('未知的归档类型：%s') % key)
    model = rule['model']
    record = (model.query.execution_options(include_archived=True)
              .filter(model.id == int(record_id), model.archived_at.isnot(None)).first())
    if record is None:
        return False
    record.archived_at = None
    from app.services.log_service import log_operation
    log_operation(module='archive', action='restore', target_type=key,
                  target_id=record.id,
                  summary='恢复归档的%s #%s' % (rule['label'], record.id),
                  operator_id=operator_id)
    db.session.commit()
    return True


def restore_many(key: str, ids, operator_id=None):
    """批量恢复归档记录，返回（成功条数，失败条数）。

    失败条数包含编号非法、编号不存在或已不在归档区的记录，重复编号仅按一条计；
    全部成功项在同一事务内恢复并只写一条汇总日志，避免逐条提交。
    """
    rule = ARCHIVE_RULES.get(key)
    if rule is None:
        raise KeyError(t('未知的归档类型：%s') % key)
    raw_ids = list(ids or [])
    seen = set()
    values = []
    for value in raw_ids:
        try:
            number = int(value)
        except (TypeError, ValueError):
            mark = ('raw', repr(value))
            if mark not in seen:
                seen.add(mark)
            continue
        mark = ('id', number)
        if mark in seen:
            continue
        seen.add(mark)
        values.append(number)
    if not values:
        return 0, len(seen)
    model = rule['model']
    records = (model.query.execution_options(include_archived=True)
               .filter(model.id.in_(values), model.archived_at.isnot(None)).all())
    if not records:
        return 0, len(seen)
    for record in records:
        record.archived_at = None
    failed = len(seen) - len(records)
    from app.services.log_service import log_operation
    log_operation(module='archive', action='restore', target_type=key,
                  target_id=None,
                  summary='批量恢复归档的%s %d条，失败%d条'
                          % (rule['label'], len(records), failed),
                  operator_id=operator_id)
    db.session.commit()
    return len(records), failed
