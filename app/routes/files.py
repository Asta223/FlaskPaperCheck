"""文件管理路由：分类、上传、列表检索、下载、预览（可见范围校验）。"""
import os

from flask import Blueprint, abort, current_app, flash, redirect, render_template, \
    request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.forms.files import (FileCategoryForm, FileSearchForm, FileUploadForm,
                             fill_file_category_choices, fill_file_choices,
                             fill_file_search_choices)
from app.services.bulk_delete_service import register_bulk_delete
from app.models.file import (FactoryFile, FileCategory, file_department_visibility,
                             file_role_visibility)
from app.services.file_preview_service import (LEGACY_HINT, UNSUPPORTED_OFFICE,
                                               build_preview, preview_kind)
from app.services.soft_delete_service import mark_deleted
from app.utils.pagination import paginate_latest, paginate_tree
from app.utils.permissions import has_permission, permission_required

bp = Blueprint('files', __name__, url_prefix='/files')


def _ancestor_dept_ids():
    """当前用户部门的祖先链 id（含自身）。

    与 FactoryFile.can_view() 的 departments 口径严格一致：
    can_view 判定「用户部门 ∈ 授权部门的 descendant_ids()」，其逆关系即
    「授权部门 ∈ 用户部门的祖先链（含自身）」。列表查询按后者过滤，确保
    列表可见性与下载/预览（can_view）完全一致——授权部门 D 对 D 及其子孙可见。
    """
    from app.models.org import Department
    own = current_user.department_id
    if not own:
        return []
    ids = []
    seen = set()
    cur = db.session.get(Department, own)
    while cur is not None and cur.id not in seen:
        seen.add(cur.id)
        ids.append(cur.id)
        cur = db.session.get(Department, cur.parent_id) if cur.parent_id else None
    return ids


def _visible_files_query():
    """按可见范围过滤的文件查询（唯一出口）：all ∪ 自己上传 ∪ 角色命中 ∪ 部门命中（含子部门）。

    files.manage / superadmin 可见全部；其余 maintains P0 三支 + P1 departments 第三支。
    """
    query = FactoryFile.query.filter_by(is_active=True)
    if has_permission(current_user, 'files.manage') or current_user.has_role('superadmin'):
        return query
    role_ids = [role.id for role in current_user.roles]
    anc_dept_ids = _ancestor_dept_ids()
    return query.filter(or_(
        FactoryFile.visibility_type == 'all',
        FactoryFile.uploaded_by == current_user.id,
        FactoryFile.id.in_(
            db.session.query(file_role_visibility.c.file_id)
            .filter(file_role_visibility.c.role_id.in_(role_ids))
        ),
        FactoryFile.id.in_(
            db.session.query(file_department_visibility.c.file_id)
            .filter(file_department_visibility.c.department_id.in_(anc_dept_ids or [-1]))
        ),
    ))


def _descendant_category_ids(cat_id: int) -> list:
    """分类及其所有子孙分类 id（分类树检索，A5 类比）。"""
    ids = [cat_id]
    frontier = [cat_id]
    while frontier:
        children = (db.session.query(FileCategory.id)
                    .filter(FileCategory.parent_id.in_(frontier),
                            FileCategory.is_active.is_(True)).all())
        child_ids = [c[0] for c in children if c[0] not in ids]
        ids.extend(child_ids)
        frontier = child_ids
    return ids


@bp.route('/')
@login_required
@permission_required('files.view')
def index():
    """分类树 + 文件列表检索（按可见范围过滤）。"""
    cat_id = request.args.get('cat_id', type=int)
    keyword = (request.args.get('keyword') or '').strip()
    query = _visible_files_query()
    if cat_id:
        query = query.filter(FactoryFile.category_id.in_(_descendant_category_ids(cat_id)))
    if keyword:
        like = '%%%s%%' % keyword
        query = query.filter(FactoryFile.name.like(like))
    pagination = paginate_latest(query, FactoryFile)
    all_cats = FileCategory.query.filter_by(is_active=True).order_by(FileCategory.id).all()
    cat_pagination, cats = paginate_tree(all_cats, page_param='cat_page',
                                         per_page_param='cat_per_page')
    can_manage = has_permission(current_user, 'files.manage')
    upload_form = FileUploadForm() if can_manage else None
    if upload_form:
        fill_file_choices(upload_form)
    search_form = FileSearchForm()
    fill_file_search_choices(search_form)
    search_form.keyword.data = keyword
    search_form.cat_id.data = cat_id or 0
    return render_template('files/index.html', pagination=pagination, cats=cats,
                           cat_pagination=cat_pagination, cat_id=cat_id,
                           keyword=keyword, can_manage=can_manage, upload_form=upload_form,
                           search_form=search_form,
                           previewable_exts=(current_app.config['PREVIEW_EXTENSIONS']
                                             | UNSUPPORTED_OFFICE))


