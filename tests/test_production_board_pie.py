# -*- coding: utf-8 -*-
"""进度看板双图表（左条形图 + 右饼图）独立验证。

断言按需求口径独立设计：占比 = 该状态数量 / 工单总数，0.1% 精度最大余数法，
图例合计恒 100.0%；0 单状态不画扇区但保留图例；总数 0 显示空提示不画饼。
"""
import re
from pathlib import Path

from conftest import login

from app import db
from app.models import WorkOrder
from app.routes.production import build_board_pie

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATUSES = ('pending', 'in_progress', 'completed', 'accepted')
LABELS = {'pending': '待开始', 'in_progress': '进行中',
          'completed': '已完成', 'accepted': '已验收'}
# 颜色变量按需求约定独立列出（secondary/primary/success/dark），不引用实现常量
COLOR_VARS = ('--board-pie-secondary', '--board-pie-primary',
              '--board-pie-success', '--board-pie-dark')
EMPTY_HINT = '暂无工单，有数据后自动展示状态占比'


def _chart_rows(distribution):
    """构造 build_board_pie 的输入行：distribution 为 {status: count}。"""
    return [{'status': status, 'label': LABELS[status], 'count': distribution[status]}
            for status in STATUSES]


def _reset_orders():
    """软删所有现有工单，使看板统计从 0 起算（排除种子工单干扰精确分布）。"""
    for order in WorkOrder.query.all():
        order.is_deleted = True
    db.session.commit()


def _make_orders(distribution):
    """按 {status: count} 精确创建工单（单号唯一，跳过软删行）。"""
    seq = 0
    for status in STATUSES:
        for _ in range(distribution[status]):
            seq += 1
            db.session.add(WorkOrder(
                order_no='WO20260101%03d' % seq,
                product_name='看板饼图测试产品', quantity=1,
                created_by=1, status=status))
    db.session.commit()


def _legend_items(html):
    """从看板 HTML 提取图例，返回 [(status, count_text, percent_text)]。"""
    result = []
    for item in re.findall(
            r'<li class="board-pie-legend-item">(.*?)</li>', html, re.S):
        status = re.search(r'board-pie-dot--(\w+)', item).group(1)
        count = re.search(r'board-pie-legend-count">(.*?)<', item).group(1).strip()
        percent = re.search(r'board-pie-legend-percent">(.*?)<', item).group(1).strip()
        result.append((status, count, percent))
    return result


class TestBuildBoardPieUnit:
    """纯函数单元测试：占比分配、渐变区间、空数据（不依赖 DB）。"""

    def test_exact_distribution_percent_and_gradient(self):
        """pending=2/in_progress=5/completed=2/accepted=1 共 10 单，整除分布。"""
        # Arrange
        distribution = {'pending': 2, 'in_progress': 5,
                        'completed': 2, 'accepted': 1}
        # Act
        slices, gradient = build_board_pie(_chart_rows(distribution), 10)
        # Assert
        assert [s['count'] for s in slices] == [2, 5, 2, 1]
        assert [s['percent'] for s in slices] == ['20.0', '50.0', '20.0', '10.0']
        assert round(sum(float(s['percent']) for s in slices), 1) == 100.0
        assert gradient.startswith('conic-gradient(')
        assert 'var(--board-pie-secondary) 0.0% 20.0%' in gradient
        assert 'var(--board-pie-primary) 20.0% 70.0%' in gradient
        assert 'var(--board-pie-success) 70.0% 90.0%' in gradient
        assert 'var(--board-pie-dark) 90.0% 100.0%' in gradient

    def test_largest_remainder_and_zero_count_slice(self):
        """三状态各 1 单（共 3）：余数给首项→33.4/33.3/33.3；0 单状态保留图例不画扇区。"""
        # Arrange
        distribution = {'pending': 1, 'in_progress': 1,
                        'completed': 1, 'accepted': 0}
        # Act
        slices, gradient = build_board_pie(_chart_rows(distribution), 3)
        # Assert
        assert [s['percent'] for s in slices] == ['33.4', '33.3', '33.3', '0.0']
        assert round(sum(float(s['percent']) for s in slices), 1) == 100.0
        # 0 单状态图例行仍在
        assert len(slices) == 4
        assert slices[3]['status'] == 'accepted'
        assert slices[3]['count'] == 0
        assert slices[3]['percent'] == '0.0'
        # 0 单状态不占区间：其颜色不出现在渐变中，前三扇区连续到 100.0%
        assert 'var(--board-pie-dark)' not in gradient
        assert 'var(--board-pie-secondary) 0.0% 33.4%' in gradient
        assert 'var(--board-pie-primary) 33.4% 66.7%' in gradient
        assert 'var(--board-pie-success) 66.7% 100.0%' in gradient
        assert gradient.endswith('100.0%)')

    def test_zero_total_returns_no_gradient(self):
        """总数 0：无切片、无渐变，由模板显示空提示。"""
        assert build_board_pie(_chart_rows({s: 0 for s in STATUSES}), 0) == ([], '')


