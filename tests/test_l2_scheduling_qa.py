# -*- coding: utf-8 -*-
"""L2 有限产能排程 QA 独立回归（Edward）。

与 tests/test_l2_scheduling.py 相互独立，不修改工程师的用例。
验证重点：
- L1 七函数语义不被污染，L2 confirm 绝不走 L1 apply_plan（源码 + 行为双重验证）；
- 排序全序 / 工时口径 / 产能池跨天 / 人工钉住超载 / 超期与幂等等算法边界；
- 生成只读、确认写库、签名陈旧、审计去重、权限与 session 守卫；
- 页面真渲染、完整 generate→adjust→confirm HTTP 流程、四语国际化。
"""
import inspect
import random
import re
import time
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import MultiDict

from conftest import get_csrf, login

from app import db
from app.models import Department, Process, Role, User, WorkOrder, WorkOrderStep
from app.models.system import OperationLog
from app.routes import production as production_routes
from app.services import scheduling_service as svc
from app.services.i18n_service import translate

FRI = date(2025, 1, 10)
SAT = date(2025, 1, 11)
MON = date(2025, 1, 13)
TUE = date(2025, 1, 14)
WED = date(2025, 1, 15)
THU = date(2025, 1, 9)
BACKWARD_MON = date(2025, 1, 8)   # 20h / 8h = 3 工作日，从 FRI 倒排到 WED(1/8)


# ------------------------------------------------------------------ 纯函数夹具
def _qa_process(process_id, hours, deleted=False):
    return SimpleNamespace(id=process_id, standard_hours=hours, is_deleted=deleted)


def _qa_step(step_id, process, seq=1, deleted=False, name='QA工序', labor_hours=999):
    return SimpleNamespace(
        id=step_id, process_id=(process.id if process else None), process=process,
        seq=seq, name=name, is_deleted=deleted, labor_hours=labor_hours)


def _qa_order(order_id, steps=None, quantity=1, due=None, priority='normal',
              status='pending', manual=False, start=None, end=None, order_no=None):
    return SimpleNamespace(
        id=order_id, order_no=order_no or ('QA-%03d' % order_id),
        product_name='QA产品%d' % order_id, quantity=quantity, due_date=due,
        priority=priority, status=status, plan_manual=manual,
        plan_start_date=start, plan_end_date=end, steps=steps or [])


# ------------------------------------------------------------------ Web 夹具
def _qa_create_order(order_no, quantity=1, due=FRI, hours=(2.0,),
                     priority='normal', manual=False, start=None, end=None,
                     department=None, product_name=None):
    """构造带有效工序的工单（product_name 用业务数据，验证不翻译）。"""
    admin = User.query.filter_by(username='admin').first()
    order = WorkOrder(
        order_no=order_no, product_name=product_name or ('QA产品%s' % order_no),
        quantity=quantity, due_date=due, priority=priority, status='pending',
        plan_start_date=start, plan_end_date=end, plan_manual=manual,
        created_by=admin.id,
        related_department_id=department.id if department else None)
    db.session.add(order)
    db.session.commit()
    for index, value in enumerate(hours, 1):
        process = Process(code='QAP-%s-%d' % (order_no, index),
                          name='QA工序%s-%d' % (order_no, index),
                          standard_hours=value)
        db.session.add(process)
        db.session.commit()
        db.session.add(WorkOrderStep(
            work_order_id=order.id, process_id=process.id,
            name=process.name, seq=index))
        db.session.commit()
    db.session.expire_all()
    return order


def _qa_post(client, url, data=(), csrf_from='/production/schedule'):
    """POST 辅助：默认从工作台抓 CSRF；需要保留旧 flash 时改传其他页面。"""
    payload = list(data)
    if csrf_from:
        payload.insert(0, ('csrf_token', get_csrf(client, csrf_from)))
    return client.post(url, data=MultiDict(payload), follow_redirects=True)


