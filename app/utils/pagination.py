"""全站统一分页与排序工具。

约定：
- 所有查询页统一从 request.args 读取 page / per_page；
- per_page 支持 10/20/50/100 快捷档位，也支持 1~200 的自定义值；
- 用户选择的每页条数写入 cookie，下次进入未带 per_page 的页面时自动沿用；
- 排序统一为「创建时间倒序」：有 created_at 的模型按 created_at DESC，
  没有该字段的主数据按 id DESC 作为创建顺序代理，并以 id DESC 兜底保证稳定。

不引入新依赖，兼容 Flask-SQLAlchemy 的 Pagination 对象；树形页面用 PageSlice
提供同样的方法，模板可共用 render_pagination 宏。
"""
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

from flask import request

DEFAULT_PER_PAGE = 20
MIN_PER_PAGE = 1
MAX_PER_PAGE = 200
PER_PAGE_CHOICES = (10, 20, 50, 100)
PER_PAGE_COOKIE = 'factory_per_page'


def _parse_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def get_page(param: str = 'page') -> int:
    """当前页码，非法值回退第 1 页。

    一页多列表可传自定义参数名（如 unit_page），避免多个分页条互相覆盖。
    """
    return _parse_int(request.args.get(param, 1), 1, 1, 1000000)


def get_per_page(param: str = 'per_page') -> int:
    """每页条数：URL 参数优先，其次用户 cookie，最后默认 20。"""
    raw = request.args.get(param)
    if raw is None or raw == '':
        raw = request.cookies.get(PER_PAGE_COOKIE)
    return _parse_int(raw, DEFAULT_PER_PAGE, MIN_PER_PAGE, MAX_PER_PAGE)


def pagination_args(page_param: str = 'page', per_page_param: str = 'per_page') -> dict:
    """便于路由复用的分页参数。"""
    return {'page': get_page(page_param), 'per_page': get_per_page(per_page_param)}


def paginate(query, page_param: str = 'page', per_page_param: str = 'per_page'):
    """对 Query 做服务端分页，统一 page/per_page 口径。"""
    return query.paginate(page=get_page(page_param),
                          per_page=get_per_page(per_page_param),
                          error_out=False)


def latest_order(model, *extra) -> Tuple:
    """返回创建时间倒序的 ORDER BY 表达式。

    extra 用于补充业务排序（如相同创建时间时按工单号），但创建时间永远优先，
    保证用户看到的「越晚创建越靠前」。
    """
    expressions = []
    created_at = getattr(model, 'created_at', None)
    if created_at is not None:
        expressions.append(created_at.desc())
    expressions.extend(extra)
    pk = getattr(model, 'id', None)
    if pk is not None:
        expressions.append(pk.desc())
    return tuple(expressions)


def order_latest(query, model, *extra):
    """按创建时间倒序包装 Query。"""
    return query.order_by(*latest_order(model, *extra))


def paginate_latest(query, model, *extra, page_param='page', per_page_param='per_page'):
    """排序 + 分页一步到位，供列表路由统一调用。"""
    return paginate(order_latest(query, model, *extra),
                    page_param=page_param, per_page_param=per_page_param)


@dataclass
class PageSlice:
    """内存分页对象，接口与 Flask-SQLAlchemy Pagination 兼容。"""

    items: Sequence[Any]
    page: int
    per_page: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, (self.total + self.per_page - 1) // self.per_page)

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def prev_num(self) -> Optional[int]:
        return self.page - 1 if self.has_prev else None

    @property
    def next_num(self) -> Optional[int]:
        return self.page + 1 if self.has_next else None

    def iter_pages(self, left_edge=1, left_current=2, right_current=2, right_edge=1):
        last = 0
        for num in range(1, self.pages + 1):
            near_current = (num > self.page - left_current - 1 and
                            num < self.page + right_current + 1)
            if num <= left_edge or near_current or num > self.pages - right_edge:
                if last + 1 != num:
                    yield None
                yield num
                last = num


def paginate_items(items: Sequence[Any], page_param: str = 'page',
                   per_page_param: str = 'per_page') -> PageSlice:
    """对已在内存聚合好的列表分页（回收站、报表、树等）。"""
    page = get_page(page_param)
    per_page = get_per_page(per_page_param)
    total = len(items)
    start = (page - 1) * per_page
    return PageSlice(items=list(items[start:start + per_page]),
                     page=page, per_page=per_page, total=total)


def paginate_tree(rows: Sequence[Any], parent_field: str = 'parent_id',
                  page_param: str = 'page', per_page_param: str = 'per_page') -> Tuple[PageSlice, List[Any]]:
    """树形数据的根节点分页。

    返回 (pagination, visible_rows)：
    - pagination.items 是当前页根节点；
    - visible_rows 是当前页根节点及其全部后代，可直接传给原有递归树宏，
      因此模板不需要改树形结构，只需要在树下方补 render_pagination。
    """
    items = list(rows)
    known = {id(item) for item in items}

    def parent_of(item):
        parent = getattr(item, parent_field, None)
        if parent is None:
            return None
        # 邻接表常见两种写法：整数外键 parent_id 与关系对象 parent。
        if isinstance(parent, int):
            for candidate in items:
                if getattr(candidate, 'id', None) == parent:
                    return candidate
            return None
        return parent if id(parent) in known else None

    roots = [item for item in items if parent_of(item) is None]
    pagination = paginate_items(roots, page_param=page_param,
                                per_page_param=per_page_param)

    visible_ids = {id(item) for item in pagination.items}
    frontier = list(pagination.items)
    while frontier:
        current = frontier.pop()
        for item in items:
            if id(item) in visible_ids:
                continue
            if parent_of(item) is not None and id(parent_of(item)) == id(current):
                visible_ids.add(id(item))
                frontier.append(item)

    visible_rows = [item for item in items if id(item) in visible_ids]
    return pagination, visible_rows


def paginate_tree_nodes(nodes: Sequence[Any], page_param: str = 'page',
                        per_page_param: str = 'per_page') -> Tuple[PageSlice, List[Any]]:
    """对已组装好的树节点（{'dept': obj, 'children': [...]}）做根节点分页。"""
    pagination = paginate_items(nodes, page_param=page_param,
                                per_page_param=per_page_param)
    visible = []

    def walk(node):
        visible.append(node)
        for child in node.get('children', []) or []:
            walk(child)

    for root in pagination.items:
        walk(root)
    return pagination, visible
