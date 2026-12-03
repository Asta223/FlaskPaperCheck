# -*- coding: utf-8 -*-
"""L2 有限产能排程专项测试：正排纯函数 / 快照与回写 / Web 路由与权限。

口径来自 docs/PRD-L2-Scheduling.md 与 docs/ARCHITECTURE-L2-Scheduling.md：
- 纯函数零 app context，显式注入 capacity/start_date，注入 fake 对象走 duck typing；
- Web 集成复用 client/login/get_csrf 夹具，覆盖数据权限、幂等、审计、国际化与 CSRF；
- 不新增迁移：额外断言 session 小参数守卫与迁移 head 未变更。
"""
import re
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import MultiDict

from conftest import get_csrf, login

from app import db
from app.models import Department, Process, Role, User, WorkOrder, WorkOrderStep
from app.models.rbac import Permission
from app.models.system import OperationLog
from app.services import scheduling_service as svc
from app.services.i18n_service import translate
from app.utils import time_utils
from app.utils.menu import MENU_REGISTRY
from app.utils.permissions import ALL_PERMISSION_CODES, PERMISSION_REGISTRY
from scripts.seed import BUILTIN_ROLES

FRI = date(2025, 1, 10)    # 周五
SAT = date(2025, 1, 11)
MON = date(2025, 1, 13)    # 周一
TUE = date(2025, 1, 14)


# ====================================================================
# 一、纯函数（零 app context）
# ====================================================================

def _fake_process(process_id, hours, deleted=False):
    return SimpleNamespace(id=process_id, standard_hours=hours, is_deleted=deleted)


def _fake_step(step_id, process, seq=1, deleted=False, name='工序'):
    return SimpleNamespace(id=step_id, process_id=(process.id if process else None),
                           process=process, seq=seq, name=name, is_deleted=deleted,
                           labor_hours=999)


def _fake_order(order_id, steps=None, quantity=1, due=None, priority='normal',
                status='pending', manual=False, start=None, end=None, order_no=None):
    return SimpleNamespace(
        id=order_id, order_no=order_no or ('L2-%03d' % order_id),
        product_name='产品%d' % order_id, quantity=quantity, due_date=due,
        priority=priority, status=status, plan_manual=manual,
        plan_start_date=start, plan_end_date=end, steps=steps or [])


def test_order_sort_key_priority():
    """优先级 high > normal > low；未知值回落 normal。"""
    keys = [svc.order_sort_key(_fake_order(i, priority=p))
            for i, p in enumerate(('low', 'high', 'normal'))]
    assert keys[1][0] < keys[2][0] < keys[0][0]
    assert svc.order_sort_key(_fake_order(9, priority='unknown'))[0] == 1


def test_order_sort_key_due_none_last():
    """交期升序；空交期排最后且不抛 None < date。"""
    orders = [_fake_order(1, due=None), _fake_order(2, due=MON), _fake_order(3, due=FRI)]
    assert [o.id for o in sorted(orders, key=svc.order_sort_key)] == [3, 2, 1]
    assert svc.order_sort_key(_fake_order(1, due=None))[1] == (1, date.max)


def test_order_sort_key_id_tiebreak():
    """完全同键时用 id 决胜，保证全序与幂等。"""
    orders = [_fake_order(3, due=FRI), _fake_order(1, due=FRI), _fake_order(2, due=FRI)]
    assert [o.id for o in sorted(orders, key=svc.order_sort_key)] == [1, 2, 3]


def test_step_hours_valid_and_invalid():
    """standard_hours × quantity；孤立/软删/0/非法工时按 0，实耗不参与。"""
    valid = _fake_step(1, _fake_process(10, 1.5))
    assert svc.step_hours(valid, 3) == 4.5
    assert svc.step_hours(valid, None) == 1.5
    assert svc.step_hours(_fake_step(2, _fake_process(11, 5), deleted=True), 2) == 0.0
    assert svc.step_hours(_fake_step(3, _fake_process(12, 5, deleted=True)), 2) == 0.0
    assert svc.step_hours(_fake_step(4, None), 2) == 0.0
    assert svc.step_hours(_fake_step(5, _fake_process(13, 0)), 2) == 0.0
    assert svc.step_hours(_fake_step(6, _fake_process(14, 'abc')), 2) == 0.0


