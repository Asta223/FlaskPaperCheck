"""薪资服务：按考勤/请假数据 + 薪资档案生成月度薪资单（计算口径集中在此）。

口径：
- 应出勤日 workdays = 当月周一~周五天数（time_utils.workdays_in_month，无节假日表）；
- 出勤天数 attendance_days = 当月有未删除打卡记录的工作日数（去重 work_date）；
- 请假天数 leave_days = 当月已批准请假（LeaveRequest.status='approved'）的 days 之和；
- 日工资 = 月基本工资 / max(1, workdays)；
- 缺勤扣款 = 日工资 × max(0, workdays - attendance_days - leave_days)；
- 加班费 = 加班小时 × 小时工资率 × 1.5（平日加班 1.5 倍，简化不区分周末/节假日）；
- 应发 gross = 月基本工资 - 缺勤扣款 + 加班费 + 补贴 - 其他扣款；
- 实发 net = 应发（不含个税/社保，页面标注"人工确认口径，未含个税社保"）。
- calculate 返回 dict 不写库；save/upsert 落库不 commit。
"""
from datetime import date

from sqlalchemy import func

from app import db
from app.models.attendance import AttendanceRecord
from app.models.leave import LeaveRequest
from app.models.overtime import OvertimeRequest
from app.models.payroll import SalaryProfile, SalaryRecord
from app.utils.time_utils import workdays_in_month


class PayrollServiceError(ValueError):
    """薪资业务非法操作。"""


def period_bounds(period: str):
    """'YYYY-MM' → (first_date, next_month_first)。"""
    try:
        y, m = period.split('-')
        y, m = int(y), int(m)
        if m < 1 or m > 12:
            raise ValueError
    except (ValueError, AttributeError):
        raise PayrollServiceError('薪资月份格式应为 YYYY-MM')
    first = date(y, m, 1)
    next_first = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return first, next_first


def approved_overtime_hours(user_id: int, period: str) -> float:
    """某员工某月已批准加班小时数（来自加班申请单；不写库、不改动手工录入值）。"""
    first, next_first = period_bounds(period)
    total = db.session.query(func.coalesce(func.sum(OvertimeRequest.hours), 0)).filter(
        OvertimeRequest.applicant_id == user_id,
        OvertimeRequest.status == 'approved',
        OvertimeRequest.work_date >= first,
        OvertimeRequest.work_date < next_first,
    ).scalar()
    return round(float(total or 0), 2)


def calculate_salary(user_id: int, period: str, profile: SalaryProfile,
                     overtime_hours: float = 0, allowance: float = 0,
                     deduction: float = 0) -> dict:
    """计算某人某月薪资，返回结果 dict（不写库）。"""
    first, next_first = period_bounds(period)
    year, month = first.year, first.month
    workdays = len(workdays_in_month(year, month))

    # 出勤天数：当月去重打卡工作日
    records = (AttendanceRecord.query
               .filter(AttendanceRecord.user_id == user_id,
                       AttendanceRecord.work_date >= first,
                       AttendanceRecord.work_date < next_first)
               .all())
    attendance_days = float(len({r.work_date for r in records}))

    # 请假天数：当月已批准
    leaves = (LeaveRequest.query
              .filter(LeaveRequest.applicant_id == user_id,
                      LeaveRequest.status == 'approved',
                      LeaveRequest.start_at >= first,
                      LeaveRequest.start_at < next_first)
              .all())
    leave_days = round(sum(float(l.days or 0) for l in leaves), 2)

    base = float(profile.monthly_base or 0)
    hourly = float(profile.hourly_rate or 0)
    daily = base / max(1, workdays)
    absent_days = max(0.0, workdays - attendance_days - leave_days)
    absence_deduction = round(daily * absent_days, 2)
    ot_pay = round((overtime_hours or 0) * hourly * 1.5, 2)
    allowance = round(float(allowance or 0), 2)
    deduction = round(float(deduction or 0), 2)
    gross = round(base - absence_deduction + ot_pay + allowance - deduction, 2)

    return {
        'user_id': user_id, 'period': period,
        'attendance_days': attendance_days, 'leave_days': leave_days, 'workdays': workdays,
        'base_salary': round(base, 2), 'absence_deduction': absence_deduction,
        'overtime_hours': float(overtime_hours or 0), 'overtime_pay': ot_pay,
        'allowance': allowance, 'deduction': deduction,
        'gross_pay': gross, 'net_pay': gross,
    }


def upsert_record(result: dict, operator_id: int = None, remark: str = '') -> SalaryRecord:
    """按 (user_id, period) 新增或更新薪资单（不 commit）。

    同月记录即使已被软删也必须复用：唯一约束仍覆盖软删行，直接 INSERT 会
    触发 IntegrityError，页面表现为“保存没生效、查询页仍为空”。
    """
    rec = (SalaryRecord.query.execution_options(include_deleted=True)
           .filter_by(user_id=result['user_id'], period=result['period']).first())
    if rec is None:
        rec = SalaryRecord(user_id=result['user_id'], period=result['period'],
                           created_by=operator_id)
        db.session.add(rec)
    else:
        # 复用被软删的同月单据，重新生成即恢复到列表可见状态
        rec.is_deleted = False
        if operator_id is not None:
            rec.created_by = operator_id
    rec.attendance_days = result['attendance_days']
    rec.leave_days = result['leave_days']
    rec.workdays = result['workdays']
    rec.base_salary = result['base_salary']
    rec.overtime_hours = result['overtime_hours']
    rec.overtime_pay = result['overtime_pay']
    rec.allowance = result['allowance']
    rec.deduction = result['deduction']
    rec.gross_pay = result['gross_pay']
    rec.net_pay = result['net_pay']
    rec.remark = (remark or '缺勤扣款 ¥%.2f（%d 工作日 / 出勤 %.0f 天 / 请假 %.1f 天）' % (
        result.get('absence_deduction') or 0, result['workdays'],
        result['attendance_days'], result['leave_days']))
    return rec
