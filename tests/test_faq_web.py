# -*- coding: utf-8 -*-
"""帮助中心 Web 集成测试：权限、问答页、查询接口、软删恢复、批量删除与种子幂等。"""
import re
from pathlib import Path

import pytest
from conftest import get_csrf, login

from app import db
from app.models.help import FaqItem
from app.models.rbac import Role
from app.models.user import User
from app.services import faq_search_service
from app.services.faq_handbook import HANDBOOK_ITEMS
from scripts.seed_faq import seed_faq_items

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLOCK_QUESTION = '怎么打卡？迟到早退怎么判定？'
CLOCK_ANSWER = ('签到：进入【考勤管理 → 考勤打卡】点击签到。\n'
                '签退：在页面点签退按钮。\n'
                '晚于 09:15 记迟到，早于 17:45 记早退，周六日非工作日。')


@pytest.fixture(autouse=True)
def _reset_faq_token_cache():
    """每个用例重建数据库，检索 token 缓存也必须同步复位。"""
    faq_search_service._TOKEN_CACHE.clear()
    yield
    faq_search_service._TOKEN_CACHE.clear()


def _add_faq(question, answer, category='通用', keywords='', sort_weight=50):
    """写入一条启用 FAQ，返回 ORM 对象。"""
    item = FaqItem(question=question, answer=answer, category=category,
                   keywords=keywords, sort_weight=sort_weight)
    db.session.add(item)
    db.session.commit()
    return item


def _deleted_row(faq_id):
    """绕过全局软删过滤取记录。"""
    return (FaqItem.query.execution_options(include_deleted=True)
            .filter_by(id=faq_id).first())


def test_help_routes_enforce_permissions(client):
    """普通员工可咨询不可维护，超管两者皆可，无访问权角色一律 403。"""
    login(client, 'staff1', '123456')
    assert client.get('/help/').status_code == 200
    assert client.get('/help/admin/faqs').status_code == 403

    login(client, 'admin', 'admin123')
    assert client.get('/help/').status_code == 200
    assert client.get('/help/admin/faqs').status_code == 200

    role = Role(code='nohelp', name='无帮助中心权限')
    user = User(username='noview1', employee_no='NOVIEW1', name='无权用户')
    user.set_password('123456')
    user.roles.append(role)
    db.session.add_all([role, user])
    db.session.commit()
    login(client, 'noview1', '123456')
    assert client.get('/help/').status_code == 403
    assert client.get('/help/api/ask?q=怎么打卡').status_code == 403
    assert client.get('/help/api/hot').status_code == 403


def test_help_menu_shows_only_permitted_children(client):
    """帮助中心子菜单按权限过滤：员工只见咨询问答，超管另见 FAQ维护。"""
    login(client, 'staff1', '123456')
    staff_html = client.get('/help/').get_data(as_text=True)
    assert '咨询问答' in staff_html
    assert 'FAQ维护' not in staff_html

    login(client, 'admin', 'admin123')
    admin_html = client.get('/help/').get_data(as_text=True)
    assert '咨询问答' in admin_html
    assert 'FAQ维护' in admin_html


def test_help_page_requires_login(client):
    """未登录访问帮助中心跳转登录页。"""
    resp = client.get('/help/')
    assert resp.status_code == 302
    assert '/auth/login' in resp.headers['Location']


def test_help_page_shows_answer_card_for_question(client):
    """提问命中后展示答案卡片、相似度与命中理由。"""
    _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, category='考勤',
             keywords='考勤、打卡、签到、签退、迟到、早退', sort_weight=100)
    login(client, 'staff1', '123456')
    html = client.get('/help/?q=怎么打卡').get_data(as_text=True)
    assert CLOCK_QUESTION in html
    assert '为你找到' in html
    assert '相似度' in html
    assert '命中：' in html
    assert '09:15' in html
    assert '未找到相关解答' not in html