@bp.route('/upload', methods=['GET', 'POST'])
@login_required
@permission_required('files.manage')
def upload():
    """上传文件（分类 + 可见范围 all/roles/departments）。"""
    form = FileUploadForm()
    fill_file_choices(form)
    if form.validate_on_submit():
        upload_file = form.file.data
        ext = os.path.splitext(upload_file.filename)[1].lower()
        stored_name = FactoryFile.new_stored_filename(ext)
        folder = current_app.config['UPLOAD_FOLDER']
        os.makedirs(folder, exist_ok=True)
        file_path = os.path.join(folder, stored_name)
        upload_file.save(file_path)
        size_bytes = os.path.getsize(file_path)

        file_rec = FactoryFile(
            name=upload_file.filename,
            original_filename=upload_file.filename,
            stored_filename=stored_name,
            file_ext=ext,
            size_bytes=size_bytes,
            category_id=form.category_id.data or None,
            visibility_type=form.visibility_type.data,
            uploaded_by=current_user.id,
        )
        if form.visibility_type.data == 'roles':
            from app.models.rbac import Role
            file_rec.visible_roles = Role.query.filter(Role.id.in_(form.role_ids.data or [])).all()
            if not file_rec.visible_roles:
                os.remove(file_path)
                flash('可见范围为指定角色时，请至少选择一个角色', 'danger')
                return render_template('files/upload.html', form=form)
        if form.visibility_type.data == 'departments':
            from app.models.org import Department
            file_rec.visible_departments = Department.query.filter(
                Department.id.in_(form.department_ids.data or [])).all()
            if not file_rec.visible_departments:
                os.remove(file_path)
                flash('可见范围为指定部门时，请至少选择一个部门', 'danger')
                return render_template('files/upload.html', form=form)
        db.session.add(file_rec)
        db.session.commit()
        flash('文件上传成功', 'success')
        return redirect(url_for('files.index'))
    return render_template('files/upload.html', form=form)


def _is_previewable(ext: str) -> bool:
    """是否支持在线预览（图片/PDF 内联；文本/表格/Word/Excel 内容解析）。"""
    return (ext or '').lower() in current_app.config['PREVIEW_EXTENSIONS']


def _safe_file_path(file_rec) -> str:
    """按磁盘存储名定位文件，禁止路径穿越（存储名本应为 uuid + 扩展名）。"""
    folder = os.path.realpath(current_app.config['UPLOAD_FOLDER'])
    path = os.path.realpath(os.path.join(folder, os.path.basename(file_rec.stored_filename)))
    if os.path.commonpath([folder, path]) != folder:
        abort(400)
    return path


def _visible_file_or_403(file_id):
    """预览/下载共用：未删除 + 可见范围校验。"""
    file_rec = db.get_or_404(FactoryFile, file_id)
    if not file_rec.is_active or not file_rec.can_view(current_user):
        abort(403)
    return file_rec


@bp.route('/<int:file_id>/preview')
@login_required
@permission_required('files.view')
def preview(file_id):
    """统一在线预览页：图片/PDF 内联原始字节，其余格式按类型解析展示。"""
    file_rec = _visible_file_or_403(file_id)
    ext = (file_rec.file_ext or '').lower()
    if not _is_previewable(ext):
        # 旧版 Office 二进制格式给出明确提示，其余非文档格式直接下载
        if ext in UNSUPPORTED_OFFICE:
            return render_template('files/preview.html', file_rec=file_rec,
                                   preview={'kind': 'unsupported', 'message': LEGACY_HINT})
        return redirect(url_for('files.download', file_id=file_id))
    file_path = _safe_file_path(file_rec)
    preview_ctx = build_preview(file_rec, file_path)
    if preview_ctx['kind'] in ('image', 'pdf'):
        if not os.path.exists(file_path):
            flash('文件已丢失，请联系管理员', 'danger')
            return redirect(url_for('files.index'))
        preview_ctx['preview_url'] = url_for('files.preview_file', file_id=file_id)
    return render_template('files/preview.html', file_rec=file_rec, preview=preview_ctx)


