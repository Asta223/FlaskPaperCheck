"""按时段排程：把工序工时填入班次的实际工作时段，跳过休息与周末。

与 scheduling_service.build_suggestion（按天粗排）并列，本模块提供更精细的
"日期×时段"排程。纯函数、duck typing、不 import models、不 commit。

工作时段用轻量结构：[(start_datetime, end_datetime)]，由调用方按班次生成，
本模块只负责把工时按顺序填入这些时段并计算超载。
"""
from datetime import datetime, timedelta

from app.services import scheduling_service as sched
from app.utils import time_utils

TOLERANCE = 1e-6


def build_time_slots(start_date, days, windows_provider):
    """生成有序工作时间槽 [(day_start_dt, day_end_dt, hours)]。

    Args:
        start_date: 起始工作日。
        days: 生成多少个工作日（含周末跳过由 windows_provider 决定）。
        windows_provider: callable(day) -> [(datetime, datetime)] 当天工作时段（已扣休息）。
    """
    slots = []
    cursor = start_date
    produced = 0
    guard = 0
    while produced < days and guard < days * 3 + 60:
        guard += 1
        # 周末不排产（与按天粗排口径一致：周一~周五，无节假日）
        if not time_utils.is_workday(cursor):
            cursor += timedelta(days=1)
            continue
        windows = windows_provider(cursor) or []
        if windows:
            produced += 1
            for w_start, w_end in windows:
                hours = (w_end - w_start).total_seconds() / 3600
                if hours > TOLERANCE:
                    slots.append([w_start, w_end, hours])
        cursor += timedelta(days=1)
    return slots


def _allocate(slots, slot_load, earliest_dt, hours, pinned_target=None):
    """从 earliest_dt 起把 hours 填入时间槽，返回 (开始dt, 结束dt)。

    返回具体时段边界；pinned_target（date）时强制首个落点在该日第一个工作时段。
    """
    remaining = hours
    first_start = None
    last_end = None
    target_slots = []
    for idx, (s_start, s_end, cap) in enumerate(slots):
        if pinned_target is not None:
            if s_start.date() == pinned_target:
                target_slots.append(idx)
            continue
        if s_end <= earliest_dt:
            continue
        used = slot_load[idx]
        free = cap - used
        if free <= TOLERANCE:
            continue
        take = min(free, remaining)
        seg_start = max(s_start, earliest_dt)
        seg_end = seg_start + timedelta(hours=take)
        if seg_end > s_end:
            seg_end = s_end
            take = (seg_end - seg_start).total_seconds() / 3600
        slot_load[idx] = used + take
        if first_start is None:
            first_start = seg_start
        last_end = seg_end
        remaining -= take
        if remaining <= TOLERANCE:
            return first_start, last_end
        earliest_dt = s_end  # 跨时段继续
    if pinned_target is not None and target_slots:
        # 钉住工序：整道压入目标日最后一个时段，无视容量上限（制造超载日，仍生效）
        idx = target_slots[-1]
        s_start, s_end, cap = slots[idx]
        used = slot_load[idx]
        slot_load[idx] = used + remaining
        seg_start = max(s_start, earliest_dt) if first_start is None else last_end
        seg_end = seg_start + timedelta(hours=remaining)
        if first_start is None:
            first_start = seg_start
        last_end = seg_end
        return first_start, last_end
    return first_start, last_end


