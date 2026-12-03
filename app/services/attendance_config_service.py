"""考勤班次配置服务：单例参数读写、判定阈值与 FAQ 规则文案。

配置优先级：数据库单例（管理员在后台维护）> config.py 默认值。
考勤判定与帮助中心 FAQ 共用同一份参数，修改后无需改代码或手工改知识库。
"""
import re
from datetime import date, datetime, time, timedelta

from flask import current_app, has_app_context

from app import db
from app.models.attendance_config import AttendanceConfig
from app.services.log_service import log_operation

_HHMM_RE = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)$')
_CONFIG_ID = 1

# FAQ 答案里的占位符；渲染时由 rule_values() 替换成当前配置值
RULE_PLACEHOLDER_SENTENCE = (
    '标准班次 {SHIFT_START}–{SHIFT_END}，宽限 {LATE_GRACE_MIN} 分钟；'
    '签到晚于 {LATE_CUTOFF} 记迟到，签退早于 {EARLY_CUTOFF} 记早退；周六日非工作日。'
)


def _default_settings() -> dict:
    """读取 config.py 中的默认班次参数（无应用上下文时回退内置默认值）。"""
    if has_app_context():
        cfg = current_app.config
        return {
            'shift_start': cfg.get('SHIFT_START', '09:00'),
            'shift_end': cfg.get('SHIFT_END', '18:00'),
            'late_grace_min': int(cfg.get('LATE_GRACE_MIN', 15)),
            'early_grace_min': int(cfg.get('EARLY_GRACE_MIN', 15)),
        }
    return {'shift_start': '09:00', 'shift_end': '18:00',
            'late_grace_min': 15, 'early_grace_min': 15}


def get_config(create: bool = False):
    """返回单例配置；create=True 时按默认值建行并提交。"""
    row = db.session.get(AttendanceConfig, _CONFIG_ID)
    if row is None and create:
        defaults = _default_settings()
        row = AttendanceConfig(id=_CONFIG_ID, **defaults)
        db.session.add(row)
        db.session.commit()
    return row


def current_settings() -> dict:
    """当前生效的班次参数（数据库优先，未配置时用 config.py 默认值）。"""
    row = get_config()
    if row is None:
        return _default_settings()
    return {
        'shift_start': row.shift_start,
        'shift_end': row.shift_end,
        'late_grace_min': int(row.late_grace_min),
        'early_grace_min': int(row.early_grace_min),
    }


def _parse_hhmm(value: str) -> time:
    """把 HH:MM 解析为 time；非法值回退 09:00。"""
    matched = _HHMM_RE.match(str(value or '').strip())
    if not matched:
        return time(9, 0)
    return time(int(matched.group(1)), int(matched.group(2)))


def _shift_time(value: str, minutes: int) -> time:
    """在指定时间上加减分钟，跨天时仍返回 time。"""
    base = datetime.combine(date(2000, 1, 1), _parse_hhmm(value))
    return (base + timedelta(minutes=minutes)).time()


def rule_values() -> dict:
    """返回 FAQ 占位符对应的当前值（白班为主，另附夜班占位符）。"""
    settings = current_settings()
    values = {
        'SHIFT_START': settings['shift_start'],
        'SHIFT_END': settings['shift_end'],
        'LATE_GRACE_MIN': settings['late_grace_min'],
        'EARLY_GRACE_MIN': settings['early_grace_min'],
        'LATE_CUTOFF': _shift_time(settings['shift_start'], settings['late_grace_min']).strftime('%H:%M'),
        'EARLY_CUTOFF': _shift_time(settings['shift_end'], -settings['early_grace_min']).strftime('%H:%M'),
    }
    # 夜班占位符：FAQ 可写「夜班 {NIGHT_SHIFT_START}–{NIGHT_SHIFT_END}」
    try:
        from app.services import shift_service
        night = shift_service.default_shift()
        all_shifts = shift_service.all_shifts()
        night = next((s for s in all_shifts if s.code == 'night'), night)
        values['NIGHT_SHIFT_START'] = getattr(night, 'start_time', '22:00')
        values['NIGHT_SHIFT_END'] = getattr(night, 'end_time', '06:00')
        values['NIGHT_LATE_CUTOFF'] = _shift_time(
            values['NIGHT_SHIFT_START'], int(getattr(night, 'late_grace_min', 15) or 0)).strftime('%H:%M')
    except Exception:
        values['NIGHT_SHIFT_START'] = '22:00'
        values['NIGHT_SHIFT_END'] = '06:00'
        values['NIGHT_LATE_CUTOFF'] = '22:15'
    return values


def thresholds() -> tuple:
    """返回 (shift_start, late_cutoff, shift_end, early_cutoff) 四个 time。"""
    settings = current_settings()
    return (
        _parse_hhmm(settings['shift_start']),
        _shift_time(settings['shift_start'], settings['late_grace_min']),
        _parse_hhmm(settings['shift_end']),
        _shift_time(settings['shift_end'], -settings['early_grace_min']),
    )


def rule_sentence() -> str:
    """当前配置对应的完整规则文案（用于班次设置页预览，按界面语言翻译）。"""
    from app.utils.i18n_context import t
    values = rule_values()
    return t(RULE_PLACEHOLDER_SENTENCE).format(**values)


def save_settings(shift_start: str, shift_end: str,
                  late_grace_min, early_grace_min) -> AttendanceConfig:
    """校验并保存班次参数；非法输入抛 ValueError，由路由层转成表单提示。"""
    start = str(shift_start or '').strip()
    end = str(shift_end or '').strip()
    if not _HHMM_RE.match(start) or not _HHMM_RE.match(end):
        raise ValueError('上下班时间须为 HH:MM 格式（00:00–23:59）')
    if start >= end:
        raise ValueError('上班时间须早于下班时间')
    try:
        late_grace = int(late_grace_min)
        early_grace = int(early_grace_min)
    except (TypeError, ValueError):
        raise ValueError('宽限分钟须为整数')
    if not (0 <= late_grace <= 240) or not (0 <= early_grace <= 240):
        raise ValueError('宽限分钟须在 0–240 之间')

    row = get_config(create=True)
    row.shift_start = start
    row.shift_end = end
    row.late_grace_min = late_grace
    row.early_grace_min = early_grace
    # 兼容：旧单例设置页作为「默认白班」快捷入口，保存时同步到白班班次档案，
    # 保证实际打卡判定（已改为按员工班次）与旧测试/FAQ 口径一致。
    from app.models.shift import Shift
    from app.services import shift_service
    try:
        day_shift = shift_service.default_shift()
        if isinstance(day_shift, Shift) and day_shift.id:
            day_shift.start_time = start
            day_shift.end_time = end
            day_shift.late_grace_min = late_grace
            day_shift.early_grace_min = early_grace
            day_shift.is_cross_day = (end <= start)
    except Exception:
        pass  # 无 shifts 表时（旧环境未迁移）仅保存单例，不影响原有行为
    log_operation(module='system', action='update', target_type='attendance_config',
                  target_id=row.id,
                  summary='修改考勤班次：%s–%s，迟到宽限 %d 分钟，早退宽限 %d 分钟'
                          % (start, end, late_grace, early_grace))
    db.session.commit()
    return row