@bp.route('/<int:file_id>/preview_file')
@login_required
@permission_required('files.view')
def preview_file(file_id):
    """仅图片/PDF 内联返回原始字节流（供 <img>/<iframe> 引用）。"""
    file_rec = _visible_file_or_403(file_id)
    if preview_kind(file_rec.file_ext) not in ('image', 'pdf'):
        return redirect(url_for('files.download', file_id=file_id))
    file_path = _safe_file_path(file_rec)
    if not os.path.exists(file_path):
        abort(404)
    return send_file(file_path, as_attachment=False,
                     mimetype=None, download_name=file_rec.original_filename)


@bp.route('/<int:file_id>/download')
@login_required
@permission_required('files.view')
def download(file_id):
    """下载文件（越权返回 403）。"""
    file_rec = _visible_file_or_403(file_id)
    file_path = _safe_file_path(file_rec)
    if not os.path.exists(file_path):
        flash('文件已丢失，请联系管理员', 'danger')
        return redirect(url_for('files.index'))
    return send_file(file_path, as_attachment=True, download_name=file_rec.original_filename)


@register_bulk_delete('file', permission='files.manage', label='文件')
def _delete_file(file_id):
    """文件软删除统一 handler：页面/下载隐藏，磁盘文件保留，回收站可恢复。"""
    file_rec = db.get_or_404(FactoryFile, file_id)
    name = file_rec.name
    mark_deleted(file_rec, module='files', target_type='file',
                 summary='删除文件「%s」，可在回收站恢复' % name)
    return True, '文件「%s」已删除，可在回收站恢复' % name


@bp.route('/<int:file_id>/delete', methods=['POST'])
@login_required
@permission_required('files.manage')
def file_delete(file_id):
    """软删除文件：单条入口，与批量删除共用 _delete_file。"""
    ok, message = _delete_file(file_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('files.index'))


@bp.route('/<int:file_id>/purge', methods=['POST'])
@login_required
@permission_required('files.manage')
def file_purge(file_id):
    """兼容旧入口：与 /delete 同为软删除，磁盘文件保留。"""
    return file_delete(file_id)


@bp.route('/categories/new', methods=['POST'])
@login_required
@permission_required('files.manage')
def category_new():
    """新增分类。"""
    form = FileCategoryForm()
    fill_file_category_choices(form)
    if form.validate_on_submit():
        db.session.add(FileCategory(name=form.name.data.strip(),
                                    parent_id=form.parent_id.data or None))
        db.session.commit()
        flash('分类创建成功', 'success')
    else:
        flash('表单校验失败', 'danger')
    return redirect(url_for('files.index'))


@bp.route('/categories/<int:cat_id>/edit', methods=['POST'])
@login_required
@permission_required('files.manage')
def category_edit(cat_id):
    """编辑分类。"""
    cat = db.get_or_404(FileCategory, cat_id)
    form = FileCategoryForm(obj=cat)
    fill_file_category_choices(form, exclude_id=cat.id)
    if form.validate_on_submit():
        cat.name = form.name.data.strip()
        cat.parent_id = form.parent_id.data or None
        db.session.commit()
        flash('分类已保存', 'success')
    else:
        flash('表单校验失败', 'danger')
    return redirect(url_for('files.index'))


@register_bulk_delete('file_category', permission='files.manage', label='文件分类')
def _delete_category(cat_id):
    """分类软删除统一 handler：存在未删除子分类或文件时拒绝。"""
    cat = db.get_or_404(FileCategory, cat_id)
    if any(not c.is_deleted for c in cat.children):
        return False, '该分类下存在子分类，无法删除'
    if any(not f.is_deleted for f in cat.files):
        return False, '该分类下存在文件，无法删除'
    name = cat.name
    mark_deleted(cat, module='files', target_type='file_category',
                 summary='删除文件分类「%s」，可在回收站恢复' % name)
    return True, '分类「%s」已删除，可在回收站恢复' % name


@bp.route('/categories/<int:cat_id>/delete', methods=['POST'])
@login_required
@permission_required('files.manage')
def category_delete(cat_id):
    """软删除文件分类：单条入口，与批量删除共用 _delete_category。"""
    ok, message = _delete_category(cat_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('files.index'))


@bp.route('/categories/<int:cat_id>/purge', methods=['POST'])
@login_required
@permission_required('files.manage')
def category_purge(cat_id):
    """兼容旧入口：与 /delete 同为软删除。"""
    return category_delete(cat_id)