def test_next_workday_incl():
    """含当日向后锚定：工作日原样返回，周末锚定到下周一。"""
    assert time_utils.next_workday_incl(FRI) == FRI
    assert time_utils.next_workday_incl(SAT) == MON
    assert time_utils.next_workday_incl(date(2025, 1, 12)) == MON


def test_build_suggestion_crosses_weekend():
    """周五排满后顺延到周一；周末起点锚定到周一。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 2.0))], quantity=8)
    result = svc.build_suggestion([order], FRI, capacity=8)
    step = result['order_rows'][0]['steps'][0]
    assert (step['suggest_start'], step['suggest_end']) == (FRI, MON)
    assert time_utils.is_workday(step['suggest_end'])
    again = svc.build_suggestion([order], SAT, capacity=8)
    assert again['start_date'] == MON
    assert again['order_rows'][0]['suggest_start'] == MON


def test_build_suggestion_capacity_accumulation():
    """同日多工序按小时累加，均未超产能且合并到同一天。"""
    orders = [
        _fake_order(1, [_fake_step(1, _fake_process(1, 4.0))], due=MON),
        _fake_order(2, [_fake_step(2, _fake_process(2, 4.0))], due=MON),
    ]
    result = svc.build_suggestion(orders, FRI, capacity=8)
    assert [r['suggest_start'] for r in result['order_rows']] == [FRI, FRI]
    assert result['overload_days'] == []


def test_build_suggestion_rolls_over_capacity():
    """前单占满 8h 后，后单顺延到下一工作日（不超载）。"""
    orders = [
        _fake_order(1, [_fake_step(1, _fake_process(1, 8.0))], due=MON),
        _fake_order(2, [_fake_step(2, _fake_process(2, 4.0))], due=MON),
    ]
    result = svc.build_suggestion(orders, FRI, capacity=8)
    assert [r['suggest_start'] for r in result['order_rows']] == [FRI, MON]
    assert result['overload_days'] == []


def test_build_suggestion_long_step_no_overload():
    """单工序 20h 跨 3 个工作日续排，自动排程不产生超载日。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 20.0))])
    result = svc.build_suggestion([order], FRI, capacity=8)
    step = result['order_rows'][0]['steps'][0]
    assert (step['suggest_start'], step['suggest_end']) == (FRI, TUE)
    assert result['overload_days'] == []


def test_build_suggestion_no_valid_steps():
    """无有效工序工时：标注未排程，不伪造 1 天、不写 dates。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 0))])
    row = svc.build_suggestion([order], FRI, capacity=8)['order_rows'][0]
    assert row['no_plan'] is True
    assert row['suggest_start'] is None and row['suggest_end'] is None
    assert row['planned_hours'] == 0.0
    assert row['steps'] == []


def test_build_suggestion_expected_late():
    """建议完工日晚于交期 → 预计超期。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 8.0))], due=FRI)
    result = svc.build_suggestion([order], MON, capacity=8)
    assert result['order_rows'][0]['suggest_end'] == MON
    assert result['order_rows'][0]['is_expected_late'] is True
    assert result['expected_late_orders'] == [1]


def test_build_suggestion_no_due_is_not_late():
    """无交期照常排程，但不判预计超期。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 4.0))], due=None)
    result = svc.build_suggestion([order], FRI, capacity=8)
    assert result['order_rows'][0]['is_expected_late'] is False
    assert result['expected_late_orders'] == []


def test_build_suggestion_due_on_weekend_keeps_value():
    """交期落周末：竖线保留原值，正排跳过周末并判预计超期。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 4.0))], due=SAT)
    row = svc.build_suggestion([order], MON, capacity=8)['order_rows'][0]
    assert row['due_date'] == SAT
    assert time_utils.is_workday(row['suggest_end'])
    assert row['is_expected_late'] is True


