"""批量删除统一服务。

设计约定：
- 每个可删除对象在所属蓝图里用一个 handler 注册：handler(obj_id) -> (ok, message)；
- 单条删除路由与批量删除路由调用**同一个 handler**，保证守卫、库存冲销、日志口径一致；
- 批量逐条执行、逐条提交（现有 mark_deleted/冲销服务自带 commit），失败只回滚当前条目，
  汇总“成功 N 条 / 失败 M 条”并把每条失败原因以 danger flash 呈现；
- 权限点在注册时声明，批量入口统一校验；数据范围（部门/本人）仍由 handler 自行判断。
"""
from dataclasses import dataclass, field

from flask import abort
from flask_login import current_user
from werkzeug.exceptions import HTTPException

from app import db
from app.utils.permissions import has_permission

# target_type -> {'fn': handler, 'permission': 权限码或 None, 'label': 中文名}
_HANDLERS = {}


def register_bulk_delete(target_type, permission=None, label=None):
    """装饰器：把一个单条删除 handler 注册为批量删除可执行项。"""
    def decorator(fn):
        _HANDLERS[target_type] = {
            'fn': fn,
            'permission': permission,
            'label': label or target_type,
        }
        return fn
    return decorator


def get_bulk_handler(target_type):
    """取注册项；未注册返回 None。"""
    return _HANDLERS.get(target_type)


def registered_types():
    """已注册的 target_type（调试/测试用）。"""
    return sorted(_HANDLERS)


@dataclass
class BulkDeleteResult:
    """批量执行结果。"""
    total: int = 0
    succeeded: int = 0
    failed: int = 0
    messages: list = field(default_factory=list)

    def add(self, ok, message):
        if ok:
            self.succeeded += 1
        else:
            self.failed += 1
        self.messages.append((bool(ok), message))


def run_bulk_delete(target_type, raw_ids):
    """逐条执行删除，返回 BulkDeleteResult；target_type 未注册返回 None。

    不会因单条失败中断整批；HTTPException（如 abort(403)）转成失败原因，
    其他异常回滚当前条目后转成失败原因，避免把 500 抛给整批操作。
    """
    entry = get_bulk_handler(target_type)
    if entry is None:
        return None
    if entry['permission'] and not has_permission(current_user, entry['permission']):
        abort(403)

    result = BulkDeleteResult(total=len(raw_ids))
    for raw_id in raw_ids:
        # 普通对象传 int；回收站等复合对象传 "type_key:id" 字符串，由 handler 自行解析
        try:
            obj_id = int(raw_id)
        except (TypeError, ValueError):
            obj_id = raw_id
        if obj_id == '' or obj_id is None:
            result.add(False, '非法记录编号：%s' % raw_id)
            continue
        try:
            ok, message = entry['fn'](obj_id)
        except HTTPException as exc:
            db.session.rollback()
            ok, message = False, exc.description or '无权限执行该操作'
        except Exception as exc:  # 单条失败不影响整批
            db.session.rollback()
            ok, message = False, '删除失败：%s' % exc
        result.add(ok, message)
    return result
