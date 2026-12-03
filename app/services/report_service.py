# -*- coding: utf-8 -*-
"""自定义报表服务：表/字段白名单、声明式查询构造、CSV 导出。

安全口径：
- 报表定义只含表名/字段名/操作符，不含任何 SQL 片段；
- 表名必须来自 ``db.metadata`` 且不在排除清单，字段名必须真实存在；
- 条件值全部走 SQLAlchemy 绑定参数，杜绝拼接注入；
- 单次返回行数上限 5000，避免一次查询拖垮数据库。
"""
import csv
import io
import json

from sqlalchemy import select

from app import db
from app.utils.i18n_context import t

# 关联表与系统内部表不开放给用户自由组合
EXCLUDED_TABLES = {
    'alembic_version', 'user_roles', 'role_permissions',
    'file_role_visibility', 'file_department_visibility',
}
# 敏感字段不出现在可选清单（即使表本身开放）
EXCLUDED_COLUMNS = {'password_hash', 'signature', 'remember_token', 'secret'}

FIELD_LABELS = {
    'id': '编号', 'name': '名称', 'code': '编码', 'order_no': '单号', 'doc_no': '单号',
    'status': '状态', 'created_at': '创建时间', 'updated_at': '更新时间',
    'quantity': '数量', 'amount': '金额', 'price': '单价', 'remark': '备注',
    'username': '登录名', 'employee_no': '工号', 'department_id': '部门ID',
}


class ReportError(ValueError):
    """报表定义不合法。"""


def available_tables() -> list:
    """返回可自由组合的表与字段清单。"""
    result = []
    for name in sorted(db.metadata.tables):
        if name in EXCLUDED_TABLES:
            continue
        table = db.metadata.tables[name]
        cols = []
        for column in table.columns:
            if column.name in EXCLUDED_COLUMNS:
                continue
            cols.append({
                'name': column.name,
                'label': FIELD_LABELS.get(column.name, column.name),
                'type': str(column.type),
            })
        if cols:
            result.append({'name': name, 'label': name, 'columns': cols})
    return result


def _table(name):
    if name not in db.metadata.tables or name in EXCLUDED_TABLES:
        raise ReportError(t('数据表 %s 不在可选范围') % name)
    return db.metadata.tables[name]


def _column(table_name, column_name):
    table = _table(table_name)
    if column_name not in table.c or column_name in EXCLUDED_COLUMNS:
        raise ReportError(t('字段 %s.%s 不在可选范围') % (table_name, column_name))
    return table.c[column_name]


def definition_from_form(form) -> dict:
    """把重复表单行转换为报表定义字典。"""
    joins = []
    for idx, table in enumerate(form.getlist('join_table')):
        if not table:
            continue
        joins.append({
            'table': table,
            'left_table': (form.getlist('join_left_table')[idx]
                           if idx < len(form.getlist('join_left_table')) else ''),
            'left_column': (form.getlist('join_left_col')[idx]
                            if idx < len(form.getlist('join_left_col')) else ''),
            'right_column': (form.getlist('join_right_col')[idx]
                             if idx < len(form.getlist('join_right_col')) else ''),
            'type': (form.getlist('join_type')[idx]
                     if idx < len(form.getlist('join_type')) else 'inner'),
        })
    fields = []
    for idx, table in enumerate(form.getlist('field_table')):
        column = form.getlist('field_col')[idx] if idx < len(form.getlist('field_col')) else ''
        if not table or not column:
            continue
        alias = form.getlist('field_alias')[idx] if idx < len(form.getlist('field_alias')) else ''
        fields.append({'table': table, 'column': column, 'alias': alias.strip()})
    filters = []
    for idx, table in enumerate(form.getlist('filter_table')):
        column = form.getlist('filter_col')[idx] if idx < len(form.getlist('filter_col')) else ''
        if not table or not column:
            continue
        filters.append({
            'table': table,
            'column': column,
            'op': (form.getlist('filter_op')[idx]
                   if idx < len(form.getlist('filter_op')) else 'eq'),
            'value': (form.getlist('filter_value')[idx]
                      if idx < len(form.getlist('filter_value')) else ''),
        })
    sorts = []
    for idx, table in enumerate(form.getlist('sort_table')):
        column = form.getlist('sort_col')[idx] if idx < len(form.getlist('sort_col')) else ''
        if not table or not column:
            continue
        sorts.append({
            'table': table, 'column': column,
            'dir': (form.getlist('sort_dir')[idx]
                    if idx < len(form.getlist('sort_dir')) else 'asc'),
        })
    return {
        'base_table': form.get('base_table', ''),
        'joins': joins, 'fields': fields, 'filters': filters, 'sorts': sorts,
    }


def dumps(definition: dict) -> str:
    return json.dumps(definition, ensure_ascii=False)


def loads(raw: str) -> dict:
    try:
        data = json.loads(raw or '{}')
    except (TypeError, ValueError):
        raise ReportError(t('报表定义数据损坏'))
    return {
        'base_table': data.get('base_table', ''),
        'joins': data.get('joins') or [],
        'fields': data.get('fields') or [],
        'filters': data.get('filters') or [],
        'sorts': data.get('sorts') or [],
    }


def loads_field(raw: str, key: str) -> list:
    """读取定义中的某一节（各节分别落列，历史数据可能是整份字典）。"""
    try:
        data = json.loads(raw or '[]')
    except (TypeError, ValueError):
        raise ReportError(t('报表定义数据损坏'))
    if isinstance(data, dict):
        return data.get(key) or []
    return data if isinstance(data, list) else []


