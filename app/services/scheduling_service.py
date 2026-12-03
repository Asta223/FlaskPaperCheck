"""排产服务：L1 倒排计算与 L2 有限产能正排（同一文件、互不改写语义）。

设计约束：
- 全部为模块级函数，显式传参、today/capacity 可注入；
- 不 import 任何 app.models，通过 duck typing 读取 order/step 属性，
  保证零 app context 亦可单测；
- 写库入口不 commit（由调用方统一提交事务）：L1 用 apply_plan（倒排），
  L2 用 apply_schedule_plan（正排建议回写），两者不可混用。
"""
import hashlib
import json
import math
from datetime import date

from flask import current_app

from app.utils import time_utils

# 终态：不参与自动重算与标红，保留计划日期快照供追溯
TERMINAL_STATUSES = ('completed', 'accepted')

# L2 口径：优先级排序、可排程状态与浮点容差
PRIORITY_RANK = {'high': 0, 'normal': 1, 'low': 2}
SCHEDULABLE_STATUSES = ('pending', 'in_progress')
CAPACITY_TOLERANCE = 1e-6


def sum_standard_hours(order) -> float:
    """汇总工单参考工时总量（小时）：Σ 未删除工序行的 standard_hours × 工单数量。

    Process.standard_hours 为"单件单工序"参考工时，
    总量必须与产量成正比；WorkOrderStep.labor_hours 是完工实耗，不作计划输入。

    采用 duck typing：order.steps / step.process / order.quantity 均通过 getattr
    读取；孤立工序行（process 为空/已软删）或工时为空按 0 计。
    """
    total = 0.0
    for step in (getattr(order, 'steps', None) or []):
        if getattr(step, 'is_deleted', False):
            continue
        process = getattr(step, 'process', None)
        if process is None or getattr(process, 'is_deleted', False):
            continue
        hours = getattr(process, 'standard_hours', 0) or 0
        try:
            total += float(hours)
        except (TypeError, ValueError):
            continue
    quantity = getattr(order, 'quantity', 1) or 1
    return round(total * quantity, 2)


def calculate_plan(due_date, hours_total, capacity=None):
    """按交期与总工时倒排，返回 (计划开工日, 计划完工日)。

    Args:
        due_date: 交期；为空直接返回 (None, None)。
        hours_total: 总参考工时（小时）；<=0 返回 (None, None)，不伪造 1 天。
        capacity: 日产能（小时/工作日）；省略时读 current_app.config。

    Returns:
        tuple: (plan_start_date, plan_end_date)；plan_end_date 保留交期原值
        （含落在周末的情况），plan_start_date 必为工作日。

    Raises:
        ValueError: capacity <= 0 时抛出，不静默吞掉配置错误。
    """
    if due_date is None or hours_total is None or hours_total <= 0:
        return (None, None)
    if capacity is None:
        capacity = current_app.config['DAILY_CAPACITY_HOURS']
    if capacity <= 0:
        raise ValueError('DAILY_CAPACITY_HOURS 必须大于 0')

    days = max(1, int(math.ceil(hours_total / capacity)))
    cursor = time_utils.prev_workday_incl(due_date)  # 第 1 个工作日（含交期当天）
    for _ in range(days - 1):
        cursor = time_utils.prev_workday(cursor)
    return (cursor, due_date)


def apply_plan(order, manual_start=None, manual_end=None) -> str:
    """唯一写库入口：按自动/人工模式写入计划字段（不 commit）。

    人工/自动判定：两个日期任一非空即视为人工覆盖。
    路由层负责"人工必须两个都填"的校验与本函数之前的 flash 中止。

    Returns:
        str: 'manual'（人工写入）/'auto'（自动倒排成功）/'unavailable'（无交期或无工时）。
    """
    if manual_start is not None or manual_end is not None:
        order.plan_start_date = manual_start
        order.plan_end_date = manual_end
        order.plan_manual = True
        return 'manual'

    start, end = calculate_plan(getattr(order, 'due_date', None), sum_standard_hours(order))
    if start is None or end is None:
        order.plan_start_date = None
        order.plan_end_date = None
        order.plan_manual = False
        return 'unavailable'

    order.plan_start_date = start
    order.plan_end_date = end
    order.plan_manual = False
    return 'auto'


def is_overdue(order, today=None) -> bool:
    """未完工且交期已过（due_date < today）→ 已超期。"""
    if getattr(order, 'status', None) in TERMINAL_STATUSES:
        return False
    current = today or time_utils.today()
    due = getattr(order, 'due_date', None)
    if due is None:
        return False
    return due < current


def is_start_warning(order, today=None) -> bool:
    """未完工且最晚开工日已到/已过、交期未过（start <= today <= due）→ 开工预警。"""
    if getattr(order, 'status', None) in TERMINAL_STATUSES:
        return False
    current = today or time_utils.today()
    start = getattr(order, 'plan_start_date', None)
    due = getattr(order, 'due_date', None)
    if start is None or due is None:
        return False
    return start <= current <= due