def _qa_generate(client, order_ids, start=FRI):
    data = [('start_date', start.isoformat())]
    data.extend(('selected_ids', str(order_id)) for order_id in order_ids)
    return _qa_post(client, '/production/schedule/generate', data)


def _qa_state(client):
    with client.session_transaction() as sess:
        return sess.get('l2_schedule')


def _qa_mutate(client, mutate):
    with client.session_transaction() as sess:
        state = sess['l2_schedule']
        mutate(state)
        sess['l2_schedule'] = state


# ====================================================================
# 一、L1 不被污染（最高优先级）
# ====================================================================

def test_l1_seven_function_semantics_still_intact(app_ctx):
    """L1 口径未变：交期倒排、周末交期保留、软删/空工时忽略、人工标记语义。"""
    process = _qa_process(1, 2.0)
    steps = [_qa_step(1, process), _qa_step(2, process, deleted=True)]
    order = _qa_order(1, steps, quantity=3, due=date(2025, 1, 15), priority='high')

    assert svc.sum_standard_hours(order) == 6.0          # 只算未软删的 2.0 × 3
    assert svc.calculate_plan(SAT, 8.0, capacity=8) == (FRI, SAT)
    assert svc.calculate_plan(None, 8.0, capacity=8) == (None, None)
    assert svc.calculate_plan(FRI, 0, capacity=8) == (None, None)

    assert svc.apply_plan(order) == 'auto'
    assert (order.plan_start_date, order.plan_end_date) == (date(2025, 1, 15), date(2025, 1, 15))
    assert order.plan_manual is False
    assert svc.apply_plan(order, FRI, MON) == 'manual'
    assert order.plan_manual is True
    status = svc.plan_status(order, FRI)
    assert status['manual'] is True and status['priority'] == 'high'


def test_l2_confirm_never_calls_l1_apply_plan(client, monkeypatch):
    """源码 + 行为双重确认：confirm 只调 apply_schedule_plan，不调 L1 apply_plan。"""
    source = inspect.getsource(production_routes.schedule_confirm)
    assert 'apply_plan(' not in source, 'confirm 源码中出现 L1 apply_plan 调用'
    assert 'apply_schedule_plan(' in source

    order = _qa_create_order('QA-NO-L1-APPLY', quantity=5, hours=(2.0,))
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id])

    def _boom(*args, **kwargs):
        pytest.fail('L2 confirm 不应调用 L1 apply_plan')

    monkeypatch.setattr(production_routes, 'apply_plan', _boom)
    _qa_post(client, '/production/schedule/confirm', [])
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (FRI, MON)
    assert order.plan_manual is False


def test_l1_recalculate_still_backward_and_invalidates_l2_batch(client):
    """L1 重新倒排仍按 due_date 倒推；且改动计划日期后 L2 批次变陈旧。"""
    order = _qa_create_order('QA-L1-RECALC', quantity=5, hours=(2.0, 2.0), due=FRI)
    login(client, 'admin', 'admin123')
    _qa_generate(client, [order.id])
    assert _qa_state(client)['batch_id']

    token = get_csrf(client, '/production/orders/%d' % order.id)
    client.post('/production/orders/%d/plan/recalculate' % order.id,
                data={'csrf_token': token}, follow_redirects=True)
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (BACKWARD_MON, FRI)

    page = _qa_post(client, '/production/schedule/confirm', [])
    assert '数据已变化，请重新生成建议'.encode() in page.data
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (BACKWARD_MON, FRI)
    assert _qa_state(client) is None


# ====================================================================
# 二、算法边界独立验证
# ====================================================================

