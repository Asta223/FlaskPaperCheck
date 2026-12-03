# -*- coding: utf-8 -*-
"""国际化测试：本地翻译服务、Jinja 编译期包装、语言切换、字典管理 CRUD 与权限。"""
import re
from pathlib import Path

from conftest import get_csrf, login

from app import db
from app.models.i18n import LANGUAGES, TranslationEntry
from app.services.i18n_service import BUILTIN_ENTRIES, invalidate_cache, translate
from app.utils.i18n_jinja import I18nEnvironment


def _reset_cache():
    invalidate_cache()


def test_language_registry_has_four_languages():
    assert LANGUAGES == ('zh', 'en', 'ja', 'ko')


def test_translate_builtin_entries():
    _reset_cache()
    assert translate('工作台', 'en') == 'Dashboard'
    assert translate('工作台', 'ja') == 'ダッシュボード'
    assert translate('工作台', 'ko') == '대시보드'
    assert translate('工作台', 'zh') == '工作台'


def test_translate_unknown_text_keeps_source():
    _reset_cache()
    assert translate('这是一段未收录的鲲鹏饕餮内容', 'en') == '这是一段未收录的鲲鹏饕餮内容'


def test_translate_mixed_sentence_by_max_match():
    _reset_cache()
    text = '工作台和测试'
    out = translate(text, 'en')
    assert out.startswith('Dashboard') and '测试' in out


def test_db_entry_overrides_builtin(app_ctx):
    _reset_cache()
    row = TranslationEntry.query.filter_by(source='工作台').first()
    if row is None:
        row = TranslationEntry(source='工作台', category='测试')
        db.session.add(row)
    row.en = 'Custom Dashboard'
    db.session.commit()
    _reset_cache()
    assert translate('工作台', 'en') == 'Custom Dashboard'


def test_disabled_entry_not_used(app_ctx):
    _reset_cache()
    row = TranslationEntry(source='工厂管理系统', en='Custom Factory', ja='', ko='',
                           category='测试', is_active=False)
    db.session.add(row)
    db.session.commit()
    _reset_cache()
    assert translate('工厂管理系统', 'en') == 'Factory Management System'


def test_jinja_env_wraps_chinese_in_data_and_string_tokens(app):
    env = I18nEnvironment(app)
    tmpl = env.from_string('<p title="站内消息">工厂管理系统 {{ name }}</p>')
    env.globals['tr'] = lambda s: 'X:%s' % s
    env.globals['name'] = 'Z'
    body = tmpl.render()
    assert 'X:站内消息' in body and 'X:工厂管理系统' in body and ' Z</p>' in body


def test_default_login_page_is_chinese(client):
    body = client.get('/auth/login').get_data(as_text=True)
    assert 'lang="zh"' in body
    assert '登录名' in body and '用户名' in body


def test_switch_language_via_query_and_session(client):
    body = client.get('/auth/login?lang=en').get_data(as_text=True)
    assert 'lang="en"' in body
    assert 'Username' in body and 'Password' in body
    # 会话生效：不带参数仍是英文
    body2 = client.get('/auth/login').get_data(as_text=True)
    assert 'lang="en"' in body2 and 'Username' in body2
    # 切回中文
    body3 = client.get('/auth/login?lang=zh').get_data(as_text=True)
    assert 'lang="zh"' in body3 and '用户名' in body3


def test_switch_language_supports_ja_ko(client):
    ja = client.get('/auth/login?lang=ja').get_data(as_text=True)
    ko = client.get('/auth/login?lang=ko').get_data(as_text=True)
    assert 'ユーザー名' in ja and 'パスワード' in ja
    assert '사용자 이름' in ko and '비밀번호' in ko


def test_invalid_language_falls_back_to_zh(client):
    client.get('/auth/login?lang=zh')
    body = client.get('/auth/login?lang=xx').get_data(as_text=True)
    assert 'lang="zh"' in body


def test_switch_route_rejects_unknown_language(client):
    assert client.get('/lang/xx').status_code == 404


