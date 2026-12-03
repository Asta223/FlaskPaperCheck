# -*- coding: utf-8 -*-
"""自定义报表专项测试：白名单、自由关联、执行预览与 CSV 导出。"""
from app import db
from app.models.material import Material
from app.models.report import CustomReport
from app.services import report_service
from app.services.report_service import ReportError
from conftest import get_csrf, login


def test_table_catalog_filters_sensitive_columns(app):
    with app.app_context():
        tables = {item['name']: item for item in report_service.available_tables()}
        assert 'materials' in tables
        assert 'user_roles' not in tables
        user_cols = {col['name'] for col in tables['users']['columns']}
        assert 'password_hash' not in user_cols
        assert 'username' in user_cols


def test_definition_validation_rejects_unknown_tables(app):
    with app.app_context():
        bad = {'base_table': 'users; DROP TABLE users',
               'fields': [{'table': 'users', 'column': 'username'}]}
        try:
            report_service.validate_definition(bad)
        except ReportError:
            pass
        else:
            raise AssertionError('非法表名未被拒绝')
        bad = {'base_table': 'materials',
               'fields': [{'table': 'materials', 'column': 'password_hash'}]}
        try:
            report_service.validate_definition(bad)
        except ReportError:
            pass
        else:
            raise AssertionError('敏感字段未被拒绝')


def test_query_with_join_filter_and_sort(app_ctx):
    definition = {
        'base_table': 'materials',
        'joins': [{
            'table': 'material_categories', 'left_table': 'materials',
            'left_column': 'category_id', 'right_column': 'id', 'type': 'inner',
        }],
        'fields': [
            {'table': 'materials', 'column': 'code', 'alias': '物料编码'},
            {'table': 'material_categories', 'column': 'name', 'alias': '分类'},
        ],
        'filters': [{'table': 'materials', 'column': 'name', 'op': 'like', 'value': '螺丝'}],
        'sorts': [{'table': 'materials', 'column': 'code', 'dir': 'asc'}],
    }
    columns, rows = report_service.execute_report(definition)
    assert columns == ['物料编码', '分类']
    assert len(rows) == 1
    assert rows[0][0] == 'M0001'


def test_csv_has_bom_and_header(app):
    with app.app_context():
        data = report_service.to_csv(['A', 'B'], [(1, None)])
        assert data.startswith(b'\xef\xbb\xbf')
        assert 'A,B' in data.decode('utf-8-sig')


def test_crud_run_export_and_permission(app_ctx, client):
    login(client, 'staff1', '123456')
    assert client.get('/report/').status_code == 403
    login(client, 'admin', 'admin123')
    assert client.get('/report/').status_code == 200

    token = get_csrf(client, '/report/new')
    resp = client.post('/report/new', data={
        'csrf_token': token, 'name': '物料清单', 'description': '测试报表',
        'base_table': 'materials', 'max_rows': '200',
        'field_table': ['materials', 'materials'],
        'field_col': ['code', 'name'],
        'field_alias': ['编码', '名称'],
    }, follow_redirects=True)
    assert resp.status_code == 200
    report = CustomReport.query.filter_by(name='物料清单').first()
    assert report is not None
    assert len(report_service.loads_field(report.fields_json, 'fields')) == 2

    run = client.get('/report/%d/run' % report.id)
    assert run.status_code == 200
    assert 'M0001' in run.get_data(as_text=True)
    exported = client.get('/report/%d/export' % report.id)
    assert exported.status_code == 200
    assert exported.data.startswith(b'\xef\xbb\xbf')

    edit = client.get('/report/%d/edit' % report.id)
    assert '物料清单' in edit.get_data(as_text=True)
    token = get_csrf(client, '/report/%d/edit' % report.id)
    client.post('/report/%d/edit' % report.id, data={
        'csrf_token': token, 'name': '物料清单2', 'description': '',
        'base_table': 'materials', 'max_rows': '100',
        'field_table': ['materials'], 'field_col': ['name'], 'field_alias': [],
    })
    assert CustomReport.query.get(report.id).name == '物料清单2'

    token = get_csrf(client, '/report/')
    client.post('/report/%d/delete' % report.id, data={'csrf_token': token})
    assert CustomReport.query.get(report.id).is_deleted is True
