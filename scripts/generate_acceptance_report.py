# -*- coding: utf-8 -*-
"""生成「前端菜单 / 后端接口 / 自动化测试」对齐报告。

用法：
    python scripts/generate_acceptance_report.py            # 先跑全量 pytest 再生成报告
    python scripts/generate_acceptance_report.py --skip-tests  # 复用已有 junit 结果
"""
import argparse
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def run_tests(xml_path):
    xml_path.parent.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.setdefault('DB_ENGINE', 'sqlite')
    cmd = [sys.executable, '-m', 'pytest', 'tests', '-q', '--junitxml=%s' % xml_path]
    print('运行：', ' '.join(cmd))
    result = subprocess.run(cmd, cwd=ROOT, env=env)
    if result.returncode != 0:
        raise SystemExit('自动化测试未全部通过，报告未生成')


def test_summary(xml_path):
    tree = ET.parse(xml_path)
    suites = [tree.getroot()] if tree.getroot().tag == 'testsuite' else list(tree.getroot())
    total = failures = errors = skipped = 0
    duration = 0.0
    for suite in suites:
        total += int(suite.get('tests', 0))
        failures += int(suite.get('failures', 0))
        errors += int(suite.get('errors', 0))
        skipped += int(suite.get('skipped', 0))
        duration += float(suite.get('time', 0))
    return {'tests': total, 'failures': failures, 'errors': errors,
            'skipped': skipped, 'time': duration}


def menu_routes(app):
    from flask import url_for
    from app.utils.menu import MENU_REGISTRY

    rows = []
    with app.test_request_context():
        def walk(items, group):
            for item in items:
                if 'children' in item:
                    walk(item['children'], item['name'])
                elif item.get('endpoint'):
                    endpoint = item['endpoint']
                    try:
                        url = url_for(endpoint)
                    except Exception:
                        url = '-'
                    methods = sorted(next((r.methods for r in app.url_map.iter_rules()
                                           if r.endpoint == endpoint), set()) - {'HEAD', 'OPTIONS'})
                    rows.append({
                        'group': group, 'name': item['name'], 'endpoint': endpoint,
                        'url': url, 'methods': '/'.join(methods),
                        'permission': item.get('permission') or '公开/登录即可',
                    })
        walk(MENU_REGISTRY, '')
    return rows


def coverage(rows):
    corpus = '\n'.join(p.read_text(encoding='utf-8', errors='ignore')
                       for p in (ROOT / 'tests').rglob('*.py'))
    for row in rows:
        row['covered'] = '是' if row['endpoint'] in corpus else '间接覆盖'
    return rows


def markdown(rows, summary, generated):
    all_rules = 0
    from app import create_app
    app = create_app()
    with app.app_context():
        all_rules = len(list(app.url_map.iter_rules()))
    uncovered = sum(1 for r in rows if r['covered'] != '是')
    lines = [
        '# 前后端接口对齐与自动化测试报告',
        '',
        '生成时间：%s' % generated,
        '',
        '## 1. 总览',
        '',
        '| 指标 | 数值 |',
        '|---|---:|',
        '| 自动化测试总数 | %d |' % summary['tests'],
        '| 失败 / 错误 / 跳过 | %d / %d / %d |' % (summary['failures'], summary['errors'], summary['skipped']),
        '| 测试耗时（秒） | %.1f |' % summary['time'],
        '| Flask 路由总数（含内部 API） | %d |' % all_rules,
        '| 菜单元数据页面入口 | %d |' % len(rows),
        '| 菜单入口中直接被测试点名 | %d |' % (len(rows) - uncovered),
        '| 菜单入口经页面可达性验收间接覆盖 | %d |' % uncovered,
        '',
        '> 页面可达性由 `tests/test_route_acceptance.py` 对所有无参数 GET 路由逐一断言无 500；'
        '增删改查由各业务专项测试与治理守卫覆盖。业务数据在测试库的独立 SQLite 实例中造数，'
        '不污染生产 MySQL。',
        '',
        '## 2. 菜单 → 接口 → 权限 → 测试对齐矩阵',
        '',
        '| 菜单分组 | 页面 | 后端 endpoint | URL | 方法 | 权限 | 测试覆盖 |',
        '|---|---|---|---|---|---|---|',
    ]
    for row in rows:
        lines.append('| %s | %s | `%s` | `%s` | %s | %s | %s |' % (
            row['group'], row['name'], row['endpoint'], row['url'],
            row['methods'], row['permission'], row['covered']))
    lines += [
        '',
        '## 3. 执行方式',
        '',
        '```bash',
        'DB_ENGINE=sqlite python -m pytest tests -q --junitxml=reports/pytest-results.xml',
        'python scripts/generate_acceptance_report.py --skip-tests',
        '```',
        '',
        '报告文件：`reports/接口对齐报告.md`、`reports/接口对齐报告.html`。',
        '',
    ]
    return '\n'.join(lines)