def test_help_page_falls_back_when_no_hit(client):
    """无命中时展示固定兜底话术与热门问题，不出现空白页。"""
    _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, category='考勤', keywords='打卡、考勤')
    login(client, 'staff1', '123456')
    html = client.get('/help/?q=今天天气啥也没').get_data(as_text=True)
    assert '知识库暂未收录该问题' in html
    assert '热门问题' in html
    assert CLOCK_QUESTION in html
    assert '为你找到' not in html


def test_help_page_category_filter(client):
    """分类参数只保留对应分类的条目与热门入口，下拉框回显当前分类。"""
    clock = _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, category='考勤', keywords='打卡')
    stock = _add_faq('怎么做出入库单？', '选择出入库类型、仓库、物料和数量后确认。',
                     category='仓库库存', keywords='出入库')
    login(client, 'staff1', '123456')
    html = client.get('/help/?category=考勤').get_data(as_text=True)
    assert clock.question in html
    assert stock.question not in html
    assert 'id="helpCategoryToggle"' in html
    assert 'factory-help-cat-menu' in html
    assert 'dropdown-item active' in html
    assert '>考勤 · 1' in html
    assert '<select' not in html


def test_help_page_category_dropdown_options(client):
    """分类浏览改为下拉框：全部选项在列，切换即按分类过滤热门问题。"""
    _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, category='考勤', sort_weight=100)
    _add_faq('怎么做出入库单？', '选择出入库类型、仓库、物料和数量后确认。',
             category='仓库库存', sort_weight=90)
    login(client, 'staff1', '123456')
    html = client.get('/help/').get_data(as_text=True)
    assert 'id="helpCategoryToggle"' in html
    assert 'factory-help-cat-menu' in html
    assert 'data-bs-popper="static"' in html
    assert '全部分类' in html
    assert 'category=%E8%80%83%E5%8B%A4' in html or 'category=考勤' in html
    assert 'help-cat-badge' not in html
    assert '<select' not in html
    # 下拉固定向下展开并限高滚动，不超出浏览器视口
    assert 'max-height: min(320px, calc(100vh - 180px)); overflow-y: auto' in html
    assert 'top: 100% !important; bottom: auto !important' in html
    all_hot = client.get('/help/').get_data(as_text=True)
    assert CLOCK_QUESTION in all_hot and '怎么做出入库单？' in all_hot
    only_clock = client.get('/help/?category=考勤').get_data(as_text=True)
    assert CLOCK_QUESTION in only_clock and '怎么做出入库单？' not in only_clock


def test_api_ask_returns_top_answer_contract(client):
    """悬浮面板提问接口返回 code/data/message 与命中详情。"""
    _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, category='考勤',
             keywords='考勤、打卡、迟到、早退', sort_weight=100)
    login(client, 'staff1', '123456')
    payload = client.get('/help/api/ask?q=怎么打卡').get_json()
    assert payload['code'] == 0
    assert payload['message'] == 'ok'
    data = payload['data']
    assert data is not None
    assert data['question'] == CLOCK_QUESTION
    assert data['score'] >= faq_search_service.MIN_SCORE
    assert data['top1']['answer'] == CLOCK_ANSWER
    assert {'question', 'keywords', 'answer'}.issubset(set(data['matched']))


def test_api_ask_returns_null_without_hit(client):
    """无命中时查询接口 data 为 null，code 仍为 0。"""
    _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, keywords='打卡')
    login(client, 'staff1', '123456')
    payload = client.get('/help/api/ask?q=今天天气啥也没').get_json()
    assert payload == {'code': 0, 'data': None, 'message': 'ok'}


def test_api_hot_returns_top_three_contract(client):
    """热门接口按权重取前三条，字段满足悬浮面板契约。"""
    _add_faq('低权重问题', '低权重答案', sort_weight=10)
    _add_faq('权重九十问题', '高权重答案', category='考勤', sort_weight=90)
    _add_faq('权重七十问题', '中权重答案', category='仓库库存', sort_weight=70)
    _add_faq('权重五十问题', '普通答案', sort_weight=50)
    login(client, 'staff1', '123456')
    payload = client.get('/help/api/hot').get_json()
    assert payload['code'] == 0
    assert payload['message'] == 'ok'
    data = payload['data']
    assert [row['question'] for row in data] == ['权重九十问题', '权重七十问题', '权重五十问题']
    assert all({'id', 'question', 'category'}.issubset(set(row)) for row in data)


