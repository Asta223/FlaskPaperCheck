"""仓储作业服务：盘盈盘亏调整、仓库间调拨，与库存/流水同事务。

所有 _apply_delta 调用都不自行 commit，由 confirm/reverse/restore 在整单完成后统一提交；
任一行失败整体 rollback。库存不足复用 inventory_service.InsufficientStockError，
便于路由与回收站统一提示可用余量。
"""
from app import db
from app.models.ledger import StockLedger
from app.models.stockops import Stocktaking, StocktakingItem, StockTransfer
from app.models.warehouse import Inventory
from app.services.document_service import next_doc_no
from app.services.inventory_service import InsufficientStockError
from app.utils.time_utils import now


class StockOpsError(ValueError):
    """盘点/调拨业务校验失败。"""


def create_taking_no() -> str:
    return next_doc_no('TK', Stocktaking, 'taking_no')


def create_transfer_no() -> str:
    return next_doc_no('TR', StockTransfer, 'transfer_no')


def book_qty(warehouse_id: int, material_id: int) -> int:
    """读取当前账面数量（无库存记录视为 0）。"""
    inv = (Inventory.query
           .filter_by(warehouse_id=warehouse_id, material_id=material_id).first())
    return inv.quantity or 0 if inv is not None else 0


def _apply_delta(warehouse_id: int, material_id: int, delta: int,
                 doc_no: str, doc_type: str, operator_id: int, remark: str) -> None:
    """带行锁调整库存并写流水；delta 为带符号的基本单位数量。

    delta=0 时不产生流水（无变动）。库存不足时 rollback 并抛 InsufficientStockError。
    """
    if not delta:
        return
    inv = (Inventory.query
           .filter_by(warehouse_id=warehouse_id, material_id=material_id)
           .with_for_update().first())
    before = (inv.quantity or 0) if inv is not None else 0
    after = before + delta
    if after < 0:
        db.session.rollback()
        raise InsufficientStockError(before)
    if inv is None:
        inv = Inventory(warehouse_id=warehouse_id, material_id=material_id,
                        quantity=0, warn_threshold=0)
        db.session.add(inv)
    inv.quantity = after
    db.session.add(StockLedger(
        doc_no=doc_no,
        doc_type=doc_type,
        warehouse_id=warehouse_id,
        material_id=material_id,
        quantity=abs(delta),
        before_balance=before,
        after_balance=after,
        handler_id=operator_id,
        remark=remark,
        created_at=now(),
    ))


def save_taking_items(taking: Stocktaking, rows) -> None:
    """物理替换盘点明细；账面数一律从当前库存读取，实盘数由用户录入。"""
    picked = []
    seen = set()
    for index, row in enumerate(rows, start=1):
        try:
            material_id = int(row.get('material_id') or 0)
        except (TypeError, ValueError):
            material_id = 0
        if not material_id:
            continue
        if material_id in seen:
            raise StockOpsError('第 %d 行的物料重复，请合并后录入' % index)
        seen.add(material_id)
        from app.models.material import Material
        material = db.session.get(Material, material_id)
        if material is None or not material.is_active:
            raise StockOpsError('第 %d 行的物料不存在或已停用' % index)
        try:
            actual = int(row.get('actual_qty'))
        except (TypeError, ValueError):
            raise StockOpsError('物料「%s」的实盘数量必须是整数' % material.name)
        if actual < 0:
            raise StockOpsError('物料「%s」的实盘数量不能为负' % material.name)
        picked.append((material_id, material.name,
                       book_qty(taking.warehouse_id, material_id), actual))

    if not picked:
        raise StockOpsError('请至少录入一条盘点明细')
    StocktakingItem.query.filter_by(taking_id=taking.id).delete(synchronize_session=False)
    db.session.add_all([
        StocktakingItem(taking_id=taking.id, material_id=mid, material_name=name,
                        book_qty=book, actual_qty=actual, diff_qty=actual - book)
        for mid, name, book, actual in picked
    ])
    db.session.expire(taking, ['items'])