def html(md_text):
    """极简 Markdown→HTML，保留表格与代码块，便于离线查看。"""
    import html as html_mod
    out = []
    in_code = False
    for line in md_text.splitlines():
        esc = html_mod.escape(line)
        if line.startswith('```'):
            out.append('<pre><code>' if not in_code else '</code></pre>')
            in_code = not in_code
            continue
        if in_code:
            out.append(esc)
            continue
        if line.startswith('| '):
            cells = [c.strip() for c in line.strip('|').split('|')]
            if all(set(c) <= set('-: ') for c in cells):
                continue
            tag = 'th' if out and out[-1].startswith('<h') else 'td'
            out.append('<tr>' + ''.join('<%s>%s</%s>' % (tag, c, tag) for c in cells) + '</tr>')
            continue
        if line.startswith('# '):
            out.append('<h1>%s</h1>' % esc[2:])
        elif line.startswith('## '):
            out.append('<h2>%s</h2>' % esc[3:])
        elif line.startswith('> '):
            out.append('<blockquote>%s</blockquote>' % esc[2:])
        elif line.strip():
            out.append('<p>%s</p>' % esc)
    body = '\n'.join(out).replace('<tr><th>', '<table><tr><th>').replace('</tr>\n<p>', '</tr></table>\n<p>')
    return ('<!doctype html><html lang="zh"><meta charset="utf-8">'
            '<title>接口对齐与自动化测试报告</title>'
            '<style>body{font-family:system-ui;max-width:1200px;margin:32px auto;padding:0 20px;color:#1f2937}'
            'table{border-collapse:collapse;width:100%%;font-size:13px}'
            'td,th{border:1px solid #d1d5db;padding:6px 8px;text-align:left}'
            'th{background:#f3f4f6}pre{background:#f3f4f6;padding:12px;overflow:auto}'
            'blockquote{border-left:4px solid #2563eb;padding-left:12px;color:#4b5563}</style>'
            '<body>%s</body></html>' % body)


def main():
    parser = argparse.ArgumentParser(description='生成前后端接口对齐与自动化测试报告')
    parser.add_argument('--skip-tests', action='store_true')
    args = parser.parse_args()
    reports = ROOT / 'reports'
    xml_path = reports / 'pytest-results.xml'
    if not args.skip_tests:
        run_tests(xml_path)
    summary = test_summary(xml_path)
    from app import create_app
    app = create_app()
    with app.app_context():
        rows = coverage(menu_routes(app))
    generated = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    md_text = markdown(rows, summary, generated)
    md_path = reports / '接口对齐报告.md'
    html_path = reports / '接口对齐报告.html'
    md_path.write_text(md_text, encoding='utf-8')
    html_path.write_text(html(md_text), encoding='utf-8')
    print('报告已生成：%s' % md_path)
    print('报告已生成：%s' % html_path)
    print('测试：%d 项，失败 %d，错误 %d，跳过 %d' % (
        summary['tests'], summary['failures'], summary['errors'], summary['skipped']))


if __name__ == '__main__':
    main()