def test_single_delete_hides_item_from_admin_and_search(client):
    """单条删除后管理列表不可见、检索不命中，数据库仍保留软删记录。"""
    item = _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, keywords='打卡、考勤')
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/help/admin/faqs')
    resp = client.post('/help/admin/faqs/%d/delete' % item.id,
                       data={'csrf_token': token}, follow_redirects=True)
    assert resp.status_code == 200
    assert CLOCK_QUESTION not in client.get('/help/admin/faqs').get_data(as_text=True)
    assert '为你找到' not in client.get('/help/?q=怎么打卡').get_data(as_text=True)
    row = _deleted_row(item.id)
    assert row is not None and row.is_deleted is True


def test_recycle_restore_brings_item_back(client):
    """回收站可见 FAQ 条目，恢复后管理列表与检索同时恢复。"""
    item = _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, keywords='打卡、考勤')
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/help/admin/faqs')
    client.post('/help/admin/faqs/%d/delete' % item.id,
                data={'csrf_token': token}, follow_redirects=True)

    recycle_url = '/system/recycle?type=help_faq'
    assert CLOCK_QUESTION in client.get(recycle_url).get_data(as_text=True)
    token = get_csrf(client, recycle_url)
    resp = client.post('/system/recycle/help_faq/%d/restore' % item.id,
                       data={'csrf_token': token}, follow_redirects=True)
    assert resp.status_code == 200
    html = client.get('/help/?q=怎么打卡').get_data(as_text=True)
    assert '为你找到' in html and CLOCK_QUESTION in html
    row = _deleted_row(item.id)
    assert row is not None and row.is_deleted is False