class TestBoardPagePie:
    """端到端：看板页面渲染的图例/渐变/空态与左侧条形图回归。"""

    def test_legend_and_bar_chart_match_orders(self, client):
        login(client, 'admin', 'admin123')
        _reset_orders()
        distribution = {'pending': 2, 'in_progress': 5,
                        'completed': 2, 'accepted': 1}
        _make_orders(distribution)

        html = client.get('/production/board').get_data(as_text=True)

        # 饼图图例：4 项齐全，数量/占比与构造分布一致
        legend = _legend_items(html)
        assert len(legend) == 4
        percent_map = {status: percent for status, _, percent in legend}
        for status, count_text, _ in legend:
            assert count_text == '%d 单' % distribution[status]
        assert percent_map == {'pending': '20.0%', 'in_progress': '50.0%',
                               'completed': '20.0%', 'accepted': '10.0%'}
        assert round(sum(float(p.rstrip('%')) for p in percent_map.values()), 1) == 100.0
        # 渐变实际渲染到页面，四状态颜色变量都在
        assert 'conic-gradient(' in html
        for var in COLOR_VARS:
            assert 'var(%s)' % var in html
        # 左侧交期并列柱：无交期的 10 单归入「未设交期」一组，总量守恒
        assert 'data-due="未设置交期的工单" data-total="10"' in html
        assert '交期工单分布' in html
        assert '横轴为交期，纵轴为工单数量' in html
        assert '共 10 单' in html

    def test_empty_state_when_no_orders(self, client):
        login(client, 'admin', 'admin123')
        _reset_orders()

        resp = client.get('/production/board')
        html = resp.get_data(as_text=True)
        assert resp.status_code == 200
        assert EMPTY_HINT in html
        assert '共 0 单' in html
        # 总数 0：不渲染饼图/图例，也没有渐变声明
        assert 'conic-gradient(' not in html
        assert 'board-pie-legend-item' not in html
        assert 'class="board-pie"' not in html

    def test_board_requires_view_permission(self, client):
        """无 production.view 的 staff1 访问看板被 403 拒绝。"""
        login(client, 'staff1', '123456')
        assert client.get('/production/board').status_code == 403


def test_css_defines_pie_styles_and_responsive_stack():
    """响应式 CSS：四色 token、.board-pie-* 样式与 <576px 纵向堆叠规则存在。"""
    css = (PROJECT_ROOT / 'app/static/app.css').read_text(encoding='utf-8')
    for token in COLOR_VARS:
        assert token in css, '缺少饼图颜色 token: %s' % token
    for cls in ('.board-pie-layout', '.board-pie', '.board-pie-legend',
                '.board-pie-dot', '.board-pie-empty'):
        assert cls in css, '缺少饼图样式: %s' % cls
    assert '@media (max-width: 575.98px)' in css
    stack_block = css.split('@media (max-width: 575.98px)')[1].split('@media')[0]
    assert 'flex-direction: column' in stack_block, '窄屏应纵向堆叠饼图与图例'


def test_css_defines_side_by_side_bar_styles():
    """左栏并列柱样式存在，旧的堆叠柱样式已移除。"""
    css = (PROJECT_ROOT / 'app/static/app.css').read_text(encoding='utf-8')
    for cls in ('.board-column-bars', '.board-column-bar', '.board-column-bar--empty'):
        assert cls in css, '缺少并列柱样式: %s' % cls
    assert '.board-column-stack' not in css, '堆叠柱样式应移除'
    assert '.board-column-seg' not in css, '堆叠段样式应移除'
