# -*- coding: utf-8 -*-
"""系统配置数据国际化回归测试：配置只维护一次，译文在字典里统一填写。"""
from conftest import get_csrf, login

from app import db
from app.models.i18n import TranslationEntry
from app.services.config_i18n import (CATEGORY, collect_config_texts, config_text,
                                      sync_config_entries)


def test_collect_config_texts_covers_master_data_and_labels(app_ctx):
    texts = collect_config_texts()
    for value in ('生产部', '五金件', '个', '原材料仓', '机加工', '不良原因',
                  '超级管理员', '字典翻译管理', '配置数据'):
        assert value in texts
    # 业务数据（客户、员工姓名）不属于配置，不应被采集
    assert '圣诞礼品贸易公司' not in texts
    assert '张主管' not in texts


def test_sync_config_entries_is_idempotent_and_keeps_translations(app_ctx):
    custom = TranslationEntry(source='生产部', en='Custom Dept', ja='', ko='',
                              category='测试', is_active=True)
    db.session.add(custom)
    db.session.commit()

    created, total = sync_config_entries()
    assert created > 0 and total > created
    assert TranslationEntry.query.filter_by(source='生产部').first().en == 'Custom Dept'
    assert TranslationEntry.query.filter_by(source='机加工').first().category == CATEGORY

    created_again, _ = sync_config_entries()
    assert created_again == 0


def test_config_text_exact_match_only(app_ctx):
    assert config_text('生产部', 'en') == 'Production Dept'
    assert config_text('生产部', 'ja') == '生産部'
    assert config_text('生产部', 'ko') == '생산부'
    assert config_text('生产部', 'zh') == '生产部'
    # 短词不参与片段替换，避免把人名/业务名拆成中英拼接
    assert config_text('生产部主管', 'en') == '生产部主管'
    assert config_text('这是一段未收录的车间名称', 'en') == '这是一段未收录的车间名称'


def test_config_text_db_entry_overrides_builtin(app_ctx):
    db.session.add(TranslationEntry(source='生产部', en='My Dept', ja='', ko='',
                                    category=CATEGORY))
    db.session.commit()
    assert config_text('生产部', 'en') == 'My Dept'
    # 数据库词条没填的日文仍由内置配置词条兜底
    assert config_text('生产部', 'ja') == '生産部'


def test_dictionary_page_offers_sync_and_translates_category(client):
    login(client, 'admin', 'admin123')
    client.get('/system/translations?lang=en')
    token = get_csrf(client, '/system/translations')
    resp = client.post('/system/translations/sync-config',
                       data={'csrf_token': token}, follow_redirects=True)
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert 'Sync Config Data' in body
    assert 'Configuration Data' in body
    # 中文原文作为字典键保留原文，不随界面语言变化
    filtered = client.get('/system/translations?keyword=生产部').get_data(as_text=True)
    assert '生产部' in filtered


def test_system_pages_translate_config_data(client):
    login(client, 'admin', 'admin123')
    pages = {
        '/rbac/roles?lang=en': ['Super Administrator', 'Built-in role: full access'],
        '/rbac/permissions?lang=en': ['Permission Overview', 'Manage Translations'],
        '/system/logs?lang=en': ['Operation Logs', 'Create'],
        '/system/recycle?lang=en': ['Recycle Bin', 'Department'],
        '/hr/departments?lang=en': ['Production Dept', 'Warehousing Dept'],
        '/warehouse/warehouses?lang=en': ['Raw Material Warehouse', 'East side of Building 1'],
        '/material/list?lang=en': ['Hardware Parts', 'pcs'],
        '/production/processes?lang=en': ['Machining', 'Assembly'],
        '/system/attendance-config?lang=en': ['Standard shift', 'Late Cutoff'],
    }
    for url, expected in pages.items():
        resp = client.get(url)
        assert resp.status_code == 200, url
        body = resp.get_data(as_text=True)
        for text in expected:
            assert text in body, '%s 缺少 %s' % (url, text)