def test_sort_is_total_order_and_permutation_invariant():
    """priority → due_date(空后) → id 全序；输入顺序变换不改变排序结果。"""
    orders = [
        _qa_order(5, due=None, priority='low'),
        _qa_order(7, due=FRI, priority='normal'),
        _qa_order(9, due=TUE, priority='high'),
        _qa_order(3, due=FRI, priority='normal'),
        _qa_order(1, due=MON, priority='low'),
    ]
    expected = [9, 3, 7, 1, 5]
    assert [o.id for o in sorted(orders, key=svc.order_sort_key)] == expected
    assert [o.id for o in sorted(reversed(orders), key=svc.order_sort_key)] == expected
    assert svc.order_sort_key(_qa_order(1, due=None))[1] == (1, date.max)
    assert svc.order_sort_key(_qa_order(1, due=MON))[1] == (0, MON)


def test_step_hours_uses_standard_hours_only_and_skips_invalid():
    """工时只取 standard_hours × 数量；实耗 labor_hours / 软删 / 负工时不参与。"""
    step = _qa_step(1, _qa_process(10, 1.25), labor_hours=999)
    assert svc.step_hours(step, 4) == 5.0
    assert svc.step_hours(step, None) == 1.25
    assert svc.step_hours(_qa_step(2, None), 4) == 0.0
    assert svc.step_hours(_qa_step(3, _qa_process(11, 3, deleted=True)), 4) == 0.0
    assert svc.step_hours(_qa_step(4, _qa_process(12, 3), deleted=True), 4) == 0.0
    assert svc.step_hours(_qa_step(5, _qa_process(13, -1)), 4) == 0.0
    assert svc.step_hours(_qa_step(6, _qa_process(14, 'abc')), 4) == 0.0


def test_capacity_pool_accumulates_across_orders_and_weekend():
    """同一工作日跨工单按小时累加；周五排满后第三个工单顺延周一。"""
    orders = [
        _qa_order(1, [_qa_step(1, _qa_process(1, 3.0))], due=MON),
        _qa_order(2, [_qa_step(2, _qa_process(2, 5.0))], due=MON),
        _qa_order(3, [_qa_step(3, _qa_process(3, 4.0))], due=TUE),
    ]
    result = svc.build_suggestion(orders, FRI, capacity=8)
    assert [row['suggest_start'] for row in result['order_rows']] == [FRI, FRI, MON]
    assert result['overload_days'] == []


def test_single_long_step_spans_four_workdays_without_false_overload():
    """单工序 26h 跨 FRI/MON/TUE/WED 四天续排，自动排程不误标超载。"""
    order = _qa_order(1, [_qa_step(1, _qa_process(1, 26.0))])
    row = svc.build_suggestion([order], FRI, capacity=8)['order_rows'][0]
    step = row['steps'][0]
    assert (step['suggest_start'], step['suggest_end']) == (FRI, WED)
    assert row['planned_hours'] == 26.0
    assert svc.build_suggestion([order], FRI, capacity=8)['overload_days'] == []


def test_pinned_step_into_full_day_marks_overload_and_keeps_following_steps():
    """人工钉住到已排满日：超载日标红、调整生效，后续工序按序顺延。"""
    first = _qa_order(1, [_qa_step(1, _qa_process(1, 8.0))], priority='high', due=TUE)
    second = _qa_order(2, [
        _qa_step(2, _qa_process(2, 8.0), seq=1),
        _qa_step(3, _qa_process(3, 4.0), seq=2),
        _qa_step(4, _qa_process(4, 2.0), seq=3),
    ], priority='normal', due=TUE)

    result = svc.build_suggestion(
        [first, second], FRI, capacity=8, adjustments={'2': FRI.isoformat()})
    assert result['overload_days'] == [FRI]

    pinned, next_step, last_step = result['order_rows'][1]['steps']
    assert pinned['adjusted'] is True and pinned['overloaded'] is True
    assert (pinned['suggest_start'], pinned['suggest_end']) == (FRI, FRI)
    assert next_step['suggest_start'] == MON
    assert last_step['suggest_start'] == MON
    assert result['order_rows'][1]['suggest_end'] == MON