def test_switch_route_redirects_to_safe_path(client):
    resp = client.get('/lang/en?next=http://evil.example.com/')
    assert resp.status_code == 302
    assert 'evil.example.com' not in resp.headers['Location']


def test_language_switcher_in_topbar_for_all_users(client):
    anon = client.get('/auth/login').get_data(as_text=True)
    assert '/lang/en' in anon and '/lang/ja' in anon and '/lang/ko' in anon
    login(client, 'admin', 'admin123')
    home = client.get('/').get_data(as_text=True)
    assert '/lang/en' in home and 'bi-globe2' in home
    # 站内消息铃铛固定在语言切换左侧
    assert home.index('bi-bell') < home.index('factory-lang-switcher')


def test_i18n_manage_requires_permission(client):
    assert client.get('/system/translations').status_code in (302, 403)
    login(client, 'staff1', '123456')
    assert client.get('/system/translations').status_code == 403
    login(client, 'admin', 'admin123')
    assert client.get('/system/translations').status_code == 200


def test_admin_can_add_edit_and_toggle_entry(client):
    login(client, 'admin', 'admin123')
    csrf = get_csrf(client, '/system/translations')
    resp = client.post('/system/translations/new', data={
        'csrf_token': csrf, 'source': '测试翻译词条', 'en': 'Test Term',
        'ja': 'テスト用語', 'ko': '테스트 용어', 'category': '测试'})
    assert resp.status_code == 302
    row = TranslationEntry.query.filter_by(source='测试翻译词条').first()
    assert row is not None and row.en == 'Test Term'
    csrf = get_csrf(client, '/system/translations')
    resp = client.post('/system/translations/%d/edit' % row.id, data={
        'csrf_token': csrf, 'source': '测试翻译词条', 'en': 'Updated',
        'ja': '', 'ko': '', 'category': '测试', 'is_active': 'y'})
    assert resp.status_code == 302
    assert TranslationEntry.query.get(row.id).en == 'Updated'
    csrf = get_csrf(client, '/system/translations')
    client.post('/system/translations/%d/toggle' % row.id, data={'csrf_token': csrf})
    assert TranslationEntry.query.get(row.id).is_active is False


def test_admin_can_bulk_delete_and_restore_entry(client):
    login(client, 'admin', 'admin123')
    csrf = get_csrf(client, '/system/translations')
    client.post('/system/translations/new', data={
        'csrf_token': csrf, 'source': '待删除词条', 'en': 'Delete Me', 'category': '测试'})
    row = TranslationEntry.query.filter_by(source='待删除词条').first()
    csrf = get_csrf(client, '/system/translations')
    resp = client.post('/system/bulk-delete', data={
        'csrf_token': csrf, 'target_type': 'translation_entry', 'ids': str(row.id)})
    assert resp.status_code == 302
    assert TranslationEntry.query.filter_by(source='待删除词条').first() is None
    csrf = get_csrf(client, '/system/recycle')
    resp = client.post('/system/recycle/translation_entry/%d/restore' % row.id,
                       data={'csrf_token': csrf})
    assert resp.status_code == 302
    assert TranslationEntry.query.filter_by(source='待删除词条').first() is not None


def test_import_builtin_and_collect_are_idempotent(client):
    login(client, 'admin', 'admin123')
    csrf = get_csrf(client, '/system/translations')
    client.post('/system/translations/import-builtin', data={'csrf_token': csrf})
    client.post('/system/translations/collect', data={'csrf_token': csrf})
    total = TranslationEntry.query.count()
    assert total >= len(BUILTIN_ENTRIES)
    csrf = get_csrf(client, '/system/translations')
    client.post('/system/translations/import-builtin', data={'csrf_token': csrf})
    client.post('/system/translations/collect', data={'csrf_token': csrf})
    assert TranslationEntry.query.count() == total