def test_build_suggestion_adjustment_creates_overload():
    """钉住工序到已排满日：整道压入目标日 → 超载日标红且调整生效。"""
    orders = [
        _fake_order(1, [_fake_step(1, _fake_process(1, 8.0))], priority='high', due=TUE),
        _fake_order(2, [_fake_step(2, _fake_process(2, 8.0))], priority='normal', due=TUE),
    ]
    result = svc.build_suggestion(orders, FRI, capacity=8, adjustments={'2': FRI.isoformat()})
    assert result['overload_days'] == [FRI]
    second = result['order_rows'][1]['steps'][0]
    assert second['adjusted'] is True and second['overloaded'] is True
    assert second['suggest_start'] == second['suggest_end'] == FRI


def test_build_suggestion_adjustment_shifts_following_steps():
    """手工钉住前道工序后，同工单后续工序按序顺延。"""
    steps = [_fake_step(1, _fake_process(1, 8.0), seq=1),
             _fake_step(2, _fake_process(2, 4.0), seq=2)]
    order = _fake_order(1, steps)
    result = svc.build_suggestion([order], FRI, capacity=8, adjustments={'1': MON.isoformat()})
    first, second = result['order_rows'][0]['steps']
    assert (first['suggest_start'], first['suggest_end']) == (MON, MON)
    assert second['suggest_start'] == TUE
    assert result['order_rows'][0]['suggest_end'] == TUE


