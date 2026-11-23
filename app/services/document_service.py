"""单据通用服务：单号生成（ Sales/Delivery/Purchase/Receipt/质检/盘点/调拨共用）。

口径：
- 单号 = 前缀 + YYYYMMDD + 当日 4 位序号（从 0001 起）；
- 生成时查询"含已删除记录"，避免软删单据占用过的号被复用导致唯一键冲突；
- 仅生成字符串，不写库、不 commit，由各业务服务落库。
"""
from app.utils.time_utils import now


def next_doc_no(prefix: str, model, no_field='order_no') -> str:
    """为 model 生成当日唯一单号。

    Args:
        prefix: 单号前缀（如 SO/DN/PO/RN/QC/TK/TR）。
        model: 单据 ORM 类（需有 no_field 字段）。
        no_field: 单号字段名，默认 order_no。
    """
    date_str = now().strftime('%Y%m%d')
    query = model.query.execution_options(include_deleted=True)
    seq = 1
    while True:
        doc_no = '%s%s%04d' % (prefix, date_str, seq)
        if query.filter_by(**{no_field: doc_no}).first() is None:
            return doc_no
        seq += 1