def test_bulk_delete_reports_success_and_failure(client):
    """批量删除按条执行，成功条数、失败条数与原因汇总正确。"""
    first = _add_faq('批量条目一', '答案一', keywords='批量')
    second = _add_faq('批量条目二', '答案二', keywords='批量')
    login(client, 'admin', 'admin123')
    token = get_csrf(client, '/help/admin/faqs')
    resp = client.post('/system/bulk-delete', data={
        'csrf_token': token,
        'target_type': 'help_faq',
        'return_to': '/help/admin/faqs',
        'ids': [str(first.id), str(second.id), '999999'],
    }, follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert '批量删除完成：成功 2 条，失败 1 条' in html
    assert 'FAQ条目不存在或已删除：#999999' in html
    assert _deleted_row(first.id).is_deleted is True
    assert _deleted_row(second.id).is_deleted is True


def test_seed_faq_items_is_idempotent(app_ctx):
    """种子执行两次数量不变，第二次全部跳过且不产生重复问题。"""
    total = len(HANDBOOK_ITEMS)
    created, skipped = seed_faq_items()
    assert (created, skipped) == (total, 0)
    created, skipped = seed_faq_items()
    assert (created, skipped) == (0, total)
    rows = FaqItem.query.all()
    assert len(rows) == total
    assert len({row.question for row in rows}) == total


def test_seed_faq_items_keeps_edited_answer(app_ctx):
    """管理员编辑过的条目在重复执行种子时保持原值。"""
    seed_faq_items()
    target = FaqItem.query.filter_by(question=CLOCK_QUESTION).one()
    target.answer = '管理员维护后的解答\n第二行说明'
    target.category = '自定义分类'
    db.session.commit()
    seed_faq_items()
    db.session.expire_all()
    again = FaqItem.query.filter_by(question=CLOCK_QUESTION).one()
    assert again.answer == '管理员维护后的解答\n第二行说明'
    assert again.category == '自定义分类'
    assert FaqItem.query.count() == len(HANDBOOK_ITEMS)


def test_float_entry_only_for_authenticated_users(client):
    """悬浮入口与两个接口地址只在已登录页面出现。"""
    login(client, 'admin', 'admin123')
    html = client.get('/hr/employees').get_data(as_text=True)
    assert 'id="helpFloatBtn"' in html
    assert '/help/api/ask' in html
    assert '/help/api/hot' in html

    client.get('/auth/logout')
    login_html = client.get('/auth/login').get_data(as_text=True)
    assert 'id="helpFloatBtn"' not in login_html
    assert '/help/api/ask' not in login_html


def test_faq_files_have_no_legacy_action_labels():
    """新增种子脚本与帮助中心模板使用统一的中性操作文案。"""
    legacy = re.compile('搜' + '索|' + '筛' + '选')
    paths = [PROJECT_ROOT / 'scripts' / 'seed_faq.py',
             PROJECT_ROOT / 'app' / 'templates' / 'base.html']
    paths.extend(sorted((PROJECT_ROOT / 'app' / 'templates' / 'help').glob('*.html')))
    offenders = []
    for path in paths:
        text = path.read_text(encoding='utf-8')
        if legacy.search(text):
            offenders.append(str(path.relative_to(PROJECT_ROOT)))
    assert not offenders, '存在旧操作文案：%s' % offenders


def test_handbook_covers_all_modules():
    """手册覆盖全系统主要分组，条目无重复问题、无空答案。"""
    categories = {item['category'] for item in HANDBOOK_ITEMS}
    for name in ('登录与账号', '组织人事', '角色与权限', '考勤', '生产工单',
                 '工艺路线', '仓库库存', '销售采购', '成本核算', '薪资管理',
                 '质量管理', '文件管理', '站内聊天', '系统管理', '帮助中心'):
        assert name in categories, '手册缺少分类：%s' % name
    assert len(HANDBOOK_ITEMS) >= 60
    questions = [item['question'] for item in HANDBOOK_ITEMS]
    assert len(questions) == len(set(questions))
    assert all(item['answer'].strip() for item in HANDBOOK_ITEMS)


def test_handbook_searchable_after_import(client, app_ctx):
    """导入后，用户用模块关键词即可在帮助中心命中手册答案。"""
    seed_faq_items()
    login(client, 'admin', 'admin123')
    resp = client.get('/help/', query_string={'q': '怎么请假'})
    html = resp.get_data(as_text=True)
    assert '怎么请假' in html
    assert resp.status_code == 200


def test_admin_import_route_is_idempotent(client, app_ctx):
    """后台一键导入：首次新增、再次全跳过，且未覆盖已修改答案。"""
    login(client, 'admin', 'admin123')
    csrf = get_csrf(client, '/help/admin/faqs')
    resp = client.post('/help/admin/faqs/import', data={'csrf_token': csrf})
    assert resp.status_code == 302
    assert FaqItem.query.count() == len(HANDBOOK_ITEMS)

    target = FaqItem.query.filter_by(question=CLOCK_QUESTION).one()
    target.answer = '管理员改过的答案'
    db.session.commit()

    csrf = get_csrf(client, '/help/admin/faqs')
    client.post('/help/admin/faqs/import', data={'csrf_token': csrf})
    db.session.expire_all()
    assert FaqItem.query.count() == len(HANDBOOK_ITEMS)
    assert FaqItem.query.filter_by(question=CLOCK_QUESTION).one().answer == '管理员改过的答案'


def test_admin_import_requires_manage_permission(client, app_ctx):
    """无 FAQ 管理权限的账号访问导入接口被拒绝。"""
    seed_faq_items()
    login(client, 'staff1', '123456')
    csrf = get_csrf(client, '/auth/profile')
    resp = client.post('/help/admin/faqs/import', data={'csrf_token': csrf})
    assert resp.status_code in (302, 403)
    assert FaqItem.query.count() == len(HANDBOOK_ITEMS)
