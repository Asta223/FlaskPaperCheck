# -*- coding: utf-8 -*-
"""把项目 Markdown 文档整理为 docx 流水线所需的完整 HTML（organize 模式）。

仅使用标准库：解析标题/表格/列表/代码块/段落，套用合规的 :root 设计变量、
封面 + 目录 + 正文三节结构，输出到 output/<request_id>/stage2/。
"""
import html
import os
import re
import shutil

ROOT = r'E:\个人项目\FlaskPaperCheck'
OUT = os.path.join(ROOT, 'output')

DOCS = [
    ('doc-db-20261203', '数据库设计说明书', '数据库设计说明书.md'),
    ('doc-func-20261203', '功能说明书', '功能说明书.md'),
    ('doc-design-20261203', '功能设计说明书', '功能设计说明书.md'),
    ('doc-req-20261203', '适用范围需求文档', '适用范围需求文档.md'),
    ('doc-delivery-20261203', '项目交付与授权方案', '项目交付与授权方案.md'),
    ('doc-manual-20261203', '用户操作手册', '用户操作手册.md'),
    ('doc-license-20261204', '许可文件签发说明', '许可文件签发说明.md'),
    ('doc-deploy-standalone-20261204', '非源码一体化部署方案', '非源码一体化部署方案.md'),
]

CSS = """
:root {
  --ff-body: "SimSun", "宋体", serif;
  --ff-heading: "SimHei", "黑体", sans-serif;
  --ff-mono: "Consolas", monospace;
  --fs-body: 12pt;
  --fs-h1: 20pt;
  --fs-h2: 16pt;
  --fs-h3: 13pt;
  --fs-cover-title: 28pt;
  --fs-cover-sub: 14pt;
  --color-text: #212121;
  --color-primary: #1F4E79;
  --color-muted: #555555;
  --color-border: #C9D3DD;
  --color-code-bg: #F2F4F7;
  --color-cover-bg: #FFFFFF;
  --fw-bold: 700;
  --indent-body: 2em;
  --spacing-paragraph: 0.6em;
  --spacing-section: 1.4em;
  --margin-page: 2.4cm;
  --page-content-width: 16cm;
  --cell-pad: 5px;
}
@page { margin: var(--margin-page); @bottom-center { content: counter(page); } }
@page cover { @bottom-center { content: none; } }
section[role="cover"] { page: cover; }
body { font-family: var(--ff-body); font-size: var(--fs-body); color: var(--color-text); }
p { font-family: var(--ff-body); font-size: var(--fs-body); color: var(--color-text);
    text-indent: var(--indent-body); margin: var(--spacing-paragraph) 0; line-height: 1.55; }
h1, h2, h3 { font-family: var(--ff-heading); color: var(--color-primary); font-weight: var(--fw-bold);
    margin: var(--spacing-section) 0 var(--spacing-paragraph) 0; }
h1 { font-size: var(--fs-h1); } h2 { font-size: var(--fs-h2); } h3 { font-size: var(--fs-h3); }
table { border-collapse: collapse; width: 100%; margin: var(--spacing-paragraph) 0; }
th, td { border: 1px solid var(--color-border); padding: var(--cell-pad);
         font-family: var(--ff-body); font-size: var(--fs-body); color: var(--color-text);
         text-align: left; vertical-align: top; }
th { font-weight: var(--fw-bold); }
ul, ol { margin: var(--spacing-paragraph) 0; padding-left: var(--indent-body); }
li { font-family: var(--ff-body); font-size: var(--fs-body); color: var(--color-text); line-height: 1.5; }
pre { background: var(--color-code-bg); border: 1px solid var(--color-border);
      padding: var(--cell-pad); font-family: var(--ff-mono); font-size: var(--fs-body);
      white-space: pre-wrap; }
code { font-family: var(--ff-mono); font-size: var(--fs-body); background: var(--color-code-bg); }
blockquote { margin: var(--spacing-paragraph) 0; padding-left: var(--indent-body);
             color: var(--color-muted); }
.toc-list, .toc-list ol, .toc-list ul { list-style: none; }
.cover-title { font-family: var(--ff-heading); font-size: var(--fs-cover-title);
               font-weight: var(--fw-bold); color: var(--color-primary); text-align: center;
               text-indent: 0; margin-top: var(--spacing-section); }
.cover-sub { font-family: var(--ff-body); font-size: var(--fs-cover-sub);
             color: var(--color-muted); text-align: center; text-indent: 0; }
.toc-title { font-family: var(--ff-heading); font-size: var(--fs-h2); color: var(--color-primary);
             text-align: center; text-indent: 0; }
.note { color: var(--color-muted); }
"""


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r'`([^`]+)`', lambda m: '<code>%s</code>' % m.group(1), text)
    text = re.sub(r'\*\*([^*]+)\*\*', lambda m: '<strong>%s</strong>' % m.group(1), text)
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)',
                  lambda m: '<a href="%s">%s</a>' % (m.group(2), m.group(1)), text)
    return text


def is_table_sep(line: str) -> bool:
    return bool(re.match(r'^\s*\|?[\s:\-|]+\|?\s*$', line)) and '-' in line