def days_remaining(order, today=None):
    """倒排剩余工作日：>0 还剩 N 个工作日，=0 今天最晚开工，<0 已过 N 个工作日。

    today 可注入；无计划开工日返回 None（禁止 None 参与日期比较）。
    """
    start = getattr(order, 'plan_start_date', None)
    if start is None:
        return None
    current = today or time_utils.today()
    return time_utils.workday_diff(current, start)


def plan_status(order, today=None) -> dict:
    """聚合展示状态，供模板一次取值（避免在模板内调用 Python 函数）。

    Returns:
        dict: {overdue, warning, label, days, manual, priority}。
        已超期优先于开工预警；终态 overdue/warning 均为 False 且 label 为空。
    """
    current = today or time_utils.today()
    terminal = getattr(order, 'status', None) in TERMINAL_STATUSES
    overdue = False if terminal else is_overdue(order, current)
    warning = False if terminal else is_start_warning(order, current)
    if overdue:
        label = '已超期'
    elif warning:
        label = '开工预警'
    else:
        label = ''
    return {
        'overdue': overdue,
        'warning': warning,
        'label': label,
        'days': days_remaining(order, current),
        'manual': bool(getattr(order, 'plan_manual', False)),
        'priority': getattr(order, 'priority', None) or 'normal',
    }


# ===========================================================================
# L2 有限产能正排：纯函数、不 import models、不 commit。
# 与 L1 七函数并列；推荐结果只在请求内传递（SuggestionResult 为普通 dict）。
# ===========================================================================

def order_sort_key(order) -> tuple:
    """正排顺序：priority(high>normal>low) → due_date(空置后) → id 升序。

    交期空值用 (1, date.max) 占位，保证 tuple 可比较且全序（幂等前提）。
    """
    prio = PRIORITY_RANK.get(getattr(order, 'priority', None), 1)
    due = getattr(order, 'due_date', None)
    due_key = (1, date.max) if due is None else (0, due)
    return (prio, due_key, getattr(order, 'id', 0) or 0)


def step_hours(step, quantity) -> float:
    """单工序参考工时 = Process.standard_hours × 工单数量（保留 2 位）。

    孤立工序、软删工序/行、工时为空或 <=0 一律按 0；不用完工实耗 labor_hours。
    """
    if getattr(step, 'is_deleted', False):
        return 0.0
    process = getattr(step, 'process', None)
    if process is None or getattr(process, 'is_deleted', False):
        return 0.0
    hours = getattr(process, 'standard_hours', 0) or 0
    try:
        value = float(hours)
    except (TypeError, ValueError):
        return 0.0
    if value <= 0:
        return 0.0
    return round(value * (quantity or 1), 2)


def _no_plan_row(order, quantity) -> dict:
    """无有效工序工时的工单行：明确标注，不伪造 1 天工期。"""
    manual = bool(getattr(order, 'plan_manual', False))
    return {
        'order_id': getattr(order, 'id', 0) or 0,
        'order_no': getattr(order, 'order_no', ''),
        'product_name': getattr(order, 'product_name', ''),
        'quantity': quantity,
        'priority': getattr(order, 'priority', None) or 'normal',
        'due_date': getattr(order, 'due_date', None),
        'suggest_start': None,
        'suggest_end': None,
        'planned_hours': 0.0,
        'is_expected_late': False,
        'plan_manual': manual,
        'writable': (getattr(order, 'status', None) in SCHEDULABLE_STATUSES and not manual),
        'steps': [],
        'no_plan': True,
        'message': '无有效工序工时，未排程',
    }


