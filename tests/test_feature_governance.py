# -*- coding: utf-8 -*-
"""功能交付守卫：新增页面/功能必须配权限、必须同步 README。

把人工约定固化为自动检查，避免新增路由忘记加权限守卫、新增权限点忘记登记、
新增功能忘记写 README。三条硬规则：

1. 路由守卫：每个非公开路由必须有 @login_required 或 @permission_required；
   确需公开的入口必须在 PUBLIC_ENDPOINTS 白名单显式登记并注明理由。
2. 权限注册：@permission_required 引用的权限码、MENU_REGISTRY 引用的权限码，
   必须都已在 PERMISSION_REGISTRY 声明（防止拼写错误或漏注册）。
3. README 同步：PERMISSION_REGISTRY 的每个权限点必须出现在 README 的
   「权限点总表」章节；新增权限点不改 README 则本测试失败。

新增功能 checklist（人工确认 + 本文件自动兜底）：
- 新页面：配 @permission_required（或确认属于白名单）；菜单 MENU_REGISTRY 登记权限。
- 新权限点：PERMISSION_REGISTRY 声明 + seed.py 幂等播种 + README 权限点总表补行。
- 新功能：README 功能清单补描述；有独立入口的同步补「菜单」说明。
"""
import os
import re

from app.utils.menu import MENU_REGISTRY
from app.utils.permissions import ALL_PERMISSION_CODES, PERMISSION_REGISTRY

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 允许匿名访问的公开入口（新增公开路由必须在此登记并注明理由）
PUBLIC_ENDPOINTS = {
    'auth.login',    # 登录页本身
    'i18n.switch',   # 语言切换，登录页也要可用
    'static',        # 静态资源
}


def _iter_wrapped(fn):
    """沿 @wraps 链迭代视图函数的所有包装层（含原始函数）。"""
    seen = set()
    cur = fn
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        yield cur
        cur = getattr(cur, '__wrapped__', None)


def _permission_codes(fn):
    """收集视图函数上 @permission_required 声明的全部权限码。"""
    codes = set()
    for layer in _iter_wrapped(fn):
        code = getattr(layer, '__code__', None)
        if not code or 'codes' not in (code.co_freevars or ()):
            continue
        idx = code.co_freevars.index('codes')
        closure = layer.__closure__ or ()
        if idx >= len(closure):
            continue
        try:
            value = closure[idx].cell_contents
        except ValueError:
            continue
        if isinstance(value, (tuple, list)):
            codes.update(v for v in value if isinstance(v, str))
    return codes


def _is_login_required(fn):
    """判断视图函数是否带 @login_required（包装层来自 flask_login/utils.py）。"""
    for layer in _iter_wrapped(fn):
        code = getattr(layer, '__code__', None)
        if code and 'flask_login' in code.co_filename.replace('\\', '/'):
            return True
    return False


def _read_readme():
    with open(os.path.join(PROJECT_ROOT, 'README.md'), encoding='utf-8') as fh:
        return fh.read()


def _readme_permission_codes(readme):
    """只解析 README「权限点总表」章节表格里的权限码，避免误抓正文中的引用。"""
    marker = '### 权限点总表'
    start = readme.find(marker)
    assert start != -1, 'README 缺少「### 权限点总表」章节'
    tail = readme[start + len(marker):]
    end = re.search(r'^##?\s', tail, flags=re.M)
    section = tail[:end.start()] if end else tail
    return set(re.findall(r'`([a-z][a-z0-9_.]+\.[a-z][a-z0-9_.]*)`', section))


def test_every_route_has_access_guard(app):
    """每个非公开路由必须带 login_required 或 permission_required。"""
    unguarded = []
    for rule in app.url_map.iter_rules():
        endpoint = rule.endpoint
        if endpoint in PUBLIC_ENDPOINTS:
            continue
        fn = app.view_functions.get(endpoint)
        if fn is None:
            continue
        if _is_login_required(fn) or _permission_codes(fn):
            continue
        unguarded.append('%s %s' % (endpoint, rule.rule))
    assert not unguarded, (
        '以下路由没有任何访问守卫，请加 @permission_required（或按理由登记白名单）：\n'
        + '\n'.join(unguarded))


def test_public_whitelist_is_minimal(app):
    """白名单只能列真实注册且确实公开的路由，防止长期积累变成安全漏洞。"""
    registered = {rule.endpoint for rule in app.url_map.iter_rules()}
    for endpoint in PUBLIC_ENDPOINTS:
        assert endpoint in registered, '公开白名单含未注册路由: %s' % endpoint
    # 白名单里的路由不应偷偷挂了权限装饰器（语义矛盾，应移出白名单）
    for endpoint in PUBLIC_ENDPOINTS:
        fn = app.view_functions.get(endpoint)
        if fn is None:
            continue
        assert not _permission_codes(fn), '公开白名单路由不应带 @permission_required: %s' % endpoint


def test_permission_decorators_are_registered(app):
    """视图函数上 @permission_required 引用的权限码必须都在注册表。"""
    used = set()
    for endpoint, fn in app.view_functions.items():
        used.update(_permission_codes(fn))
    unknown = used - ALL_PERMISSION_CODES
    assert not unknown, '以下权限码被 @permission_required 引用但未在 PERMISSION_REGISTRY 声明: %s' % sorted(unknown)


def test_menu_permissions_are_registered():
    """菜单里登记的 permission 必须都在权限注册表（含分组子项）。"""
    def walk(items):
        for item in items:
            perm = item.get('permission')
            if perm:
                yield perm
            for sub in item.get('children', []) or []:
                if sub.get('permission'):
                    yield sub['permission']

    used = set(walk(MENU_REGISTRY))
    unknown = used - ALL_PERMISSION_CODES
    assert not unknown, '菜单引用了未注册的权限码: %s' % sorted(unknown)


def test_readme_permission_table_in_sync():
    """README 权限点总表必须精准覆盖 PERMISSION_REGISTRY 全部权限点。"""
    readme_codes = _readme_permission_codes(_read_readme())
    missing = ALL_PERMISSION_CODES - readme_codes
    extra = readme_codes - ALL_PERMISSION_CODES
    assert not missing, 'README 权限点总表缺少权限点（新增功能请补 README）: %s' % sorted(missing)
    assert not extra, 'README 权限点总表含已不存在的权限点: %s' % sorted(extra)


def test_registry_matches_declared_groups():
    """权限注册表非空、权限码无重复，且命名遵循 模块.动作。"""
    all_codes = []
    for group, perms in PERMISSION_REGISTRY.items():
        assert group, '权限分组名不能为空'
        assert perms, '权限分组 %s 为空' % group
        for code, name in perms.items():
            assert name, '权限 %s 缺少中文名' % code
            assert re.match(r'^[a-z][a-z0-9_]*\.[a-z][a-z0-9_.]*$', code), '权限码命名不合规: %s' % code
            all_codes.append(code)
    assert len(all_codes) == len(set(all_codes)), '权限码存在重复声明'