def test_expected_late_matrix_and_weekend_due_kept():
    """超期判定矩阵：完工>交期才判、同日不判、无交期不判、周末交期保留原值。"""
    orders = [
        _qa_order(1, [_qa_step(1, _qa_process(1, 12.0))], due=THU),      # 完工 MON > THU
        _qa_order(2, [_qa_step(2, _qa_process(2, 4.0))], due=TUE),       # 完工 TUE，同日不判
        _qa_order(3, [_qa_step(3, _qa_process(3, 4.0))], due=None),
        _qa_order(4, [_qa_step(4, _qa_process(4, 4.0))], due=SAT),       # 周末交期
    ]
    result = svc.build_suggestion(orders, FRI, capacity=8)
    rows = {row['order_id']: row for row in result['order_rows']}
    assert rows[1]['is_expected_late'] is True
    assert rows[2]['is_expected_late'] is False
    assert rows[3]['is_expected_late'] is False
    assert rows[4]['due_date'] == SAT and rows[4]['is_expected_late'] is True
    assert result['expected_late_orders'] == [1, 4]


def test_build_suggestion_fieldwise_idempotent_and_input_immutable():
    """相同输入逐字段幂等； permutations 与 adjustments 均不改变入参。"""
    orders = [
        _qa_order(2, [_qa_step(2, _qa_process(2, 3.0))], due=MON),
        _qa_order(1, [_qa_step(1, _qa_process(1, 5.0))], due=MON),
    ]
    adjustments = {'2': MON.isoformat()}
    orders_before = deepcopy(orders)
    adjustments_before = dict(adjustments)

    first = svc.build_suggestion(orders, FRI, capacity=8, adjustments=adjustments)
    second = svc.build_suggestion(orders, FRI, capacity=8, adjustments=adjustments)
    permuted = svc.build_suggestion(list(reversed(orders)), FRI,
                                    capacity=8, adjustments=adjustments)
    assert first == second == permuted
    assert orders == orders_before
    assert adjustments == adjustments_before


@pytest.mark.parametrize('capacity', [0, -1, -0.01])
def test_capacity_nonpositive_raises_even_with_empty_orders(capacity):
    """空输入也不吞掉非法产能配置，必须显式抛 ValueError。"""
    with pytest.raises(ValueError, match='DAILY_CAPACITY_HOURS'):
        svc.build_suggestion([], FRI, capacity=capacity)


def test_no_valid_step_row_has_no_fake_date():
    """全无效工时不伪造 1 天工期，只标注未排程。"""
    order = _qa_order(1, [_qa_step(1, _qa_process(1, 0)),
                          _qa_step(2, _qa_process(2, 4), deleted=True)])
    row = svc.build_suggestion([order], FRI, capacity=8)['order_rows'][0]
    assert row['no_plan'] is True
    assert row['suggest_start'] is None and row['suggest_end'] is None
    assert row['planned_hours'] == 0.0 and row['steps'] == []


def test_performance_50_orders_10_steps_under_3_seconds():
    """PRD AC-14：50 工单 × 10 工序生成建议 <3 秒。"""
    orders = []
    for order_id in range(1, 51):
        steps = [_qa_step(order_id * 100 + seq, _qa_process(order_id * 100 + seq, 2.0),
                          seq=seq) for seq in range(1, 11)]
        orders.append(_qa_order(order_id, steps, due=MON))
    started = time.perf_counter()
    result = svc.build_suggestion(orders, FRI, capacity=800)
    elapsed = time.perf_counter() - started
    assert len(result['order_rows']) == 50
    assert elapsed < 3.0, '生成建议耗时 %.3fs，超过 3 秒' % elapsed


# ====================================================================
# 三、回写契约 / 权限 / session 守卫
# ====================================================================