def build_suggestion_by_windows(orders, start_date, windows_provider, days=90,
                                adjustments=None):
    """按时段正排，产出与 build_suggestion 同构的 SuggestionResult（不写库）。

    额外字段：每个工序的 suggest_start_at / suggest_end_at（datetime），
    工单 suggest_start/end 仍为 date（取首末工序日期），保持回写契约不变。
    """
    adjustments = adjustments or {}
    slots = build_time_slots(start_date, days, windows_provider)
    if not slots:
        slots = build_time_slots(start_date, days, lambda d: [])
    slot_load = [0.0] * len(slots)
    slot_capacity = [cap for _, _, cap in slots]
    rows = []

    for order in sorted(orders, key=sched.order_sort_key):
        quantity = getattr(order, 'quantity', 1) or 1
        valid_steps = []
        for step in (getattr(order, 'steps', None) or []):
            hours = sched.step_hours(step, quantity)
            if hours > 0:
                valid_steps.append((step, hours))
        if not valid_steps:
            rows.append(sched._no_plan_row(order, quantity))
            continue

        manual = bool(getattr(order, 'plan_manual', False))
        writable = getattr(order, 'status', None) in sched.SCHEDULABLE_STATUSES and not manual
        prev_end_dt = None
        step_rows = []
        for step, hours in sorted(valid_steps, key=lambda i: getattr(i[0], 'seq', 0) or 0):
            step_key = str(getattr(step, 'id', ''))
            pinned = step_key in adjustments
            if pinned:
                from datetime import date
                target = adjustments[step_key]
                target_date = (date.fromisoformat(target) if isinstance(target, str)
                               else getattr(target, 'date', lambda: target)())
                earliest = slots[0][0] if slots else datetime.combine(start_date, datetime.min.time())
                s_start, s_end = _allocate(slots, slot_load, earliest, hours, pinned_target=target_date)
            else:
                earliest = prev_end_dt or (slots[0][0] if slots else None)
                if earliest is None:
                    s_start = s_end = None
                else:
                    s_start, s_end = _allocate(slots, slot_load, earliest, hours)
            if s_start is not None:
                prev_end_dt = s_end
            step_rows.append({
                'step_id': getattr(step, 'id', 0),
                'seq': getattr(step, 'seq', 0) or 0,
                'name': getattr(step, 'name', ''),
                'hours': hours,
                'suggest_start': s_start.date() if s_start else None,
                'suggest_end': s_end.date() if s_end else None,
                'suggest_start_at': s_start,
                'suggest_end_at': s_end,
                'adjusted': pinned,
                'overloaded': False,
            })

        valid_dates = [r['suggest_start'] for r in step_rows if r['suggest_start']]
        valid_ends = [r['suggest_end'] for r in step_rows if r['suggest_end']]
        o_start = min(valid_dates) if valid_dates else None
        o_end = max(valid_ends) if valid_ends else None
        due = getattr(order, 'due_date', None)
        rows.append({
            'order_id': getattr(order, 'id', 0) or 0,
            'order_no': getattr(order, 'order_no', ''),
            'product_name': getattr(order, 'product_name', ''),
            'quantity': quantity,
            'priority': getattr(order, 'priority', None) or 'normal',
            'due_date': due,
            'suggest_start': o_start,
            'suggest_end': o_end,
            'planned_hours': round(sum(r['hours'] for r in step_rows), 2),
            'is_expected_late': bool(due is not None and o_end is not None and o_end > due),
            'plan_manual': manual,
            'writable': writable,
            'steps': step_rows,
            'no_plan': False,
        })

    # 超载日：某日所有时段累计 > 该日时段容量之和
    day_load = {}
    day_cap = {}
    for idx, (s_start, _, cap) in enumerate(slots):
        d = s_start.date()
        day_load[d] = day_load.get(d, 0.0) + slot_load[idx]
        day_cap[d] = day_cap.get(d, 0.0) + cap
    overload_days = sorted(d for d, load in day_load.items()
                           if load > day_cap.get(d, 0) + TOLERANCE)
    overload_set = set(overload_days)
    for row in rows:
        for step_row in row['steps']:
            step_row['overloaded'] = step_row['suggest_start'] in overload_set

    return {
        'batch_id': '',
        'start_date': start_date,
        'capacity': None,
        'generated_at': '',
        'order_rows': rows,
        'overload_days': overload_days,
        'expected_late_orders': [r['order_id'] for r in rows if r['is_expected_late']],
        'stale': False,
        'by_windows': True,
        'time_slots': [(s, e) for s, e, _ in slots],
    }