def test_adjustments_are_discarded_on_rebuild():
    """重新生成/重置不传 adjustments → 输出回到原始正排（O-3）。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 4.0))])
    original = svc.build_suggestion([order], FRI, capacity=8)
    adjusted = svc.build_suggestion([order], FRI, capacity=8,
                                    adjustments={'1': MON.isoformat()})
    assert adjusted['order_rows'][0]['suggest_start'] == MON
    rebuilt = svc.build_suggestion([order], FRI, capacity=8)
    assert rebuilt == original


def test_build_suggestion_idempotent():
    """相同输入逐字段一致：排序全序、day_load 从空重建、无隐式 today。"""
    orders = [
        _fake_order(2, [_fake_step(2, _fake_process(2, 3.0))], due=MON),
        _fake_order(1, [_fake_step(1, _fake_process(1, 5.0))], due=MON),
    ]
    assert svc.build_suggestion(orders, FRI, capacity=8) == \
        svc.build_suggestion(orders, FRI, capacity=8)


@pytest.mark.parametrize('capacity', [0, -1, -0.01])
def test_build_suggestion_rejects_nonpositive_capacity(capacity):
    """产能 <=0 显式抛错，不静默按 0 或无限排。"""
    with pytest.raises(ValueError, match='DAILY_CAPACITY_HOURS'):
        svc.build_suggestion([_fake_order(1)], FRI, capacity=capacity)


def test_snapshot_signature_stable_hex():
    """签名稳定且为 sha256 前 16 位十六进制。"""
    order = _fake_order(1, [_fake_step(1, _fake_process(1, 2.0))], quantity=3, due=FRI)
    signature = svc.snapshot_signature([order])
    assert re.fullmatch(r'[0-9a-f]{16}', signature)
    assert svc.snapshot_signature([order]) == signature
    assert svc.snapshot_signature([order]) == svc.snapshot_signature([order])


def test_snapshot_signature_covers_key_fields():
    """计划日期/交期/数量/状态/人工标记/工序工时任一变化签名都变。"""
    def signature(**changes):
        values = dict(quantity=1, due=FRI, status='pending', manual=False,
                      start=FRI, end=FRI, hours=2.0, priority='normal')
        values.update(changes)
        order = _fake_order(
            1, [_fake_step(1, _fake_process(1, values['hours']))],
            quantity=values['quantity'], due=values['due'], status=values['status'],
            manual=values['manual'], start=values['start'], end=values['end'],
            priority=values['priority'])
        return svc.snapshot_signature([order])

    base = signature()
    for change in ({'start': MON}, {'end': MON}, {'due': MON}, {'quantity': 2},
                   {'status': 'completed'}, {'manual': True}, {'hours': 3.0},
                   {'priority': 'high'}):
        assert signature(**change) != base


def test_apply_schedule_plan_writes_dates_and_clears_manual():
    """L2 回写专用入口：写两日期并置 plan_manual=False，不走 L1 倒排。"""
    order = _fake_order(1, manual=True, start=FRI, end=FRI, due=FRI)
    assert svc.apply_schedule_plan(order, MON, TUE) is None
    assert (order.plan_start_date, order.plan_end_date) == (MON, TUE)
    assert order.plan_manual is False


# ====================================================================
# 二、Web 集成（client / login / get_csrf）
# ====================================================================

def _create_order(order_no='L2-WEB-001', quantity=5, due=FRI, hours=(2.0,),
                  priority='normal', status='pending', manual=False,
                  start=None, end=None, department=None):
    """构造带有效工序的工单（工时按工序档案配置，实耗不参与计算）。"""
    admin = User.query.filter_by(username='admin').first()
    order = WorkOrder(order_no=order_no, product_name='L2测试产品', quantity=quantity,
                      due_date=due, priority=priority, status=status,
                      plan_start_date=start, plan_end_date=end, plan_manual=manual,
                      created_by=admin.id,
                      related_department_id=department.id if department else None)
    db.session.add(order)
    db.session.commit()
    for index, value in enumerate(hours, 1):
        process = Process(code='L2P%d' % index, name='L2工序%d' % index,
                          standard_hours=value)
        db.session.add(process)
        db.session.commit()
        db.session.add(WorkOrderStep(work_order_id=order.id, process_id=process.id,
                                     name=process.name, seq=index))
        db.session.commit()
    db.session.expire_all()
    return order


def _post(client, url, data, csrf=True):
    """POST 辅助：CSRF 从工作台页面抓取；列表形式支持重复 selected_ids。"""
    db.session.expire_all()
    payload = list(data)
    if csrf:
        payload.insert(0, ('csrf_token', get_csrf(client, '/production/schedule')))
    return client.post(url, data=MultiDict(payload), follow_redirects=True)


def _generate(client, order_ids, start=FRI):
    data = [('start_date', start.isoformat())]
    data.extend(('selected_ids', str(order_id)) for order_id in order_ids)
    return _post(client, '/production/schedule/generate', data)


def _state(client):
    with client.session_transaction() as sess:
        return sess.get('l2_schedule')


def _mutate_state(client, mutate):
    with client.session_transaction() as sess:
        state = sess['l2_schedule']
        mutate(state)
        sess['l2_schedule'] = state


def test_schedule_permission_denied_for_staff(client):
    """staff1 无 production.schedule：查看/生成/回写全部 403。"""
    order = _create_order('L2-PERM-403')
    login(client, 'staff1', '123456')
    assert client.get('/production/schedule').status_code == 403
    token = get_csrf(client, '/attendance/clock')
    assert client.post('/production/schedule/generate',
                       data={'csrf_token': token}).status_code == 403
    assert client.post('/production/schedule/confirm',
                       data={'csrf_token': token}).status_code == 403
    db.session.expire_all()
    assert order.plan_start_date is None


@pytest.mark.parametrize('username,password', [('admin', 'admin123'), ('producer1', '123456')])
def test_schedule_open_for_superadmin_and_planner(client, username, password):
    """superadmin 与 producer 均可打开工作台（seed 已同步权限）。"""
    login(client, username, password)
    resp = client.get('/production/schedule')
    assert resp.status_code == 200
    assert '产能排程'.encode() in resp.data


def test_generate_respects_data_scope(client):
    """跨部门工单不可选、不可生成，数量不符即中止且不落 session。"""
    prod_dept = Department.query.filter_by(name='生产部').first()
    wh_dept = Department.query.filter_by(name='仓储部').first()
    leader_role = Role.query.filter_by(code='leader').first()
    outsider = User(username='leader_wh_l2', employee_no='EMP9922', name='仓储主管L2',
                    department_id=wh_dept.id, hire_date=time_utils.today())
    outsider.set_password('123456')
    outsider.roles.append(leader_role)
    db.session.add(outsider)
    db.session.flush()
    wh_dept.leader_id = outsider.id
    order = _create_order('L2-SCOPE-404', department=prod_dept)
    db.session.commit()

    login(client, 'leader_wh_l2', '123456')
    resp = client.get('/production/schedule')
    assert resp.status_code == 200
    assert order.order_no.encode() not in resp.data
    page = _generate(client, [order.id])
    assert _state(client) is None
    assert '所选工单不存在、已完结或超出数据权限，请重新选择'.encode() in page.data


def test_generate_is_read_only(client):
    """生成建议只读：不改工单任何计划字段，仅把小参数写入 session。"""
    order = _create_order('L2-READONLY', start=date(2025, 1, 2), end=date(2025, 1, 3))
    before = (order.plan_start_date, order.plan_end_date, order.plan_manual)
    login(client, 'producer1', '123456')
    resp = _generate(client, [order.id])
    assert resp.status_code == 200
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date, order.plan_manual) == before
    state = _state(client)
    assert state and state['start_date'] == FRI.isoformat()
    assert set(state) == {'batch_id', 'start_date', 'order_ids', 'adjustments',
                          'generated_at', 'snapshot_sig', 'override_manual_ids', 'shift_id'}


def test_confirm_writes_dates_and_clears_manual(client):
    """确认回写：写入正排建议起止日（非倒排交期），plan_manual=False。"""
    order = _create_order('L2-CONFIRM', quantity=5, hours=(2.0,), due=FRI)
    login(client, 'producer1', '123456')
    _generate(client, [order.id], start=FRI)
    _post(client, '/production/schedule/confirm', [])
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (FRI, MON)
    assert order.plan_manual is False
    assert _state(client) is None


def test_manual_locked_order_skipped_by_default(client):
    """plan_manual=True 默认跳过：日期不变、标注人工锁定。"""
    order = _create_order('L2-MANUAL', manual=True, start=date(2025, 1, 2),
                          end=date(2025, 1, 3))
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    page = _post(client, '/production/schedule/confirm', [])
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (date(2025, 1, 2), date(2025, 1, 3))
    assert order.plan_manual is True
    assert '跳过 1 单（人工锁定）'.encode() in page.data


def test_override_manual_requires_second_confirmation(client):
    """覆盖人工锁定需勾选二次确认，且审计记 original_manual=True。"""
    order = _create_order('L2-OVERRIDE', manual=True, start=date(2025, 1, 2),
                          end=date(2025, 1, 3))
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    denied = _post(client, '/production/schedule/confirm',
                   [('override_ids', str(order.id))])
    assert '覆盖人工锁定需勾选二次确认'.encode() in denied.data
    db.session.expire_all()
    assert order.plan_start_date == date(2025, 1, 2)

    _generate(client, [order.id])
    done = _post(client, '/production/schedule/confirm', [
        ('override_ids', str(order.id)), ('confirm_override', '1')])
    db.session.expire_all()
    assert (order.plan_start_date, order.plan_end_date) == (FRI, MON)
    assert order.plan_manual is False
    assert '覆盖 1 单'.encode() in done.data
    log = OperationLog.query.filter_by(action='confirm_schedule').first()
    assert log is not None and 'original_manual=True' in log.summary


def test_stale_signature_blocks_confirm(client):
    """建议生成后工单被改动：签名失配即中止并提示重新生成，不写库。"""
    order = _create_order('L2-STALE')
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    order.quantity = 99
    db.session.commit()
    db.session.expire_all()
    page = _post(client, '/production/schedule/confirm', [])
    assert '数据已变化，请重新生成建议'.encode() in page.data
    assert _state(client) is None
    db.session.expire_all()
    assert order.plan_start_date is None


def test_repeated_confirm_is_idempotent(client):
    """重复确认无 batch 可写，也不重复留审计。"""
    order = _create_order('L2-IDEMPOTENT')
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    _post(client, '/production/schedule/confirm', [])
    assert OperationLog.query.filter_by(action='confirm_schedule').count() == 1
    second = _post(client, '/production/schedule/confirm', [])
    assert '建议已确认或已过期，请重新生成'.encode() in second.data
    assert OperationLog.query.filter_by(action='confirm_schedule').count() == 1


def test_expired_batch_rejected(client):
    """超过 30 分钟的建议过期，确认被拦截并清 session。"""
    order = _create_order('L2-EXPIRED')
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    _mutate_state(client, lambda state: state.update(generated_at=time.time() - 1801))
    # 从新单页取 token：避免工作台 GET 先消费掉「建议已过期」这条 flash
    db.session.expire_all()
    token = get_csrf(client, '/production/orders/new')
    page = client.post('/production/schedule/confirm', data={'csrf_token': token},
                       follow_redirects=True)
    assert '建议已过期，请重新生成'.encode() in page.data
    assert _state(client) is None
    db.session.expire_all()
    assert order.plan_start_date is None


def test_adjust_and_reset_roundtrip(client):
    """手工调整仅会话内有效：钉住工序重算，重置后回到原始正排。"""
    order = _create_order('L2-ADJUST', hours=(8.0, 4.0))
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    step_id = WorkOrderStep.query.filter_by(work_order_id=order.id, seq=1).first().id
    _post(client, '/production/schedule/adjust',
          [('step_id', str(step_id)), ('target_date', MON.isoformat())])
    state = _state(client)
    assert state['adjustments'] == {str(step_id): MON.isoformat()}
    page = client.get('/production/schedule')
    assert b'2025-01-13' in page.data
    assert '已调整'.encode() in page.data

    page = _post(client, '/production/schedule/reset', [])
    assert _state(client)['adjustments'] == {}
    assert '已重置为原始建议；手工调整仅在本次会话有效'.encode() in page.data
    assert '已调整'.encode() not in page.data


def test_menu_contains_capacity_schedule_in_order(client):
    """菜单在「生产工单」后、「进度看板」前，且 endpoint 受权限过滤。"""
    children = next(item['children'] for item in MENU_REGISTRY if item['name'] == '生产管理')
    names = [child['name'] for child in children]
    assert names.index('产能排程') == names.index('生产工单') + 1
    assert names.index('产能排程') == names.index('进度看板') - 1
    assert children[names.index('产能排程')]['permission'] == 'production.schedule'
    login(client, 'admin', 'admin123')
    assert b'production/schedule' in client.get('/production/schedule').data


def test_audit_records_batch_and_before_after(client):
    """审计含批次号、回写工单数与前后日期摘要，且可用 system.log.view 查看。"""
    order = _create_order('L2-AUDIT', start=date(2025, 1, 2), end=date(2025, 1, 3))
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    batch_id = _state(client)['batch_id']
    _post(client, '/production/schedule/confirm', [])
    log = OperationLog.query.filter_by(module='production', action='confirm_schedule').first()
    assert log is not None
    assert batch_id in log.summary
    assert 'L2排程回写' in log.summary and '→' in log.summary
    login(client, 'admin', 'admin123')
    assert client.get('/system/logs').status_code == 200


def test_i18n_static_texts_and_business_data(client):
    """静态文案四语可译；工单号/产品等业务数据不翻译。"""
    assert translate('产能排程', 'en') == 'Capacity Scheduling'
    assert translate('产能排程', 'ja')
    assert translate('产能排程', 'ko')
    order = _create_order('L2-I18N-001')
    login(client, 'admin', 'admin123')
    zh = client.get('/production/schedule')
    en = client.get('/production/schedule?lang=en')
    assert '产能排程'.encode() in zh.data
    assert b'Capacity Scheduling' in en.data
    assert order.order_no.encode() in en.data
    assert 'L2测试产品'.encode() in en.data


def test_csrf_required_on_all_post_routes(client):
    """全局 CSRFProtect：四个 POST 路由缺 token 均 400。"""
    order = _create_order('L2-CSRF')
    login(client, 'producer1', '123456')
    for url in ('/production/schedule/generate', '/production/schedule/adjust',
                '/production/schedule/reset', '/production/schedule/confirm'):
        assert client.post(url, data={}).status_code == 400
    db.session.expire_all()
    assert order.plan_start_date is None


def test_flash_messages_for_invalid_inputs(client):
    """失败场景 flash 明确原因：空选择、非法日期、越界工序、非工作日/早于起点。"""
    order = _create_order('L2-FLASH')
    login(client, 'producer1', '123456')
    page = _post(client, '/production/schedule/generate', [('start_date', FRI.isoformat())])
    assert '请至少选择一个工单'.encode() in page.data
    page = _post(client, '/production/schedule/generate', [
        ('start_date', 'not-a-date'), ('selected_ids', str(order.id))])
    assert '起点日格式无效，请使用 YYYY-MM-DD'.encode() in page.data

    _generate(client, [order.id])
    step_id = WorkOrderStep.query.filter_by(work_order_id=order.id).first().id
    page = _post(client, '/production/schedule/adjust', [
        ('step_id', str(step_id)), ('target_date', SAT.isoformat())])
    assert '工序日期必须是工作日'.encode() in page.data
    page = _post(client, '/production/schedule/adjust', [
        ('step_id', '999999'), ('target_date', MON.isoformat())])
    assert '工序不存在、已失效或不属于当前排程批次'.encode() in page.data
    page = _post(client, '/production/schedule/adjust', [
        ('step_id', str(step_id)), ('target_date', (FRI - timedelta(days=7)).isoformat())])
    assert '目标日期不能早于排程起点'.encode() in page.data


def test_adjustment_max_and_session_budget(client):
    """调整条数与 session 字节上限守卫：超限中止且提示分批。"""
    order = _create_order('L2-LIMIT', hours=[1.0] * 41)
    login(client, 'producer1', '123456')
    _generate(client, [order.id])
    steps = WorkOrderStep.query.filter_by(work_order_id=order.id).order_by(
        WorkOrderStep.seq).all()
    for step in steps[:40]:
        _post(client, '/production/schedule/adjust', [
            ('step_id', str(step.id)), ('target_date', FRI.isoformat())])
    assert len(_state(client)['adjustments']) == 40
    page = _post(client, '/production/schedule/adjust', [
        ('step_id', str(steps[40].id)), ('target_date', FRI.isoformat())])
    assert '单次最多调整 40 道工序，请分批排程'.encode() in page.data

    # itsdangerous 会压缩连续数字，改用离散 ID 才能真实逼近 4KB cookie 上限
    import random
    huge_ids = random.Random(7).sample(range(100000000, 999999999), 1000)
    # 直接从新单页取 token：避免工作台 GET 因批次被篡改先清掉 session
    _mutate_state(client, lambda state: state.update(order_ids=huge_ids))
    db.session.expire_all()
    token = get_csrf(client, '/production/orders/new')
    page = client.post('/production/schedule/reset', data={'csrf_token': token},
                       follow_redirects=True)
    assert '建议数据过多，浏览器无法保存'.encode() in page.data


# ====================================================================
# 三、权限 / 种子 / 迁移一致性
# ====================================================================

def test_permission_registry_and_builtin_roles():
    """production.schedule 注册在生产管理；superadmin 全集含该权限。"""
    assert PERMISSION_REGISTRY['生产管理']['production.schedule'] == '生产排程'
    assert 'production.schedule' in ALL_PERMISSION_CODES
    for code, _name, perm_codes, _remark in BUILTIN_ROLES:
        if code in ('leader', 'producer'):
            assert 'production.schedule' in perm_codes


def test_permission_row_seeded(app_ctx):
    """seed_permissions() 幂等同步权限行，无需新增 Alembic 迁移。"""
    row = Permission.query.filter_by(code='production.schedule').first()
    assert row is not None
    assert row.name == '生产排程' and row.module == '生产管理'
    leader = Role.query.filter_by(code='leader').first()
    producer = Role.query.filter_by(code='producer').first()
    assert row in leader.permissions and row in producer.permissions


def test_no_new_migration_for_l2():
    """L2 排程本身无迁移；以 c4d5e6f7a8b9 为 down 的迁移只能是班次功能（d5e6f7a8b9c0）。"""
    versions = Path(__file__).resolve().parents[1] / 'migrations' / 'versions'
    for path in versions.glob('*.py'):
        content = path.read_text(encoding='utf-8')
        if "down_revision = 'c4d5e6f7a8b9'" in content:
            assert "revision = 'd5e6f7a8b9c0'" in content, (
                'L2 不应新增迁移，出现非班次迁移: %s' % path.name)
