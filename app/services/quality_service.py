"""质检服务：单号生成、检验明细物理替换与判定汇总。

纯业务函数，不 commit（事务边界在路由层），便于单测直接调用。
"""
from app import db
from app.models.quality import InspectionItem, InspectionOrder
from app.services.document_service import next_doc_no


class QualityServiceError(ValueError):
    """质检业务校验失败。"""


def create_inspection_no() -> str:
    """生成 QC 前缀质检单号。"""
    return next_doc_no('QC', InspectionOrder, 'inspection_no')


def validate_rows(rows) -> list:
    """校验平行数组形式的检验明细，返回规范化行列表。

    rows: [{item_name, standard, measured, result, remark}, ...]
    - 至少一条明细；
    - 项目名必填；
    - 结果只接受 pass/fail（不允许留空蒙混过关）。
    """
    normalized = []
    for index, row in enumerate(rows, start=1):
        values = {key: (row.get(key) or '').strip()
                  for key in ('item_name', 'standard', 'measured', 'remark')}
        # 表单默认渲染 3 行，用户未填写的整行直接跳过
        if not any(values.values()):
            continue
        name = values['item_name']
        if not name:
            raise QualityServiceError('第 %d 条检验项目不能为空' % index)
        result = (row.get('result') or '').strip()
        if result not in ('pass', 'fail'):
            raise QualityServiceError('第 %d 条检验项目必须判定合格或不合格' % index)
        normalized.append({
            'item_name': name,
            'standard': values['standard'],
            'measured': values['measured'],
            'result': result,
            'remark': values['remark'],
        })
    if not normalized:
        raise QualityServiceError('请至少填写一条检验项目')
    return normalized


def save_inspection_items(order: InspectionOrder, rows) -> str:
    """物理替换检验明细并重算判定结果，返回新结果码。

    调用方需先 flush 主单以取得 id；本函数不 commit。
    """
    normalized = validate_rows(rows)
    if any(row['result'] == 'fail' for row in normalized) and not order.defect_reason_id:
        raise QualityServiceError('存在不合格项目时必须选择不良原因')
    InspectionItem.query.filter_by(inspection_id=order.id).delete(synchronize_session=False)
    db.session.add_all([
        InspectionItem(inspection_id=order.id, **row) for row in normalized
    ])
    db.session.expire(order, ['items'])
    return order.refresh_result()
