"""班次服务：工作时段计算、产能、跨天打卡判定、班次下拉数据。

口径：
- 工作时段 = [上班, 下班]（跨天则拆为当天 [start,24:00) + 次日 [00:00,end]）扣除休息时段；
- 打卡归集按上班日：跨天夜班次日凌晨签退补到上班日那条记录；
- 缺班次/软删班次一律回退默认白班，避免员工无班次时打卡失败。
"""
import re
from datetime import date, datetime, time, timedelta

from app import db
from app.models.shift import Shift

_HHMM_RE = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)$')


def _parse_hhmm(value) -> time:
    matched = _HHMM_RE.match(str(value or '').strip())
    if not matched:
        return time(0, 0)
    return time(int(matched.group(1)), int(matched.group(2)))


def _is_cross_day(start: time, end: time) -> bool:
    """下班时间 ≤ 上班时间视为跨天（22:00–06:00 等）。"""
    return (end.hour, end.minute) <= (start.hour, start.minute)


def default_shift() -> Shift:
    """默认班次：优先编码 day 的未删除班次，其次任一未删除班次，最后内存兜底。"""
    shift = Shift.query.filter_by(code='day').first()
    if shift is not None:
        return shift
    shift = Shift.query.order_by(Shift.id.asc()).first()
    if shift is not None:
        return shift
    # 无数据库记录时返回未持久化对象，供无迁移环境/单测使用
    return Shift(name='白班', code='day', start_time='09:00', end_time='18:00',
                 late_grace_min=15, early_grace_min=15, rest_ranges='[]', is_cross_day=False)


def get_shift(user=None, shift_id=None) -> Shift:
    """取员工班次；用户无班次或班次被删时回退默认白班。"""
    sid = shift_id
    if sid is None and user is not None:
        sid = getattr(user, 'shift_id', None)
    if sid:
        shift = db.session.get(Shift, int(sid))
        if shift is not None and not getattr(shift, 'is_deleted', False):
            return shift
    return default_shift()


def all_shifts() -> list:
    """未删除班次列表（下拉数据源），按 id 升序。"""
    return Shift.query.order_by(Shift.id.asc()).all()


def shift_choices() -> list:
    """[(id, name)] 供 WTForms SelectField 使用。"""
    return [(s.id, s.name) for s in all_shifts()]


def _rest_ranges(shift) -> list:
    """解析并规范化休息时段为 [(time, time)]，忽略非法项。"""
    result = []
    for item in shift.rest_list():
        if not isinstance(item, dict):
            continue
        s = _parse_hhmm(item.get('start'))
        e = _parse_hhmm(item.get('end'))
        if (e.hour, e.minute) > (s.hour, s.minute):
            result.append((s, e))
    return result


def _subtract_rest(windows: list, shift) -> list:
    """从工作时段中扣除休息时段，返回剩余 [(datetime, datetime)]。"""
    rests = _rest_ranges(shift)
    if not rests:
        return windows
    result = []
    for w_start, w_end in windows:
        segments = [(w_start, w_end)]
        for r_start, r_end in rests:
            next_segments = []
            for seg_start, seg_end in segments:
                r_s = datetime.combine(seg_start.date(), r_start)
                r_e = datetime.combine(seg_start.date(), r_end)
                if r_e <= seg_start or r_s >= seg_end:
                    next_segments.append((seg_start, seg_end))
                    continue
                if r_s > seg_start:
                    next_segments.append((seg_start, min(r_s, seg_end)))
                if r_e < seg_end:
                    next_segments.append((max(r_e, seg_start), seg_end))
            segments = next_segments
        result.extend(segments)
    return result


def work_windows(shift, day: date) -> list:
    """返回某工作日的工作时段 [(datetime, datetime)]，已扣除休息。

    跨天班次：当天 [start, 24:00) + 次日 [00:00, end]，两段都在同一"班次日"口径下。
    """
    start = _parse_hhmm(shift.start_time)
    end = _parse_hhmm(shift.end_time)
    cross = bool(shift.is_cross_day) or _is_cross_day(start, end)
    day_start = datetime.combine(day, start)
    if not cross:
        day_end = datetime.combine(day, end)
        return _subtract_rest([(day_start, day_end)], shift)
    # 跨天：当天到 24:00，次日 00:00 到 end
    midnight = datetime.combine(day, time(23, 59, 59)) + timedelta(seconds=1)
    next_end = datetime.combine(day + timedelta(days=1), end)
    return _subtract_rest([(day_start, midnight), (midnight, next_end)], shift)


def capacity_hours(shift) -> float:
    """班次单个工作日的可用工时（扣除休息，保留 2 位）。"""
    total = sum((end - start).total_seconds() / 3600
                for start, end in work_windows(shift, date(2000, 1, 3)))
    return round(total, 2)


