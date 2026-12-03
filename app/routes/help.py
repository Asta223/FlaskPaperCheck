"""帮助中心路由：用户提问、GET 查询接口、管理端增删改与删除 handler。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app import db
from app.forms.help import FaqItemForm
from app.models.help import FaqItem
from app.services import faq_search_service
from app.services.bulk_delete_service import register_bulk_delete
from app.services.faq_handbook import import_handbook
from app.services.soft_delete_service import mark_deleted
from app.utils.pagination import paginate_latest
from app.utils.permissions import permission_required

bp = Blueprint('help', __name__, url_prefix='/help')
DEFAULT_CATEGORY = '通用'


def _active_items() -> list:
    """当前可检索条目（Session 级已排除软删）。"""
    return FaqItem.query.filter_by(is_active=True).all()


def _category_navigation(items) -> list:
    """按条目数倒序生成分类导航数据。"""
    counts = {}
    for item in items:
        name = (getattr(item, 'category', None) or DEFAULT_CATEGORY).strip() or DEFAULT_CATEGORY
        counts[name] = counts.get(name, 0) + 1
    return [{'name': name, 'count': count}
            for name, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]


@bp.route('/')
@login_required
@permission_required('help.faq.view')
def index():
    """帮助中心：按提问取 Top-5 解答，无命中展示固定话术与热门问题。"""
    question = (request.args.get('q') or '').strip()
    category = (request.args.get('category') or '').strip()
    items = _active_items()
    categories = _category_navigation(items)
    if category:
        items = [item for item in items
                 if ((getattr(item, 'category', None) or DEFAULT_CATEGORY).strip()
                     or DEFAULT_CATEGORY) == category]
    hot = faq_search_service.get_hot(items, 8)
    results = faq_search_service.search(question, items, top_n=5) if question else []
    return render_template(
        'help/index.html',
        q=question, results=results, hot=hot, categories=categories, category=category,
        total=len(results), fallback=faq_search_service.FALLBACK_TEXT,
    )


@bp.route('/api/ask')
@login_required
@permission_required('help.faq.view')
def api_ask():
    """悬浮面板提问接口：GET 只读，无命中时 data 为 null。"""
    question = (request.args.get('q') or '').strip()
    if not question:
        return {'code': 0, 'data': None, 'message': 'ok'}
    results = faq_search_service.search(question, _active_items(), top_n=1)
    if not results:
        return {'code': 0, 'data': None, 'message': 'ok'}
    top1 = results[0]
    return {
        'code': 0,
        'data': {
            'top1': top1,
            'score': top1['score'],
            'matched': top1['matched'],
            'question': top1['question'],
        },
        'message': 'ok',
    }


@bp.route('/api/hot')
@login_required
@permission_required('help.faq.view')
def api_hot():
    """悬浮面板热门条目接口：GET 只读，取权重最高的 3 条。"""
    hot = faq_search_service.get_hot(_active_items(), 3)
    return {'code': 0, 'data': hot, 'message': 'ok'}


@bp.route('/admin/faqs')
@login_required
@permission_required('help.faq.manage')
def admin_list():
    """FAQ 管理列表：按分类与启用状态查询，创建时间倒序分页。"""
    category = (request.args.get('category') or '').strip()
    is_active = (request.args.get('is_active') or '').strip()
    query = FaqItem.query
    if category:
        query = query.filter(FaqItem.category == category)
    active_flag = is_active.lower()
    if active_flag in ('1', 'true', 'yes', 'on'):
        query = query.filter(FaqItem.is_active.is_(True))
    elif active_flag in ('0', 'false', 'no', 'off'):
        query = query.filter(FaqItem.is_active.is_(False))
    pagination = paginate_latest(query, FaqItem)

    categories = sorted({
        row[0] for row in db.session.query(FaqItem.category)
        .filter(FaqItem.is_active.is_(True), FaqItem.is_deleted.is_(False))
        .distinct().all() if row[0]
    })
    form = FaqItemForm()
    edit_id = request.args.get('edit_id', type=int)
    edit_item = db.session.get(FaqItem, edit_id) if edit_id else None
    if edit_item is not None:
        form.question.data = edit_item.question
        form.answer.data = edit_item.answer
        form.category.data = edit_item.category
        form.keywords.data = edit_item.keywords
        form.sort_weight.data = edit_item.sort_weight
        form.is_active.data = edit_item.is_active
    return render_template(
        'help/admin_list.html',
        pagination=pagination, category=category, is_active=is_active,
        categories=categories, form=form, edit_item=edit_item, edit_id=edit_id,
        show_new=request.args.get('new') == 'faq',
    )


@bp.route('/admin/faqs/import', methods=['POST'])
@login_required
@permission_required('help.faq.manage')
def admin_import():
    """一键导入操作手册：按问题幂等，已存在的问题（含改过的答案）不覆盖。"""
    created, skipped = import_handbook()
    if created:
        flash('操作手册导入完成：新增 %d 条，跳过 %d 条已存在条目。' % (created, skipped), 'success')
    else:
        flash('操作手册已是最新：%d 条问题均已存在，未覆盖现有内容。' % skipped, 'info')
    return redirect(url_for('help.admin_list'))


@bp.route('/admin/faqs/new', methods=['POST'])
@login_required
@permission_required('help.faq.manage')
def admin_new():
    """新增 FAQ 条目：同问题已存在时拒绝（软删条目不占唯一键）。"""
    form = FaqItemForm()
    if not form.validate_on_submit():
        flash('新增失败：请检查表单填写', 'danger')
        return redirect(url_for('help.admin_list'))
    question = form.question.data.strip()
    if FaqItem.query.filter_by(question=question).first() is not None:
        flash('新增失败：该问题已存在', 'danger')
        return redirect(url_for('help.admin_list'))
    item = FaqItem(
        question=question,
        answer=form.answer.data.strip(),
        category=(form.category.data or '').strip() or DEFAULT_CATEGORY,
        keywords=(form.keywords.data or '').strip(),
        sort_weight=form.sort_weight.data,
        is_active=form.is_active.data,
    )
    db.session.add(item)
    db.session.commit()
    flash('FAQ条目已新增', 'success')
    return redirect(url_for('help.admin_list'))


@bp.route('/admin/faqs/<int:faq_id>/edit', methods=['POST'])
@login_required
@permission_required('help.faq.manage')
def admin_edit(faq_id):
    """编辑 FAQ 条目：重复校验排除自身；updated_at 更新令 token 缓存失效。"""
    item = db.get_or_404(FaqItem, faq_id)
    form = FaqItemForm()
    if not form.validate_on_submit():
        flash('保存失败：请检查表单填写', 'danger')
        return redirect(url_for('help.admin_list', edit_id=faq_id))
    question = form.question.data.strip()
    duplicate = FaqItem.query.filter_by(question=question).first()
    if duplicate is not None and duplicate.id != faq_id:
        flash('保存失败：该问题已存在', 'danger')
        return redirect(url_for('help.admin_list', edit_id=faq_id))
    item.question = question
    item.answer = form.answer.data.strip()
    item.category = (form.category.data or '').strip() or DEFAULT_CATEGORY
    item.keywords = (form.keywords.data or '').strip()
    item.sort_weight = form.sort_weight.data
    item.is_active = form.is_active.data
    db.session.commit()
    flash('FAQ条目已保存', 'success')
    return redirect(url_for('help.admin_list'))


@bp.route('/admin/faqs/<int:faq_id>/toggle', methods=['POST'])
@login_required
@permission_required('help.faq.manage')
def admin_toggle(faq_id):
    """启用/停用条目：仅翻状态，不写操作日志。"""
    item = db.get_or_404(FaqItem, faq_id)
    item.is_active = not item.is_active
    db.session.commit()
    flash('FAQ条目已启用' if item.is_active else 'FAQ条目已停用', 'success')
    return redirect(url_for('help.admin_list'))


@register_bulk_delete('help_faq', permission='help.faq.manage', label='FAQ条目')
def _delete_faq(faq_id):
    """单条与批量删除共用：走 mark_deleted 写日志，可在回收站恢复。"""
    item = db.session.get(FaqItem, faq_id)
    if item is None:
        return False, 'FAQ条目不存在或已删除：#%s' % faq_id
    question = item.question
    mark_deleted(item, module='help', target_type='help_faq', label='FAQ条目',
                 summary='删除FAQ条目：%s' % question)
    return True, 'FAQ条目已删除：%s' % question


@bp.route('/admin/faqs/<int:faq_id>/delete', methods=['POST'])
@login_required
@permission_required('help.faq.manage')
def admin_delete(faq_id):
    """单条删除入口：与批量删除共用 _delete_faq handler。"""
    ok, message = _delete_faq(faq_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('help.admin_list'))