def validate_definition(definition: dict, max_rows: int = 1000) -> None:
    base = definition.get('base_table')
    _table(base)
    fields = definition.get('fields') or []
    if not fields:
        raise ReportError(t('请至少选择一个展示字段'))
    if len(fields) > 50:
        raise ReportError(t('展示字段最多 50 个'))
    allowed = {base}
    for join in definition.get('joins') or []:
        table = join.get('table')
        _table(table)
        if table == base:
            raise ReportError(t('关联表不能与主表相同'))
        if table in allowed:
            raise ReportError(t('数据表 %s 被重复关联') % table)
        _column(join.get('left_table'), join.get('left_column'))
        _column(table, join.get('right_column'))
        if join.get('type') not in ('inner', 'left'):
            raise ReportError(t('关联类型不合法'))
        allowed.add(table)
    for field in fields:
        _column(field.get('table'), field.get('column'))
        if field['table'] not in allowed:
            raise ReportError(t('字段 %s.%s 所属表未加入关联') % (
                field['table'], field['column']))
    for item in definition.get('filters') or []:
        _column(item.get('table'), item.get('column'))
        if item['table'] not in allowed:
            raise ReportError(t('筛选字段所属表未加入关联'))
        if item.get('op') not in ('eq', 'ne', 'gt', 'ge', 'lt', 'le', 'like', 'in', 'null'):
            raise ReportError(t('筛选操作符不合法'))
    for item in definition.get('sorts') or []:
        _column(item.get('table'), item.get('column'))
        if item['table'] not in allowed:
            raise ReportError(t('排序字段所属表未加入关联'))
        if item.get('dir') not in ('asc', 'desc'):
            raise ReportError(t('排序方向不合法'))
    if int(max_rows) < 1 or int(max_rows) > 5000:
        raise ReportError(t('单次返回行数需在 1~5000 之间'))


def build_statement(definition: dict, max_rows: int = 1000):
    """按定义构造只读 SELECT（值全部绑定，不拼接 SQL）。"""
    validate_definition(definition, max_rows)
    base = _table(definition['base_table'])
    columns = []
    seen = set()
    for field in definition['fields']:
        column = _column(field['table'], field['column'])
        label = (field.get('alias') or '').strip() or '%s.%s' % (
            field['table'], field['column'])
        if label in seen:
            label = '%s_%d' % (label, len(seen))
        seen.add(label)
        columns.append(column.label(label))
    stmt = select(*columns).select_from(base)
    for join in definition.get('joins') or []:
        table = _table(join['table'])
        left = _column(join['left_table'], join['left_column'])
        right = table.c[join['right_column']]
        stmt = stmt.join(table, left == right, isouter=join.get('type') == 'left')
    for item in definition.get('filters') or []:
        column = _column(item['table'], item['column'])
        op = item['op']
        value = (item.get('value') or '').strip()
        if op == 'null':
            condition = column.is_(None) if value.lower() in ('1', 'true', 'yes') \
                else column.isnot(None)
        elif op in ('eq', 'ne', 'gt', 'ge', 'lt', 'le'):
            if not value:
                continue
            condition = {
                'eq': column.__eq__, 'ne': column.__ne__, 'gt': column.__gt__,
                'ge': column.__ge__, 'lt': column.__lt__, 'le': column.__le__,
            }[op](value)
        elif op == 'like':
            if not value:
                continue
            condition = column.like('%' + value + '%')
        else:  # in
            values = [v.strip() for v in value.split(',') if v.strip()]
            if not values:
                continue
            condition = column.in_(values)
        stmt = stmt.where(condition)
    for item in definition.get('sorts') or []:
        column = _column(item['table'], item['column'])
        stmt = stmt.order_by(column.desc() if item['dir'] == 'desc' else column.asc())
    return stmt.limit(int(max_rows))


def execute_report(definition: dict, max_rows: int = 1000):
    """执行报表，返回 (列名列表, 数据行列表)。"""
    result = db.session.execute(build_statement(definition, max_rows))
    columns = list(result.keys())
    rows = [tuple(row) for row in result.fetchall()]
    return columns, rows


def to_csv(columns, rows) -> bytes:
    """导出带 BOM 的 UTF-8 CSV，Excel 直接打开不乱码。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(['' if value is None else value for value in row])
    return ('\ufeff' + buf.getvalue()).encode('utf-8')


def suggest_join(base_table: str, table_name: str) -> dict:
    """根据外键自动推荐两表关联字段，减少用户手工配置。"""
    _table(base_table)
    _table(table_name)
    base = db.metadata.tables[base_table]
    target = db.metadata.tables[table_name]
    for fk in list(base.foreign_keys) + list(target.foreign_keys):
        parent, child = fk.column.table.name, fk.parent.table.name
        if {parent, child} == {base_table, table_name}:
            if base_table == child:
                return {'left_table': base_table, 'left_column': fk.parent.name,
                        'table': table_name, 'right_column': fk.column.name, 'type': 'inner'}
            return {'left_table': base_table, 'left_column': fk.column.name,
                    'table': table_name, 'right_column': fk.parent.name, 'type': 'inner'}
    return {'left_table': base_table, 'left_column': 'id',
            'table': table_name, 'right_column': 'id', 'type': 'inner'}