def build_suggestion(orders, start_date, capacity=None, adjustments=None) -> dict:
    """有限日产能正排，产出 SuggestionResult（dict，不写库、不改入参）。

    Args:
        orders: 工单序列，duck typing 读 steps/quantity/due_date 等字段。
        start_date: 排程起点日；非工作日锚定到下一工作日。
        capacity: 日产能；None 时读 current_app.config，<=0 抛 ValueError。
        adjustments: {str(step_id): date} 手工调整；被钉住工序整道压入目标日，
            首日无视产能上限（可能产生超载日，仍生效），后续工序按序续排。

    Returns:
        dict: SuggestionResult 契约。batch_id/generated_at 默认留空，由路由
        从 session 批次覆盖，保证同一输入逐字段幂等。
    """
    if capacity is None:
        capacity = current_app.config['DAILY_CAPACITY_HOURS']
    capacity = float(capacity)
    if capacity <= 0:
        raise ValueError('DAILY_CAPACITY_HOURS 必须大于 0')

    adjustments = adjustments or {}
    anchor = time_utils.next_workday_incl(start_date)
    day_load = {}
    rows = []

    def alloc(earliest, hours, pinned=False):
        """从 earliest 起把 hours 小时填入共享产能池，返回 (首个落工时日, 末日)。

        起点日可能已被占满：first 必须在真正分配到工时后才确定，
        否则会把「顺延前的空转日」误记成工序开始日。
        """
        cur = time_utils.next_workday_incl(earliest)
        first = None
        remaining = hours
        while remaining > 1e-9:
            used = day_load.get(cur, 0.0)
            if pinned and first is None:
                day_load[cur] = used + remaining
                remaining = 0.0
                first = cur
            else:
                free = capacity - used
                if free > 1e-9:
                    if first is None:
                        first = cur
                    take = min(free, remaining)
                    day_load[cur] = used + take
                    remaining -= take
                if remaining > 1e-9:
                    cur = time_utils.next_workday(cur)
        return first, cur

    for order in sorted(orders, key=order_sort_key):
        quantity = getattr(order, 'quantity', 1) or 1
        valid_steps = []
        for step in (getattr(order, 'steps', None) or []):
            hours = step_hours(step, quantity)
            if hours > 0:
                valid_steps.append((step, hours))
        if not valid_steps:
            rows.append(_no_plan_row(order, quantity))
            continue

        manual = bool(getattr(order, 'plan_manual', False))
        writable = getattr(order, 'status', None) in SCHEDULABLE_STATUSES and not manual
        prev_end = None
        step_rows = []
        for step, hours in sorted(valid_steps, key=lambda item: getattr(item[0], 'seq', 0) or 0):
            step_key = str(getattr(step, 'id', ''))
            pinned = step_key in adjustments
            if pinned:
                # session 存 YYYY-MM-DD 字符串，纯函数同时接受 date 对象
                target = adjustments[step_key]
                earliest = date.fromisoformat(target) if isinstance(target, str) else target
            else:
                earliest = prev_end or anchor
            s_start, s_end = alloc(earliest, hours, pinned=pinned)
            prev_end = s_end
            step_rows.append({
                'step_id': getattr(step, 'id', 0),
                'seq': getattr(step, 'seq', 0) or 0,
                'name': getattr(step, 'name', ''),
                'hours': hours,
                'suggest_start': s_start,
                'suggest_end': s_end,
                'adjusted': pinned,
                'overloaded': False,
            })

        due = getattr(order, 'due_date', None)
        o_start, o_end = step_rows[0]['suggest_start'], step_rows[-1]['suggest_end']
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
            'is_expected_late': bool(due is not None and o_end > due),
            'plan_manual': manual,
            'writable': writable,
            'steps': step_rows,
            'no_plan': False,
        })

    overload_days = sorted(
        d for d, load in day_load.items() if load > capacity + CAPACITY_TOLERANCE)
    overload_set = set(overload_days)
    for row in rows:
        for step_row in row['steps']:
            step_row['overloaded'] = step_row['suggest_start'] in overload_set
    return {
        'batch_id': '',
        'start_date': anchor,
        'capacity': capacity,
        'generated_at': '',
        'order_rows': rows,
        'overload_days': overload_days,
        'expected_late_orders': [r['order_id'] for r in rows if r['is_expected_late']],
        'stale': False,
    }


def snapshot_signature(orders) -> str:
    """工单关键字段快照签名（sha256 前 16 位），覆盖排程与回写全部输入。

    含 plan_start_date/plan_end_date：L1 重新倒排也会让签名失效，确认时中止。
    """
    payload = []
    for order in sorted(orders, key=lambda item: getattr(item, 'id', 0) or 0):
        steps = [[
            getattr(s, 'id', 0), getattr(s, 'seq', 0), getattr(s, 'process_id', None),
            bool(getattr(s, 'is_deleted', False)),
            (s.process.standard_hours
             if getattr(s, 'process', None) and not s.process.is_deleted else None),
        ] for s in (getattr(order, 'steps', None) or [])]
        payload.append([
            getattr(order, 'id', 0), getattr(order, 'order_no', ''),
            str(getattr(order, 'plan_start_date', None)),
            str(getattr(order, 'plan_end_date', None)),
            str(getattr(order, 'due_date', None)),
            getattr(order, 'quantity', None), getattr(order, 'priority', None),
            getattr(order, 'status', None), bool(getattr(order, 'plan_manual', False)),
            steps,
        ])
    raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def apply_schedule_plan(order, suggest_start, suggest_end) -> None:
    """L2 专用写库入口：写入正排建议起止日并置 plan_manual=False（O-2）。

    不得改用 L1 apply_plan——后者按交期倒排，会覆盖正排建议日期。
    本函数不 commit，由路由在同一事务内统一提交。
    """
    order.plan_start_date = suggest_start
    order.plan_end_date = suggest_end
    order.plan_manual = False