def test_generate_and_adjust_are_read_only(client):
    """生成与调整仅建议态；GET 渲染也不写库。"""
    order = _qa_create_order('QA-READONLY', quantity=5, hours=(2.0,),
                             start=date(2025, 1, 2), end=date(2025, 1, 3))
    before = (order.plan_start_date, order.plan_end_date, order.plan_manual)
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id])
    client.get('/production/schedule')
    step_id = WorkOrderStep.query.filter_by(work_order_id=order.id).first().id
    _qa_post(client, '/production/schedule/adjust',
             [('step_id', str(step_id)), ('target_date', MON.isoformat())])
    client.get('/production/schedule')
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date, order.plan_manual) == before


def test_confirm_writes_forward_dates_and_clears_manual_override(client):
    """确认写正排日期而非 L1 倒排日期；覆盖人工锁定后 plan_manual=False。"""
    order = _qa_create_order('QA-FORWARD', quantity=5, hours=(2.0, 2.0), due=FRI,
                             manual=True, start=date(2025, 1, 2), end=date(2025, 1, 3))
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id])
    page = _qa_post(client, '/production/schedule/confirm', [
        ('override_ids', str(order.id)), ('confirm_override', '1')])
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (FRI, TUE)
    assert (order.plan_start_date, order.plan_end_date) != (BACKWARD_MON, FRI)
    assert order.plan_manual is False
    assert '覆盖 1 单'.encode() in page.data

    log = OperationLog.query.filter_by(action='confirm_schedule').first()
    assert log is not None and '覆盖人工,original_manual=True' in log.summary


def test_repeated_confirm_is_idempotent_with_audit_dedup(client):
    """重复确认不重复写、不重复留痕，并按 batch_id 去重。"""
    order = _qa_create_order('QA-IDEMPOTENT')
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id])
    batch_id = _qa_state(client)['batch_id']
    _qa_post(client, '/production/schedule/confirm', [])
    first_dates = (order.plan_start_date, order.plan_end_date)
    second = _qa_post(client, '/production/schedule/confirm', [])
    assert '建议已确认或已过期，请重新生成'.encode() in second.data
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == first_dates
    logs = OperationLog.query.filter_by(action='confirm_schedule').all()
    assert len(logs) == 1 and batch_id in logs[0].summary


def test_tampered_cross_department_id_blocked_on_confirm(client):
    """确认时篡改批次加入他部门工单 id：数量不符即中止，不写库不留痕。"""
    prod_dept = Department.query.filter_by(name='生产部').first()
    wh_dept = Department.query.filter_by(name='仓储部').first()
    leader_role = Role.query.filter_by(code='leader').first()
    outsider = User(username='qa_leader_wh', employee_no='QA9001', name='QA仓储主管',
                    department_id=wh_dept.id, hire_date=date(2025, 1, 1))
    outsider.set_password('123456')
    outsider.roles.append(leader_role)
    db.session.add(outsider)
    db.session.flush()
    wh_dept.leader_id = outsider.id
    visible = _qa_create_order('QA-SCOPE-VISIBLE', department=wh_dept)
    hidden = _qa_create_order('QA-SCOPE-HIDDEN', department=prod_dept)
    db.session.commit()

    login(client, 'qa_leader_wh', '123456')
    _qa_generate(client, [visible.id])
    _qa_mutate(client, lambda state: state.update(order_ids=[visible.id, hidden.id]))
    page = _qa_post(client, '/production/schedule/confirm', [],
                    csrf_from='/production/orders/new')
    assert '所选工单数量与批次不一致，请重新生成建议'.encode() in page.data
    db.session.expire_all()
    assert visible.plan_start_date is None and hidden.plan_start_date is None
    assert OperationLog.query.filter_by(action='confirm_schedule').count() == 0


def test_hard_order_limit_aborts_before_any_write(client):
    """200 单硬上限：超限中止，不写 session、不留审计。"""
    login(client, 'producer1', '123456')
    page = _qa_post(client, '/production/schedule/generate', [
        ('start_date', FRI.isoformat())] +
        [('selected_ids', str(i)) for i in range(1, 202)])
    assert '单次排程最多支持 200 个工单，请分批'.encode() in page.data
    assert _qa_state(client) is None
    assert OperationLog.query.filter_by(action='confirm_schedule').count() == 0


