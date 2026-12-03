# -*- coding: utf-8 -*-
"""考勤班次配置测试：默认值、后台修改、判定联动、FAQ 同步与权限。"""
from datetime import date, datetime

from conftest import get_csrf, login

from app import db
from app.models.attendance import AttendanceRecord
from app.models.help import FaqItem
from app.services import attendance_config_service
from app.services.attendance_config_service import RULE_PLACEHOLDER_SENTENCE
from app.services.attendance_service import evaluate_record
from app.services.faq_handbook import _LEGACY_ATTENDANCE_RULE, import_handbook
from app.models.user import User


def test_default_shift_when_no_row(app_ctx):
    """未配置时回退 config.py 默认 09:00–18:00、宽限 15 分钟。"""
    settings = attendance_config_service.current_settings()
    assert settings == {'shift_start': '09:00', 'shift_end': '18:00',
                        'late_grace_min': 15, 'early_grace_min': 15}
    values = attendance_config_service.rule_values()
    assert values['LATE_CUTOFF'] == '09:15'
    assert values['EARLY_CUTOFF'] == '17:45'


def test_admin_can_save_shift_settings(client):
    login(client, 'admin', 'admin123')
    csrf = get_csrf(client, '/system/attendance-config')
    resp = client.post('/system/attendance-config', data={
        'csrf_token': csrf, 'shift_start': '08:30', 'shift_end': '17:30',
        'late_grace_min': '10', 'early_grace_min': '20'})
    assert resp.status_code == 302
    settings = attendance_config_service.current_settings()
    assert settings['shift_start'] == '08:30' and settings['shift_end'] == '17:30'
    assert settings['late_grace_min'] == 10 and settings['early_grace_min'] == 20
    values = attendance_config_service.rule_values()
    assert values['LATE_CUTOFF'] == '08:40'
    assert values['EARLY_CUTOFF'] == '17:10'


def test_shift_settings_drive_late_and_early_evaluation(app_ctx):
    """改班后迟到/早退按新阈值判定。"""
    attendance_config_service.save_settings('08:30', '17:30', 10, 20)
    workday = date(2026, 12, 2)  # 周三
    uid = User.query.first().id
    record = AttendanceRecord(
        user_id=uid, work_date=workday,
        check_in_at=datetime.combine(workday, datetime.min.time().replace(hour=9, minute=0)),
        check_out_at=datetime.combine(workday, datetime.min.time().replace(hour=16, minute=0)),
    )
    evaluate_record(record)
    # 09:00 晚于 08:40 → 迟到 30 分钟；16:00 早于 17:10 → 早退 90 分钟
    assert record.late_minutes == 30
    assert record.early_leave_minutes == 90
    assert record.day_status == 'late,early'


def test_save_settings_rejects_invalid_values(app_ctx):
    for args in (('25:00', '18:00', 15, 15),
                 ('18:00', '09:00', 15, 15),
                 ('09:00', '18:00', -1, 15),
                 ('09:00', '18:00', 241, 15)):
        try:
            attendance_config_service.save_settings(*args)
        except ValueError:
            continue
        raise AssertionError('非法参数未被拒绝: %r' % (args,))


def test_faq_answer_renders_current_shift(app_ctx):
    """FAQ 答案中的占位符按当前配置渲染。"""
    item = FaqItem(question='班次规则',
                   answer='班次：{SHIFT_START}-{SHIFT_END}，{LATE_CUTOFF} 后迟到，宽限 {LATE_GRACE_MIN} 分钟',
                   category='考勤')
    db.session.add(item)
    db.session.commit()
    assert '班次：09:00-18:00，09:15 后迟到，宽限 15 分钟' in item.to_dict()['answer']
    attendance_config_service.save_settings('08:00', '17:00', 5, 5)
    assert '班次：08:00-17:00，08:05 后迟到，宽限 5 分钟' in item.to_dict()['answer']


def test_import_handbook_updates_legacy_attendance_answer(app_ctx):
    """历史写死时间的 FAQ 在导入时升级为动态占位符。"""
    item = FaqItem(question='怎么打卡？迟到早退怎么判定？',
                   answer='请打卡。\n' + _LEGACY_ATTENDANCE_RULE, category='考勤')
    db.session.add(item)
    db.session.commit()
    import_handbook()
    assert RULE_PLACEHOLDER_SENTENCE in item.answer
    assert '09:15' not in item.answer
    assert '请打卡。' in item.answer


def test_shift_settings_page_requires_permission(client):
    assert client.get('/system/attendance-config').status_code in (302, 403)
    login(client, 'staff1', '123456')
    assert client.get('/system/attendance-config').status_code == 403
    login(client, 'admin', 'admin123')
    body = client.get('/system/attendance-config').get_data(as_text=True)
    assert body.count('name="shift_start"') == 1
    assert '班次设置' in body


def test_shift_settings_menu_for_superadmin(client):
    login(client, 'admin', 'admin123')
    home = client.get('/').get_data(as_text=True)
    assert '/system/shifts' in home