def parse_md(md: str, title: str = ''):
    lines = md.splitlines()
    out, headings = [], []
    dropped_title = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith('```'):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith('```'):
                buf.append(html.escape(lines[i]))
                i += 1
            i += 1
            out.append('<pre>%s</pre>' % '\n'.join(buf))
            continue
        m = re.match(r'^(#{1,3})\s+(.*)$', stripped)
        if m:
            raw_level = len(m.group(1))
            head_text = m.group(2).strip()
            # 文档标题由封面承载：丢弃与封面同文的第一个 h1，其余标题上移一级
            if not dropped_title and raw_level == 1 and head_text.strip() == title.strip():
                dropped_title = True
                i += 1
                continue
            level = max(1, raw_level - 1)
            anchor = 'section-%d' % (len(headings) + 1)
            # h2 后紧跟 h3 时补一句导语，避免标题连续堆叠
            if level == 3 and out and out[-1].startswith('<h2 '):
                out.append('<p>本节具体要点如下。</p>')
            headings.append((level, head_text, anchor))
            out.append('<h%d id="%s">%s</h%d>' % (level, anchor, inline(head_text), level))
            i += 1
            continue
        if stripped.startswith('|') and i + 1 < len(lines) and is_table_sep(lines[i + 1]):
            def cells(row):
                return [c.strip() for c in row.strip().strip('|').split('|')]
            headers = cells(stripped)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                rows.append(cells(lines[i]))
                i += 1
            thead = ''.join('<th>%s</th>' % inline(c) for c in headers)
            tbody = ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % inline(c) for c in r)
                            for r in rows)
            out.append('<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
                       % (thead, tbody))
            continue
        if re.match(r'^[-*]\s+', stripped) or re.match(r'^\d+\.\s+', stripped):
            ordered = bool(re.match(r'^\d+\.\s+', stripped))
            items = []
            while i < len(lines):
                cur = lines[i].strip()
                m2 = re.match(r'^(?:[-*]|\d+\.)\s+(.*)$', cur)
                if not m2:
                    break
                items.append('<li>%s</li>' % inline(m2.group(1)))
                i += 1
            tag = 'ol' if ordered else 'ul'
            out.append('<%s>%s</%s>' % (tag, ''.join(items), tag))
            continue
        if stripped.startswith('>'):
            quote = []
            while i < len(lines) and lines[i].strip().startswith('>'):
                quote.append(lines[i].strip().lstrip('>').strip())
                i += 1
            out.append('<blockquote><p>%s</p></blockquote>' % inline(' '.join(quote)))
            continue
        para = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r'^(#{1,3}\s|[-*]\s|\d+\.\s|>|```|\|)', lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        out.append('<p>%s</p>' % inline(' '.join(para)))
    return '\n'.join(out), headings


def toc_html(headings):
    items = []
    for level, title, anchor in headings:
        if level == 1:
            items.append('<li><a href="#%s">%s</a>' % (anchor, inline(title)))
        elif level == 2:
            items.append('<ol><li><a href="#%s">%s</a></li></ol>' % (anchor, inline(title)))
        else:
            continue
        if level == 2:
            items[-1] = items[-1]  # nested list closes inside li below
    # 修正：一级 li 必须包含其二级嵌套 ol 后再闭合
    fixed, open_li = [], False
    for level, title, anchor in headings:
        if level == 1:
            if open_li:
                fixed.append('</li>')
            fixed.append('<li><a href="#%s">%s</a>' % (anchor, inline(title)))
            open_li = True
        elif level == 2:
            fixed.append('<ol><li><a href="#%s">%s</a></li></ol>' % (anchor, inline(title)))
    if open_li:
        fixed.append('</li>')
    return ('<nav class="doc-toc" aria-label="文档目录"><p class="toc-title">目录</p>'
            '<ol class="toc-list">%s</ol></nav>' % ''.join(fixed))


def build_html(title, body, headings, date='2026-12-03'):
    return """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="docx-page-size" content="A4">
<title>{title}</title><style>{css}</style></head><body>
<section role="cover">
<p class="cover-title">{title}</p>
<p class="cover-sub">工厂管理系统 · 项目交付文档</p>
<p class="cover-sub">版本 v1.0.0 · {date}</p>
</section>
<section role="cover">{toc}</section>
<section role="body" data-page-restart="1">
{body}
<p class="note">— 文档结束 —</p>
</section>
</body></html>""".format(title=html.escape(title), css=CSS, toc=toc_html(headings),
                         body=body, date=date)


def main():
    for request_id, title, filename in DOCS:
        base = os.path.join(OUT, request_id)
        for sub in ('sources', 'stage1', 'stage2', 'stage2/intermediate', 'stage3'):
            os.makedirs(os.path.join(base, sub), exist_ok=True)
        src = os.path.join(ROOT, 'docs', filename)
        shutil.copy2(src, os.path.join(base, 'sources', filename))
        with open(src, encoding='utf-8') as fh:
            md = fh.read()
        shutil.copy2(src, os.path.join(base, 'stage1', 'organized_draft.md'))
        digest = ('# 资料摘要\n\n- 来源：`docs/%s`\n- 内容：%s 全文（已按原结构整理，无资料外新增结论）\n'
                  % (filename, title))
        with open(os.path.join(base, 'sources', 'materials_digest.md'), 'w', encoding='utf-8') as fh:
            fh.write(digest)
        body, headings = parse_md(md, title)
        target = os.path.join(base, 'stage2', 'formatted-%s.html' % title)
        with open(target, 'w', encoding='utf-8') as fh:
            fh.write(build_html(title, body, headings))
        print('%s\t%s\t%d headings' % (request_id, target, len(headings)))


if __name__ == '__main__':
    main()
