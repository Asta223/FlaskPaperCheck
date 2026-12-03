"""国际化路由：语言切换（全员）与字典翻译维护（超管）。"""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from urllib.parse import urlparse

from app import db
from app.forms.i18n import TranslationEntryForm
from app.models.i18n import LANGUAGES, LANGUAGE_LABELS, TranslationEntry
from app.services.bulk_delete_service import register_bulk_delete
from app.services.config_i18n import CATEGORY as CONFIG_CATEGORY, sync_config_entries
from app.services.i18n_service import (collect_template_chinese, import_builtin_entries,
                                       invalidate_cache)
from app.services.log_service import log_operation
from app.services.soft_delete_service import mark_deleted
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required

bp = Blueprint('i18n', __name__)


@bp.route('/lang/<lang>', methods=['GET'])
def switch(lang):
    """切换界面语言；仅允许站内相对路径回跳，写入会话后刷新当前页。"""
    from flask import session
    if lang not in LANGUAGES:
        abort(404)
    session['factory_lang'] = lang
    nxt = request.args.get('next', '')
    if not nxt or urlparse(nxt).netloc or not nxt.startswith('/'):
        nxt = url_for('main.index')
    return redirect(nxt)


@bp.route('/system/translations')
@login_required
@permission_required('system.i18n.manage')
def admin_list():
    """字典翻译列表：中文与英/日/韩对照，支持查询与分页。"""
    keyword = (request.args.get('keyword') or '').strip()
    category = (request.args.get('category') or '').strip()
    query = TranslationEntry.query
    if keyword:
        like = '%' + keyword + '%'
        query = query.filter(db.or_(TranslationEntry.source.like(like),
                                    TranslationEntry.en.like(like),
                                    TranslationEntry.ja.like(like),
                                    TranslationEntry.ko.like(like)))
    if category:
        query = query.filter(TranslationEntry.category == category)
    pagination = paginate_latest(query, TranslationEntry)
    categories = [row[0] for row in db.session.query(TranslationEntry.category)
                  .distinct().all() if row[0]]
    categories.sort()
    form = TranslationEntryForm()
    is_new = request.args.get('new') == 'entry'
    edit_id = request.args.get('edit_id', type=int)
    edit_item = TranslationEntry.query.get(edit_id) if edit_id else None
    if edit_item and not is_new:
        form = TranslationEntryForm(obj=edit_item)
    return render_template('i18n/admin_list.html', pagination=pagination,
                           keyword=keyword, category=category, categories=categories,
                           form=form, is_new=is_new, edit_item=edit_item,
                           languages=LANGUAGES, language_labels=LANGUAGE_LABELS)


@bp.route('/system/translations/new', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def admin_new():
    form = TranslationEntryForm()
    if not form.validate_on_submit():
        flash('保存失败：请检查输入内容')
        return redirect(url_for('i18n.admin_list', new='entry'))
    source = form.source.data.strip()
    exists = TranslationEntry.query.filter_by(source=source).first()
    if exists:
        flash('保存失败：该中文原文已存在')
        return redirect(url_for('i18n.admin_list', edit_id=exists.id))
    item = TranslationEntry(
        source=source, en=(form.en.data or '').strip(), ja=(form.ja.data or '').strip(),
        ko=(form.ko.data or '').strip(), category=(form.category.data or '自定义').strip())
    db.session.add(item)
    log_operation(module='system', action='create', target_type='translation_entry',
                  summary='新增字典词条「%s」' % source)
    db.session.commit()
    invalidate_cache()
    flash('字典词条已新增')
    return redirect(url_for('i18n.admin_list'))


@bp.route('/system/translations/<int:entry_id>/edit', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def admin_edit(entry_id):
    item = TranslationEntry.query.get_or_404(entry_id)
    form = TranslationEntryForm(obj=item)
    if not form.validate_on_submit():
        flash('保存失败：请检查输入内容')
        return redirect(url_for('i18n.admin_list', edit_id=entry_id))
    source = form.source.data.strip()
    dup = TranslationEntry.query.filter(TranslationEntry.source == source,
                                        TranslationEntry.id != entry_id).first()
    if dup:
        flash('保存失败：该中文原文已存在')
        return redirect(url_for('i18n.admin_list', edit_id=entry_id))
    item.source = source
    item.en = (form.en.data or '').strip()
    item.ja = (form.ja.data or '').strip()
    item.ko = (form.ko.data or '').strip()
    item.category = (form.category.data or '自定义').strip()
    log_operation(module='system', action='update', target_type='translation_entry',
                  target_id=item.id, summary='编辑字典词条「%s」' % source)
    db.session.commit()
    invalidate_cache()
    flash('字典词条已更新')
    return redirect(url_for('i18n.admin_list'))


@bp.route('/system/translations/<int:entry_id>/toggle', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def admin_toggle(entry_id):
    item = TranslationEntry.query.get_or_404(entry_id)
    item.is_active = not item.is_active
    db.session.commit()
    invalidate_cache()
    flash('已%s词条' % ('启用' if item.is_active else '停用'))
    return redirect(url_for('i18n.admin_list'))


@bp.route('/system/translations/import-builtin', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def import_builtin():
    created, skipped = import_builtin_entries()
    log_operation(module='system', action='import', target_type='translation_entry',
                  summary='导入内置词条：新增%d、跳过%d' % (created, skipped))
    flash('内置词条导入完成：新增 %d 条，跳过 %d 条' % (created, skipped))
    return redirect(url_for('i18n.admin_list'))


@bp.route('/system/translations/collect', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def collect():
    """从模板采集中文文案入库（仅新增缺失项，不覆盖已有译文）。"""
    import os
    root = os.path.join(current_app.root_path, 'templates')
    sources = collect_template_chinese(root)
    created = 0
    for source in sources:
        if TranslationEntry.query.filter_by(source=source).first() is not None:
            continue
        db.session.add(TranslationEntry(source=source, en='', ja='', ko='',
                                        category='页面采集'))
        created += 1
    db.session.commit()
    invalidate_cache()
    log_operation(module='system', action='import', target_type='translation_entry',
                  summary='采集页面中文：新增%d条' % created)
    flash('页面采集完成：新增 %d 条（共发现 %d 条中文文案）' % (created, len(sources)))
    return redirect(url_for('i18n.admin_list'))


@bp.route('/system/translations/sync-config', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def sync_config():
    """把配置主数据与系统标签同步为字典词条；只补缺失项，不覆盖已有译文。"""
    created, total = sync_config_entries()
    log_operation(module='system', action='import', target_type='translation_entry',
                  summary='同步配置数据：新增%d条（共%d条配置项）' % (created, total))
    flash('配置数据同步完成：新增 %d 条，共 %d 条配置项；在此填写译文后各语言通用。'
          % (created, total))
    return redirect(url_for('i18n.admin_list', category=CONFIG_CATEGORY))


@register_bulk_delete('translation_entry', permission='system.i18n.manage', label='字典词条')
def _delete_translation_entry(entry_id):
    item = TranslationEntry.query.get(entry_id)
    if item is None:
        return False, '词条不存在'
    mark_deleted(item, module='system', target_type='translation_entry',
                 label='字典词条', summary='删除字典词条「%s」' % item.source)
    invalidate_cache()
    return True, '词条「%s」已删除，可在回收站恢复' % item.source


@bp.route('/system/translations/<int:entry_id>/delete', methods=['POST'])
@login_required
@permission_required('system.i18n.manage')
def admin_delete(entry_id):
    ok, message = _delete_translation_entry(entry_id)
    flash(message)
    return redirect(url_for('i18n.admin_list'))