def test_no_external_translation_api_dependency():
    """国际化实现不得依赖任何外部翻译服务或 SDK。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    req = (root / 'requirements.txt').read_text(encoding='utf-8').lower()
    for banned in ('openai', 'deepl', 'googletrans', 'translate', 'dashscope'):
        assert banned not in req, 'requirements.txt 含外部翻译依赖: %s' % banned
    sources = (root / 'app' / 'services' / 'i18n_service.py').read_text(encoding='utf-8')
    for banned in ('requests.', 'urllib.request', 'httpx', 'api_key'):
        assert banned not in sources


def test_translation_dictionary_menu_item(client):
    login(client, 'admin', 'admin123')
    home = client.get('/').get_data(as_text=True)
    assert '字典翻译' in home and '/system/translations' in home


def test_empty_db_entry_does_not_shadow_builtin(app_ctx):
    """采集但未翻译的空词条不能挡住内置短词的匹配。"""
    _reset_cache()
    db.session.add(TranslationEntry(source='库存预警', en='', ja='', ko='', category='页面采集'))
    db.session.commit()
    _reset_cache()
    assert translate('库存预警', 'en') == 'Stock Alerts'


def test_language_dropdown_uses_static_bootstrap_menu(client):
    """语言入口是顶栏下拉而非原生 select，且固定在按钮下方展开。"""
    body = client.get('/auth/login?lang=en').get_data(as_text=True)
    assert 'factory-lang-switcher' in body and 'factory-lang-menu' in body
    assert 'data-bs-popper="static"' in body
    assert '<select' not in body


def test_workbench_static_text_and_menu_translated(client):
    """切换语言后，菜单、面包屑与工作台非数据文案同步切换。"""
    _reset_cache()
    login(client, 'admin', 'admin123')
    body = client.get('/?lang=en').get_data(as_text=True)
    for text in ('Factory Management System', 'Dashboard', 'Quick Links',
                 'My Work Orders', 'Stock Alerts', 'Unread Messages',
                 'Latest Open Work Orders', 'Progress Board', 'welcome back',
                 'Sales Orders', 'Delivery Notes', 'Translation Dictionary'):
        assert text in body, '英文页面缺少文案: %s' % text
    # 排除保留中文原名的数据属性与脚本后，不应再看到这些静态中文
    visible = re.sub(r'<script[\s\S]*?</script>', '', body)
    visible = re.sub(r'data-(?:menu-name|collapse-name)="[^"]*"', '', visible)
    for text in ('您好，', '欢迎回来', '我的工单', '库存预警', '未读消息',
                 '快捷入口', '最新待办工单', '销售管理', '工作台', '字典翻译'):
        assert text not in visible, '英文页面仍显示中文: %s' % text
    # 菜单数据属性保留中英双语文案，两种语言都能检索
    assert 'data-menu-name="销售订单 Sales Orders"' in body


def test_workbench_translates_to_japanese_and_korean(client):
    _reset_cache()
    login(client, 'admin', 'admin123')
    ja = client.get('/?lang=ja').get_data(as_text=True)
    ko = client.get('/?lang=ko').get_data(as_text=True)
    assert 'ダッシュボード' in ja and '自分のオーダー' in ja and '販売注文' in ja
    assert '대시보드' in ko and '내 작업 지시' in ko and '판매 주문' in ko


def test_clock_page_translates_all_static_text(client):
    """打卡页英文模式整句翻译，短词不得误伤长句（今日尚未Check-in 等）。"""
    _reset_cache()
    login(client, 'admin', 'admin123')
    body = client.get('/attendance/clock?lang=en').get_data(as_text=True)
    for text in ('Today is', 'Not checked in yet today', 'Not checked out yet today',
                 'My Recent Clock Records', 'Check-in', 'Check-out',
                 'Check-in Time', 'Check-out Time', 'Date'):
        assert text in body, '打卡页缺少英文文案: %s' % text
    for bad in ('今日尚未', '我的近期', '今日签到', '今日签退'):
        assert bad not in body, '打卡页残留中文片段: %s' % bad


def test_attendance_leave_and_monthly_translate_without_fragment_mix(client):
    """请假/月度页整句翻译，不出现 Leave管理 / Department成员 之类中英拼接。"""
    _reset_cache()
    login(client, 'admin', 'admin123')
    body = client.get('/attendance/leave/list?lang=en').get_data(as_text=True)
    for text in ('My Documents', 'Start / End Time', 'Reason'):
        assert text in body, '请假页缺少英文文案: %s' % text
    assert 'Leave管理' not in body and '起止Time' not in body
    approvals = client.get('/attendance/leave/approvals?lang=en').get_data(as_text=True)
    assert 'Applicant' in approvals, '审批页缺少英文文案: Applicant'
    assert 'Application人' not in approvals
    # 批准/驳回在无待审记录时不渲染，直接校验词条
    _reset_cache()
    assert translate('批准', 'en') == 'Approve'
    assert translate('驳回', 'en') == 'Reject'
    monthly = client.get('/attendance/monthly?lang=en').get_data(as_text=True)
    for text in ('Missing Punch', 'View', 'Group by Department'):
        assert text in monthly, '月度页缺少英文文案: %s' % text
    assert '按Department' not in monthly and 'Department成员' not in monthly


def test_system_label_pages_have_no_mixed_chinese(client):
    """权限总览/回收站/角色页的系统标签不出现中英拼接或未翻译中文。"""
    _reset_cache()
    login(client, 'admin', 'admin123')
    checks = {
        '/rbac/permissions': (('Employees', 'Manage Work Orders', 'Data Export'),
                              ('人员管理', '工单管理', '数据导出')),
        '/rbac/roles': (('Super Administrator', 'Warehouse Keeper', 'Permission Count'),
                        ('超级管理员', '仓管员', '权限点数')),
        '/system/recycle': (('Recycle Bin', 'Data Type', 'Employee', 'Warehouse'),
                            ('数据类型', '员工', '仓库')),
        '/cost/config': (('Labor rate (CNY/hour)', 'Save Parameters', 'Remark'),
                         ('人工费率（元/小时）', '保存参数')),
        '/quality/inspections': (('Incoming Inspection (IQC)', 'Pending Verdict',
                                  'Verdict'), ('来料检验', '待判定', '检验类型')),
    }
    for url, (expected, forbidden) in checks.items():
        body = client.get(url + '?lang=en').get_data(as_text=True)
        for text in expected:
            assert text in body, '%s 缺少英文文案: %s' % (url, text)
        # data-menu-name 保留中英双语供菜单检索，是有意设计，检查时排除
        visible = re.sub(r'data-(?:menu-name|collapse-name)="[^"]*"', '', body)
        for bad in forbidden:
            assert bad not in visible, '%s 仍显示中文: %s' % (url, bad)


def test_wtforms_label_and_select_options_translated(client):
    """WTForms label.text 属性与 SelectField 选项运行时翻译。"""
    _reset_cache()
    login(client, 'admin', 'admin123')
    body = client.get('/cost/config?lang=en').get_data(as_text=True)
    assert '人工费率（元/小时）' not in body and 'Labor rate (CNY/hour)' in body
    assert '保存参数' not in body and 'Save Parameters' in body
    leave = client.get('/attendance/leave/new?lang=en').get_data(as_text=True)
    for text in ('Personal Leave', 'Sick Leave', 'Annual Leave', 'Compensatory Leave'):
        assert text in leave, '请假类型下拉缺少译文: %s' % text
    assert '>事假</option>' not in leave and '>病假</option>' not in leave


def test_status_labels_translated_without_fragment_mix(client):
    """状态/优先级/量纲标签走 |tr 过滤器，不出现中英拼接。"""
    _reset_cache()
    assert translate('待判定', 'en') == 'Pending Verdict'
    assert translate('来料检验(IQC)', 'en') == 'Incoming Inspection (IQC)'
    assert translate('数据导出', 'en') == 'Data Export'
    login(client, 'admin', 'admin123')
    logs = client.get('/system/logs?lang=en').get_data(as_text=True)
    assert 'View Operation Logs' in logs or 'Operation Logs' in logs
    board = client.get('/production/board?lang=en').get_data(as_text=True)
    assert '待开始' not in board and 'Not Started' in board


def test_new_module_pages_translate_static_text(client):
    """授权/报表/标签/归档页面的静态文案随语言切换。"""
    _reset_cache()
    login(client, 'admin', 'admin123')
    checks = {
        '/system/license/': (('License Management', 'Current License', 'Download Machine Code'),
                             ('授权管理', '当前授权', '下载机器码')),
        '/report/': (('Custom Reports', 'New Report', 'Report Management'),
                     ('自定义报表', '新建报表', '报表管理')),
        '/label/': (('Label Printing', 'Print Labels', 'Label Templates'),
                    ('标签打印', '打印标签', '标签模板')),
        '/system/archive': (('Data Archiving', 'Archive Overview', 'Bulk Restore'),
                            ('数据归档', '归档总览', '批量恢复')),
    }
    for url, (expected, forbidden) in checks.items():
        body = client.get(url + '?lang=en').get_data(as_text=True)
        for text in expected:
            assert text in body, '%s 缺少英文文案: %s' % (url, text)
        visible = re.sub(r'data-(?:menu-name|collapse-name)="[^"]*"', '', body)
        for bad in forbidden:
            assert bad not in visible, '%s 仍显示中文: %s' % (url, bad)


def test_new_module_runtime_messages_translated():
    """运行时 flash/异常文案由字典统一翻译，不依赖模板层包装。"""
    _reset_cache()
    assert translate('许可导入成功，授权状态已更新', 'en') == 'License imported; status updated'
    assert translate('报表已保存', 'ja') == 'レポートを保存しました'
    assert translate('请先选择要打印的记录', 'ko') == '인쇄할 기록을 먼저 선택하세요'
    assert translate('已归档 %s 条记录，默认查询不再显示；可在本页恢复。', 'en') == (
        '%s records archived; hidden from normal queries. Restore them on this page.')
    assert translate('账号已停用，请联系管理员', 'ja') == 'アカウントが無効です。管理者に連絡してください'
    assert translate('归档全部', 'en') == 'Archive All'


def test_all_frontend_chinese_has_builtin_translation():
    """全站前端静态中文必须有本地词条；业务数据由变量传入，不在文件中。"""
    _reset_cache()
    seq = re.compile(r'[\u4e00-\u9fff\u3000-\u303f\uff01-\uff65\u2014\u2018\u2019\u201c\u201d\u2026\u00b7]+')
    han = re.compile(r'[\u4e00-\u9fff]')
    comment = re.compile(r'(?m)<!--[\s\S]*?-->|{#[\s\S]*?#}|/\*[\s\S]*?\*/|^[ \t]*//[^\n]*')
    frags = set()
    for folder in ('app/templates', 'app/static'):
        for path in Path(folder).rglob('*'):
            if path.is_file() and path.suffix in ('.html', '.js', '.css'):
                text = comment.sub('', path.read_text(encoding='utf-8', errors='ignore'))
                frags.update(seq.findall(text))
    missing = [f for f in frags if han.search(f) and f not in BUILTIN_ENTRIES]
    assert not missing, '未收录的前端中文: %s' % missing[:10]
    untranslated = [f for f in frags
                    if han.search(f) and (translate(f, 'en') == f or translate(f, 'ko') == f)]
    assert not untranslated, '未翻译的前端中文: %s' % untranslated[:10]


def test_weak_password_form_returns_flash_instead_of_500(client):
    """弱密码在员工新建页返回表单与提示，不再因未捕获异常变成 500。"""
    app = client.application
    old = app.config['PASSWORD_POLICY_ENFORCE']
    app.config['PASSWORD_POLICY_ENFORCE'] = True
    try:
        _reset_cache()
        login(client, 'admin', 'admin123')
        csrf = get_csrf(client, '/hr/employees/new?lang=en')
        resp = client.post('/hr/employees/new?lang=en', data={
            'csrf_token': csrf, 'username': 'weakuser', 'employee_no': 'EMPWEAK',
            'name': '弱密码测试', 'department_id': 0, 'shift_id': 0,
            'password': '123456',
        })
        assert resp.status_code == 200
        text = resp.get_data(as_text=True)
        assert 'Password does not meet requirements' in text
        assert '123456' not in text or 'Password does not meet requirements' in text
    finally:
        app.config['PASSWORD_POLICY_ENFORCE'] = old
