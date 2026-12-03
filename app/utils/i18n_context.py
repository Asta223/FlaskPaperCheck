"""请求级语言上下文：从 URL 参数或会话读取语言，提供 t() 翻译入口。"""
from flask import g, has_request_context, request, session

from app.models.i18n import LANGUAGES
from app.services.i18n_service import translate

SESSION_KEY = 'factory_lang'


def current_lang():
    """返回当前语言代码，默认 zh。"""
    if not has_request_context():
        return 'zh'
    return getattr(g, 'lang', 'zh')


def set_request_lang():
    """before_request：URL 参数 ?lang=xx 优先并写入会话，否则沿用会话。"""
    lang = 'zh'
    if has_request_context():
        override = request.args.get('lang')
        if override in LANGUAGES:
            lang = override
            session[SESSION_KEY] = override
        else:
            saved = session.get(SESSION_KEY)
            if saved in LANGUAGES:
                lang = saved
    g.lang = lang


def t(text):
    """模板全局函数：把中文翻译成当前语言。"""
    return translate(text, current_lang())


def localize_menu(menu):
    """翻译菜单注册表里的动态文案，并保留中文原名。

    菜单名来自 Python 注册表而非模板字面量，Jinja 编译期包装不到；
    在这里集中翻译后，侧栏与面包屑同时生效。
    name_zh 保留原名用于折叠状态键与中英双语检索。
    """
    localized = []
    for item in menu:
        entry = dict(item)
        entry['name_zh'] = item.get('name', '')
        entry['name'] = t(entry['name_zh'])
        if 'children' in item:
            entry['children'] = []
            for sub in item['children']:
                child = dict(sub)
                child['name_zh'] = sub.get('name', '')
                child['name'] = t(child['name_zh'])
                entry['children'].append(child)
        localized.append(entry)
    return localized