def judge_clock(shift, work_date: date, check_in: datetime, check_out: datetime) -> dict:
    """按班次判定迟到/早退分钟与日状态短码（不写库，供 evaluate_record 调用）。

    迟到阈值 = 上班时间 + 宽限；早退阈值 = 下班时间 - 宽限。
    跨天：签退若为次日凌晨，用 work_date+1 拼 datetime 计算，避免负分钟。
    """
    codes = []
    late_minutes = 0
    early_minutes = 0
    start = _parse_hhmm(shift.start_time)
    end = _parse_hhmm(shift.end_time)
    cross = bool(shift.is_cross_day) or _is_cross_day(start, end)
    shift_start_dt = datetime.combine(work_date, start)
    shift_end_dt = datetime.combine(work_date + timedelta(days=1) if cross else work_date, end)

    if check_in is not None:
        late_cutoff = shift_start_dt + timedelta(minutes=int(shift.late_grace_min or 0))
        if check_in > late_cutoff:
            late_minutes = max(0, int((check_in - shift_start_dt).total_seconds() // 60))
            codes.append('late')

    if check_out is not None:
        early_cutoff = shift_end_dt - timedelta(minutes=int(shift.early_grace_min or 0))
        if check_out < early_cutoff:
            early_minutes = max(0, int((shift_end_dt - check_out).total_seconds() // 60))
            codes.append('early')

    return {
        'late_minutes': late_minutes,
        'early_minutes': early_minutes,
        'day_status': ','.join(codes) if codes else 'normal',
    }


def resolve_check_out_work_date(shift, check_out_time: datetime) -> date:
    """跨天夜班：次日凌晨（时刻 < 上班时间 且 ≤ 下班时间）签退归到上班日。

    例：夜班 22:00–06:00，次日 05:50 签退，时刻 05:50 < 22:00 → 归到前一天（上班日）。
    白班或非跨天班次直接返回签退当天。
    """
    start = _parse_hhmm(shift.start_time)
    end = _parse_hhmm(shift.end_time)
    cross = bool(shift.is_cross_day) or _is_cross_day(start, end)
    if not cross:
        return check_out_time.date()
    now_t = check_out_time.time()
    if (now_t.hour, now_t.minute) < (start.hour, start.minute) \
            and (now_t.hour, now_t.minute) <= (end.hour, end.minute):
        return check_out_time.date() - timedelta(days=1)
    return check_out_time.date()


def validate_shift(name, code, start_time, end_time, late_grace_min, early_grace_min,
                   rest_text=None, is_cross_day=False, exclude_id=None):
    """校验班次参数并返回规范化的 fields dict；非法输入抛 ValueError。"""
    name = str(name or '').strip()
    code = str(code or '').strip().lower()
    start = str(start_time or '').strip()
    end = str(end_time or '').strip()
    if not name:
        raise ValueError('班次名称不能为空')
    if not _HHMM_RE.match(start) or not _HHMM_RE.match(end):
        raise ValueError('上下班时间须为 HH:MM 格式（00:00–23:59）')
    try:
        late_grace = int(late_grace_min)
        early_grace = int(early_grace_min)
    except (TypeError, ValueError):
        raise ValueError('宽限分钟须为整数')
    if not (0 <= late_grace <= 240) or not (0 <= early_grace <= 240):
        raise ValueError('宽限分钟须在 0–240 之间')
    # 编码唯一（应用层校验，排除自身；软删记录不占编码）
    from app.models.user import User
    dup = Shift.query.filter_by(code=code).first()
    if dup is not None and dup.id != exclude_id:
        raise ValueError('班次编码已存在')
    cross = bool(is_cross_day) or _is_cross_day(_parse_hhmm(start), _parse_hhmm(end))
    if not cross and start >= end:
        raise ValueError('上班时间须早于下班时间（跨天请勾选跨天班次）')
    # 休息时段解析由 ShiftForm.parse_rest 负责，这里接收 JSON 字符串
    rest_json = rest_text if isinstance(rest_text, str) else '[]'
    return {
        'name': name, 'code': code, 'start_time': start, 'end_time': end,
        'late_grace_min': late_grace, 'early_grace_min': early_grace,
        'rest_ranges': rest_json, 'is_cross_day': cross,
    }


def employee_count(shift_id) -> int:
    """引用该班次的在职员工数（软删员工不计）。"""
    from app.models.user import User
    return User.query.filter(User.shift_id == shift_id).count()


def seed_default_shifts():
    """幂等播种白班/夜班：已存在则不覆盖管理员改过的值。"""
    from app import db
    created = False
    if Shift.query.filter_by(code='day').first() is None:
        db.session.add(Shift(name='白班', code='day', start_time='09:00', end_time='18:00',
                             late_grace_min=15, early_grace_min=15,
                             rest_ranges='[{"start":"12:00","end":"13:00"}]',
                             is_cross_day=False))
        created = True
    if Shift.query.filter_by(code='night').first() is None:
        db.session.add(Shift(name='夜班', code='night', start_time='22:00', end_time='06:00',
                             late_grace_min=15, early_grace_min=15,
                             rest_ranges='[{"start":"00:00","end":"00:30"}]',
                             is_cross_day=True))
        created = True
    if created:
        db.session.commit()
    return created
