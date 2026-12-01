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
    """分类参数只保留对应分类的条目与热门入口。"""
    clock = _add_faq(CLOCK_QUESTION, CLOCK_ANSWER, category='考勤', keywords='打卡')
    stock = _add_faq('怎么做出入库单？', '选择出入库类型、仓库、物料和数量后确认。',
                     category='仓库库存', keywords='出入库')
    login(client, 'staff1', '123456')
    html = client.get('/help/?category=考勤').get_data(as_text=True)
    assert clock.question in html
    assert stock.question not in html
    assert 'help-cat-badge active' in html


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
    created, skipped = seed_faq_items()
    assert (created, skipped) == (28, 0)
    created, skipped = seed_faq_items()
    assert (created, skipped) == (0, 28)
    rows = FaqItem.query.all()
    assert len(rows) == 28
    assert len({row.question for row in rows}) == 28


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
    assert FaqItem.query.count() == 28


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
