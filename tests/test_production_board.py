# -*- coding: utf-8 -*-
"""生产看板回归：状态统计条形图 + 右侧饼图 + 工单备注展示。"""
import os
import re

import pytest
from conftest import login
from sqlalchemy import text

from app import db
from app.models import WorkOrder
from app.routes.production import (BOARD_BAR_CLASSES, BOARD_PIE_COLOR_VARS,
                                   build_board_pie)

STATUSES = ('pending', 'in_progress', 'completed', 'accepted')
STATUS_LABELS = {'pending': '待开始', 'in_progress': '进行中',
                 'completed': '已完成', 'accepted': '已验收'}


def _make_order(status, remark, due_date=None, priority='normal'):
    n = WorkOrder.query.count() + 1
    o = WorkOrder(order_no='WO20251122%03d' % n, product_name='看板测试产品',
                  quantity=1, created_by=1, status=status, remark=remark,
                  due_date=due_date, priority=priority)
    db.session.add(o)
    db.session.commit()
    return o


def test_board_chart_counts_match_visible_orders(client):
    """左栏按交期分组的并列柱：各组工单数与看板可见工单一致。"""
    from datetime import date
    login(client, 'admin', 'admin123')
    _make_order('pending', '待开始备注', date(2026, 12, 1))
    _make_order('in_progress', '进行中备注：关注物料齐套', date(2026, 12, 1))

    html = client.get('/production/board').get_data(as_text=True)

    # 交期 12-01 一个分组，含 2 单（两状态各 1 根并列小柱）
    assert 'data-due="2026-12-01" data-total="2"' in html
    assert 'data-status="pending" data-count="1"' in html
    assert 'data-status="in_progress" data-count="1"' in html
    # 顶部是按交期的并列柱状图，纵轴为数量，含图例
    assert '交期工单分布' in html
    assert '横轴为交期，纵轴为工单数量' in html
    assert 'board-column-plot' in html
    assert 'board-column-legend' in html
    # 备注直接显示在对应卡片上，短文本无需截断
    assert '备注：进行中备注：关注物料齐套' in html


def test_board_due_chart_uses_side_by_side_bars(client):
    """左栏不再堆叠：每个交期分组固定四根并列小柱，0 单状态保留空位。"""
    from datetime import date
    login(client, 'admin', 'admin123')
    _make_order('pending', '并列柱测试', date(2026, 12, 2))

    html = client.get('/production/board').get_data(as_text=True)

    assert 'board-column-bars' in html
    assert 'board-column-bar ' in html
    assert 'board-column-stack' not in html
    assert '同一交期内四状态并列显示' in html
    assert '单状态最大' in html
    for status in STATUSES:
        assert 'data-status="%s" data-count="' % status in html


def test_board_due_yaxis_ticks_ascend_from_bottom(client):
    """纵轴刻度从上到下递降，视觉上自下而上由 0 递增，与柱体高度方向一致。"""
    login(client, 'admin', 'admin123')

    html = client.get('/production/board').get_data(as_text=True)
    match = re.search(r'<div class="board-column-yaxis">(.*?)</div>', html, re.S)
    assert match, '未找到交期图纵轴刻度'
    ticks = [int(value) for value in re.findall(r'<span>(\d+)</span>', match.group(1))]
    assert ticks, '纵轴刻度不应为空'
    assert ticks == sorted(ticks, reverse=True), '纵轴刻度应从顶部最大值向下递减到底部 0'
    assert ticks[-1] == 0, '纵轴底部刻度应为 0'


def test_board_priority_badge_has_distinct_colors(client):
    """看板优先级徽章按高/普通/低分色，CSS 定义对应字体颜色。"""
    from pathlib import Path
    login(client, 'admin', 'admin123')
    _make_order('pending', '高优先级测试', priority='high')
    _make_order('pending', '低优先级测试', priority='low')

    html = client.get('/production/board').get_data(as_text=True)
    for level in ('high', 'normal', 'low'):
        assert 'priority-badge--%s' % level in html, '看板缺少 %s 优先级徽章样式' % level

    css = (Path(__file__).resolve().parents[1] / 'app/static/app.css').read_text(encoding='utf-8')
    for cls in ('.priority-badge--high', '.priority-badge--normal', '.priority-badge--low',
                '.priority-text--high', '.priority-text--normal', '.priority-text--low'):
        assert cls in css, '缺少优先级分色样式: %s' % cls
    for token in ('--priority-high', '--priority-normal', '--priority-low'):
        assert token in css, '缺少优先级颜色 token: %s' % token