def test_adjustment_limit_41st_does_not_change_state(client):
    """第 41 条调整被拒，已接受的 40 条保持不变，无半截写入。"""
    order = _qa_create_order('QA-ADJ-LIMIT', hours=[1.0] * 41)
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id])
    steps = WorkOrderStep.query.filter_by(work_order_id=order.id).order_by(
        WorkOrderStep.seq).all()
    token = get_csrf(client, '/production/orders/new')
    for step in steps[:40]:
        client.post('/production/schedule/adjust',
                    data={'csrf_token': token, 'step_id': str(step.id),
                          'target_date': FRI.isoformat()}, follow_redirects=True)
    assert len(_qa_state(client)['adjustments']) == 40

    refused = client.post('/production/schedule/adjust',
                          data={'csrf_token': token, 'step_id': str(steps[40].id),
                                'target_date': FRI.isoformat()}, follow_redirects=True)
    assert '单次最多调整 40 道工序，请分批排程'.encode() in refused.data
    assert len(_qa_state(client)['adjustments']) == 40
    assert str(steps[40].id) not in _qa_state(client)['adjustments']


def test_session_budget_guard_rejects_without_half_write(client):
    """session 超过 3800B 守卫：拒绝写入，原批次参数保持不变。"""
    order = _qa_create_order('QA-BUDGET')
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id])
    huge_ids = random.Random(11).sample(range(100000000, 999999999), 1000)
    _qa_mutate(client, lambda state: state.update(order_ids=huge_ids))

    page = _qa_post(client, '/production/schedule/reset', [],
                    csrf_from='/production/orders/new')
    assert '建议数据过多，浏览器无法保存'.encode() in page.data
    assert '已重置为原始建议'.encode() not in page.data
    # 超大 session 本身已超过浏览器 cookie 上限，测试客户端也会丢弃该 cookie；
    # 因此只断言没有成功动作、没有半截数据库写入。
    db.session.expire_all()
    assert order.plan_start_date is None
    assert OperationLog.query.filter_by(action='confirm_schedule').count() == 0


# ====================================================================
# 四、页面真渲染与完整 HTTP 流程
# ====================================================================

def test_schedule_page_real_dom_and_full_generate_adjust_confirm_flow(client):
    """页面非 500/空白；甘特/交期竖线/超载标红/双标签/CSRF 均在，且流程落库。"""
    order_a = _qa_create_order('QA-E2E-A', quantity=1, hours=(8.0, 8.0),
                               due=FRI, priority='high')
    order_b = _qa_create_order('QA-E2E-B', quantity=1, hours=(8.0, 4.0),
                               due=TUE, priority='normal')
    login(client, 'producer1', '123456')
    _qa_generate(client, [order_a.id, order_b.id])

    step_b1 = WorkOrderStep.query.filter_by(work_order_id=order_b.id, seq=1).first()
    _qa_post(client, '/production/schedule/adjust',
             [('step_id', str(step_b1.id)), ('target_date', FRI.isoformat())])

    page = client.get('/production/schedule')
    assert page.status_code == 200
    html = page.data
    assert len(html) > 3000, '工作台页面疑似空白'
    assert '甘特图'.encode() in html
    for marker in (b'l2-gantt', b'l2-gantt-block', b'l2-gantt-due',
                   b'l2-gantt-overload-head', b'l2-gantt-overload-cell',
                   b'l2-gantt-block--overload'):
        assert marker in html, '关键 DOM 缺失: %s' % marker
    assert html.count(b'name="csrf_token"') >= 4
    assert 'title="L1">已超期'.encode() in html, 'L1 预警标签缺失'
    assert '预计超期'.encode() in html, 'L2 预计超期标签缺失'
    assert '产能超载'.encode() in html, 'L2 产能超载标签缺失'
    assert '已调整'.encode() in html

    _qa_post(client, '/production/schedule/confirm', [])
    db.session.expire_all()
    assert (order_a.plan_start_date, order_a.plan_end_date) == (FRI, MON)
    assert (order_b.plan_start_date, order_b.plan_end_date) == (FRI, TUE)
    assert order_a.plan_manual is False and order_b.plan_manual is False
    log = OperationLog.query.filter_by(action='confirm_schedule').first()
    assert log is not None and '批次=' in log.summary
    assert _qa_state(client) is None


