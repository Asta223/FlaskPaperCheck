"""Jinja2 国际化环境。

在编译期把模板里的中文文本包装成 tr('中文')，运行时翻译成当前语言。
77 个模板无需逐字改写，变量插值（{{ name }}）与 Jinja 控制结构不受影响。

- data token：HTML 文本、属性、script 内字符串按连续中文片段包装；
- string token：Jinja 字符串字面量（宏默认文案、{% set %} 赋值等）整串交给 tr()；
- 模板全局函数名为 tr，避免与循环中常见的 t 变量冲突；
- 默认语言 zh 时返回原文，因此既有页面与测试完全不变。
"""
import re
from flask.templating import Environment
from jinja2.lexer import Token, TokenStream

# 中文汉字 + CJK 标点 + 全角标点（逗号/句号/引号/括号等），保证整句被当作一个片段翻译
ZH_CHARS = r'[\u4e00-\u9fff\u3000-\u303f\uff01-\uff65\u2014\u2018\u2019\u201c\u201d\u2026\u00b7]'
_ZH_SEQ = re.compile(ZH_CHARS + r'+')
TRANSLATE_FN = 'tr'  # 模板全局函数名，避免与循环中常见的 t 变量冲突


class I18nEnvironment(Environment):
    def _tokenize(self, source, name=None, filename=None, state=None):
        out = []
        for token in super()._tokenize(source, name, filename, state):
            if token.type == 'string' and _ZH_SEQ.search(token.value):
                # Jinja 字符串字面量（宏默认文案、{% set %} 赋值等）：
                # 在表达式内部只能用 t('...') 函数调用，不能用 {{ }} 插值。
                # 整串交给 t()，由 translate() 做最大匹配片段翻译。
                out.append(Token(token.lineno, 'name', TRANSLATE_FN))
                out.append(Token(token.lineno, 'lparen', '('))
                out.append(Token(token.lineno, 'string', token.value))
                out.append(Token(token.lineno, 'rparen', ')'))
                continue
            if token.type == 'data' and _ZH_SEQ.search(token.value):
                for part in re.split('(' + ZH_CHARS + '+)', token.value):
                    if not part:
                        continue
                    if _ZH_SEQ.fullmatch(part):
                        out.append(Token(token.lineno, 'variable_begin', '{{'))
                        out.append(Token(token.lineno, 'name', TRANSLATE_FN))
                        out.append(Token(token.lineno, 'lparen', '('))
                        out.append(Token(token.lineno, 'string', part))
                        out.append(Token(token.lineno, 'rparen', ')'))
                        out.append(Token(token.lineno, 'variable_end', '}}'))
                    else:
                        out.append(Token(token.lineno, 'data', part))
            else:
                out.append(token)
        return TokenStream(out, name, filename)