def test_board_long_remark_truncated_with_full_title(client):
    login(client, 'admin', 'admin123')
    long_remark = '长备注内容需要完整保留' * 6
    _make_order('completed', long_remark)

    html = client.get('/production/board').get_data(as_text=True)
    assert long_remark in html, 'title 属性应保留完整备注'
    assert '…' in html, '卡片上应显示截断省略号'


# ---------------- 右侧饼图（独立验证：渲染 / 占比 / 空态 / 边界 / 同源）----------------

_LEGEND_RE = re.compile(
    r'board-pie-dot--(\w+)".*?'
    r'board-pie-legend-label">([^<]+)</span>.*?'
    r'board-pie-legend-count">(\d+) 单</span>.*?'
    r'board-pie-legend-percent">([\d.]+)%</span>',
    re.DOTALL,
)
_GRADIENT_RE = re.compile(r'var\(--board-pie-[\w-]+\) ([\d.]+)% ([\d.]+)%')


def _legend(html):
    """解析饼图图例，返回 {status: (中文名, 数量, 占比字符串)}。"""
    return {
        status: (label, int(count), percent)
        for status, label, count, percent in _LEGEND_RE.findall(html)
    }


def _stops(html):
    """解析 conic-gradient，返回 [(起点%, 终点%), ...]。"""
    assert 'conic-gradient(' in html, '响应中未找到 conic-gradient'
    return [(float(start), float(end)) for start, end in _GRADIENT_RE.findall(html)]


def _rows(counts):
    """构造 build_board_pie() 入参（status 顺序与看板列一致）。"""
    return [{'status': status, 'label': STATUS_LABELS[status], 'count': count}
            for status, count in zip(STATUSES, counts)]


def test_board_pie_renders_gradient_legend_and_center_total(client):
    """有数据时右栏绘制环形图、四项图例与中心总工单数。"""
    login(client, 'admin', 'admin123')
    for status in STATUSES:
        _make_order(status, '饼图渲染测试')
    expected_total = WorkOrder.query.count()

    html = client.get('/production/board').get_data(as_text=True)

    assert 'conic-gradient(' in html
    assert re.search(r'board-pie-center">\s*<strong>%d</strong>' % expected_total, html)
    assert '总工单' in html
    legend = _legend(html)
    assert set(legend) == set(STATUSES), '四个状态都应保留图例行'
    for status in STATUSES:
        assert legend[status][0] == STATUS_LABELS[status]


def test_board_pie_percentages_sum_to_100_and_match_counts(client):
    """图例占比合计恒 100.0%，且与各状态实际数量比例一致（最大余数法误差 < 0.1%）。"""
    login(client, 'admin', 'admin123')
    # 造出非整除比例（基数为 pending，合计 6 单，单状态占 1/6）
    for status in ('pending', 'in_progress', 'completed', 'accepted'):
        _make_order(status, '占比校验')
    total = WorkOrder.query.count()
    counts = {status: WorkOrder.query.filter_by(status=status).count()
              for status in STATUSES}

    html = client.get('/production/board').get_data(as_text=True)
    legend = _legend(html)

    percents = []
    for status in STATUSES:
        _, legend_count, percent_text = legend[status]
        assert legend_count == counts[status]
        value = float(percent_text)
        percents.append(value)
        assert abs(value - counts[status] * 100.0 / total) <= 0.1, (
            '%s 占比与数量比例不符' % status)

    assert abs(sum(percents) - 100.0) < 1e-9, '图例占比合计应为 100.0'


def test_board_pie_empty_state_when_no_orders(client):
    """工单总数为 0 时显示友好空提示，不画空饼、不报错、不返回 500。"""
    login(client, 'admin', 'admin123')
    # 软删全部工单（含种子工单），令 base_order_query 结果为空
    db.session.execute(text('UPDATE work_orders SET is_deleted = 1'))
    db.session.commit()
    assert WorkOrder.query.count() == 0

    resp = client.get('/production/board')
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert '暂无工单，有数据后自动展示状态占比' in html
    assert 'conic-gradient(' not in html
    assert 'board-pie-legend-item' not in html
    assert '共 0 单' in html