def test_gantt_table_marks_expected_late_order(client):
    """FR-3：预计超期工单在甘特表内也应有 L2「预计超期」标签。"""
    order = _qa_create_order('QA-GANTT-LATE', quantity=1, hours=(12.0,), due=THU)
    login(client, 'producer1', '123456')
    _qa_generate(client, [order.id], start=FRI)
    page = client.get('/production/schedule')
    assert page.status_code == 200
    match = re.search(rb'<table class="table table-bordered table-sm l2-gantt">.*?</table>',
                      page.data, re.S)
    assert match is not None, '未找到甘特表'
    gantt_html = match.group(0).decode('utf-8', 'replace')
    assert '预计超期' in gantt_html, '甘特表中缺少预计超期标签（FR-3）'


# ====================================================================
# 五、国际化 / 文档一致性
# ====================================================================

@pytest.mark.parametrize('lang,static_text,menu_text', [
    ('zh', '甘特图', '产能排程'),
    ('en', 'Gantt Chart', 'Capacity Scheduling'),
    ('ja', 'ガントチャート', '生产能力スケジュール'),
    ('ko', '간트 차트', '생산능력 일정'),
])
def test_i18n_four_languages_static_texts_and_business_data(client, lang,
                                                             static_text, menu_text):
    """四语静态文案与菜单切换正确；工单号/产品名/工序名保持原样。"""
    order_no = 'QA-I18N-%s' % lang
    order = _qa_create_order(order_no, quantity=2, hours=(1.0,))
    login(client, 'admin', 'admin123')
    _qa_generate(client, [order.id], start=FRI)
    page = client.get('/production/schedule?lang=%s' % lang)
    assert page.status_code == 200
    assert static_text.encode() in page.data
    assert menu_text.encode() in page.data
    assert order_no.encode() in page.data
    assert ('QA产品%s' % order_no).encode() in page.data
    assert ('QA工序%s-1' % order_no).encode() in page.data
    assert translate('产能排程', lang) == menu_text


def test_docs_and_migration_head_unchanged_and_readme_already_synced():
    """文档存在且口径一致；L2 无新增迁移，head 已由班次功能推进到 d5e6f7a8b9c0。"""
    root = Path(__file__).resolve().parents[1]
    prd = (root / 'docs/PRD-L2-Scheduling.md').read_text(encoding='utf-8')
    arch = (root / 'docs/ARCHITECTURE-L2-Scheduling.md').read_text(encoding='utf-8')
    assert '有限产能排程' in prd and '有限产能排程' in arch
    assert 'c4d5e6f7a8b9' in prd and 'c4d5e6f7a8b9' in arch
    assert 'apply_schedule_plan' in arch and '不新增' in arch

    revisions = []
    for path in (root / 'migrations/versions').glob('*.py'):
        content = path.read_text(encoding='utf-8')
        found = re.search(r"^revision\s*=\s*'([^']+)'", content, re.M)
        if found:
            revisions.append(found.group(1))
        if "down_revision = 'c4d5e6f7a8b9'" in content:
            assert 'shift' in path.name.lower(), (
                '以 L2 head 为 down 的迁移只能是班次功能: %s' % path.name)
    assert 'c4d5e6f7a8b9' in revisions
    assert 'd5e6f7a8b9c0' in revisions

    # README 当前已含 L2 章节与 764 项说明；QA 不修改 README，交由主理人处理。
    readme = (root / 'README.md').read_text(encoding='utf-8')
    assert 'L2 有限产能排程' in readme