def _taking_adjust(taking: Stocktaking, operator_id: int, factor: int,
                   action: str, status_after: str = None) -> None:
    """factor=1 表示按差异正向入账，-1 表示反向冲销。status_after 在 commit 前落定。"""
    if not taking.items:
        raise StockOpsError('盘点单没有明细，无法操作')
    prefix = {('confirm', 1): '', ('reverse', -1): '-R', ('restore', 1): '-RS'}[(action, factor)]
    try:
        for item in taking.items:
            # 确认时以当前库存为准刷新账面数，避免期间出入库造成错误差异
            if action == 'confirm':
                item.book_qty = book_qty(taking.warehouse_id, item.material_id)
            item.refresh_diff()
            delta = (item.diff_qty or 0) * factor
            _apply_delta(
                taking.warehouse_id, item.material_id, delta,
                '%s-ADJ%s' % (taking.taking_no, prefix),
                'in' if delta > 0 else 'out', operator_id,
                '%s盘点 %s（%s：账面%s / 实盘%s）' % (
                    action, taking.taking_no, item.material_name,
                    item.book_qty, item.actual_qty),
            )
        from app.services.log_service import log_operation
        log_operation(module='warehouse', action=action, target_type='stocktaking',
                      target_id=taking.id,
                      summary='%s盘点单 %s：%d 行，差异合计 %+d' % (
                          action, taking.taking_no, len(taking.items), taking.total_diff_qty),
                      operator_id=operator_id)
        if status_after:
            taking.status = status_after
        db.session.commit()
    except InsufficientStockError:
        raise
    except Exception:
        db.session.rollback()
        raise


def confirm_taking(taking: Stocktaking, operator_id: int) -> None:
    """确认盘点：按差异调整库存并写流水（同事务提交）。"""
    if taking.status != 'draft':
        raise StockOpsError('只有待确认的盘点单可以确认')
    _taking_adjust(taking, operator_id, 1, 'confirm', status_after='confirmed')


def reverse_taking(taking: Stocktaking, operator_id: int) -> None:
    """软删已确认盘点单：反向冲销差异。"""
    _taking_adjust(taking, operator_id, -1, 'reverse')


def restore_taking(taking: Stocktaking, operator_id: int) -> None:
    """回收站恢复已确认盘点单：重新按差异入账。"""
    _taking_adjust(taking, operator_id, 1, 'restore')


def _transfer_adjust(transfer: StockTransfer, operator_id: int, factor: int,
                     action: str, status_after: str = None) -> None:
    """factor=1 表示按原方向入账，-1 表示反向冲销。status_after 在 commit 前落定。"""
    qty = (transfer.quantity or 0) * factor
    mid = transfer.material_id
    name = transfer.material_name
    prefix = {('confirm', 1): '', ('reverse', -1): '-R', ('restore', 1): '-RS'}[(action, factor)]
    try:
        _apply_delta(
            transfer.from_wh_id, mid, -qty, '%s-OUT%s' % (transfer.transfer_no, prefix),
            'out', operator_id, '%s调拨 %s 调出 %s ×%s' % (action, transfer.transfer_no, name, qty))
        _apply_delta(
            transfer.to_wh_id, mid, qty, '%s-IN%s' % (transfer.transfer_no, prefix),
            'in', operator_id, '%s调拨 %s 调入 %s ×%s' % (action, transfer.transfer_no, name, qty))
        from app.services.log_service import log_operation
        log_operation(module='warehouse', action=action, target_type='stock_transfer',
                      target_id=transfer.id,
                      summary='%s调拨单 %s：%d 件' % (action, transfer.transfer_no, qty),
                      operator_id=operator_id)
        if status_after:
            transfer.status = status_after
        db.session.commit()
    except InsufficientStockError:
        raise
    except Exception:
        db.session.rollback()
        raise


def confirm_transfer(transfer: StockTransfer, operator_id: int) -> None:
    """确认调拨：调出仓扣减 + 调入仓增加（同事务提交）。"""
    if transfer.status != 'draft':
        raise StockOpsError('只有待确认的调拨单可以确认')
    if transfer.from_wh_id == transfer.to_wh_id:
        raise StockOpsError('调出仓库与调入仓库不能相同')
    if not transfer.quantity or transfer.quantity <= 0:
        raise StockOpsError('调拨数量必须大于 0')
    _transfer_adjust(transfer, operator_id, 1, 'confirm', status_after='confirmed')


def reverse_transfer(transfer: StockTransfer, operator_id: int) -> None:
    """软删已确认调拨单：调出仓加回、调入仓扣减。"""
    _transfer_adjust(transfer, operator_id, -1, 'reverse')


def restore_transfer(transfer: StockTransfer, operator_id: int) -> None:
    """回收站恢复已确认调拨单：重新按原方向入账。"""
    _transfer_adjust(transfer, operator_id, 1, 'restore')