def test_board_pie_zero_count_status_keeps_legend_but_no_sector(client):
    """数量为 0 的状态保留图例（0 单 / 0.0%），但不生成饼图扇区。"""
    login(client, 'admin', 'admin123')
    # 种子工单为 pending；不创建 accepted，使其成为 0 单状态
    _make_order('completed', '零扇区测试')
    counts = {status: WorkOrder.query.filter_by(status=status).count()
              for status in STATUSES}
    zero_statuses = {status for status in STATUSES if counts[status] == 0}
    assert zero_statuses, '本用例需要至少一个 0 单状态'

    html = client.get('/production/board').get_data(as_text=True)
    legend = _legend(html)
    for status in zero_statuses:
        assert status in legend, '%s 的图例不应被隐藏' % status
        assert legend[status][1] == 0
        assert legend[status][2] == '0.0'

    stops = _stops(html)
    assert len(stops) == sum(1 for status in STATUSES if counts[status] > 0)


def test_board_pie_counts_match_bar_counts(client):
    """饼图与交期并列柱取自同一份 base_order_query 结果，数量逐状态一致。"""
    from datetime import date
    login(client, 'admin', 'admin123')
    for i, status in enumerate(('pending', 'in_progress', 'in_progress', 'completed')):
        _make_order(status, '同源校验', date(2026, 12, 1 + i % 2))

    html = client.get('/production/board').get_data(as_text=True)
    # 并列柱同一状态可能分布在多个交期分组上，按状态累加所有小柱
    bar_counts = {status: 0 for status in STATUSES}
    for status, count in re.findall(r'data-status="(\w+)" data-count="(\d+)"', html):
        bar_counts[status] += int(count)
    legend = _legend(html)
    for status in STATUSES:
        assert legend[status][1] == bar_counts[status], (
            '%s 饼图与交期柱状图数量不一致' % status)


@pytest.mark.parametrize('counts,expected', [
    ([1, 1, 1, 0], ['33.4', '33.3', '33.3', '0.0']),
    ([7, 1, 1, 1], ['70.0', '10.0', '10.0', '10.0']),
    ([1, 0, 0, 0], ['100.0', '0.0', '0.0', '0.0']),
    ([0, 0, 0, 1], ['0.0', '0.0', '0.0', '100.0']),
])
def test_build_board_pie_largest_remainder(counts, expected):
    """最大余数法边界：1/1/1/0、7/1/1/1、单状态、末位状态。"""
    slices, gradient = build_board_pie(_rows(counts), sum(counts))
    assert [item['percent'] for item in slices] == expected
    assert abs(sum(float(item['percent']) for item in slices) - 100.0) < 1e-9
    assert gradient.startswith('conic-gradient(')


def test_build_board_pie_zero_total_no_division():
    """全 0 不触发除零，返回空切片与空渐变交由模板显示空态。"""
    slices, gradient = build_board_pie(_rows([0, 0, 0, 0]), 0)
    assert slices == []
    assert gradient == ''


def test_build_board_pie_gradient_is_contiguous_and_ends_at_100():
    """多组分布下扇区首尾闭合、相邻无缝，合计恒 100.0%。"""
    vectors = [
        [1, 2, 3, 4], [2, 3, 5, 7], [1, 1, 1, 1], [9, 1, 1, 1],
        [10, 10, 10, 10], [1, 1, 1, 2], [13, 7, 5, 3],
        [0, 0, 1, 0], [5, 0, 0, 0],
    ]
    for counts in vectors:
        slices, gradient = build_board_pie(_rows(counts), sum(counts))
        assert abs(sum(float(item['percent']) for item in slices) - 100.0) < 1e-9, counts
        stops = [(float(a), float(b)) for a, b in _GRADIENT_RE.findall(gradient)]
        assert stops[0][0] == 0.0, counts
        assert abs(stops[-1][1] - 100.0) < 1e-9, counts
        for (_, end), (next_start, _) in zip(stops, stops[1:]):
            assert abs(end - next_start) < 1e-9, counts


def test_board_pie_status_tokens_aligned():
    """四状态在配色映射与 CSS token / 图例 class 中完全对齐。"""
    assert set(BOARD_BAR_CLASSES) == set(STATUSES)
    assert set(BOARD_PIE_COLOR_VARS) == set(STATUSES)

    css_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'app.css')
    with open(css_path, encoding='utf-8') as handle:
        css = handle.read()
    for color_var in BOARD_PIE_COLOR_VARS.values():
        assert '%s:' % color_var in css, '%s 未在 app.css 定义' % color_var
    for status in STATUSES:
        assert '.board-pie-dot--%s' % status in css, '%s 图例色块样式缺失' % status
