"""角色权限路由：角色 CRUD + 权限勾选矩阵 + 权限点总览。"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app import db
from app.forms.rbac import RoleForm, fill_role_choices
from app.models.rbac import Role
from app.services.bulk_delete_service import register_bulk_delete
from app.services.soft_delete_service import mark_deleted
from app.utils.delete_guard import find_references, format_references
from app.utils.pagination import paginate_latest
from app.utils.permissions import PERMISSION_REGISTRY, permission_required

bp = Blueprint('rbac', __name__, url_prefix='/rbac')


@bp.route('/roles')
@login_required
@permission_required('rbac.manage')
def role_list():
    """角色列表。"""
    pagination = paginate_latest(Role.query, Role)
    return render_template('rbac/role_list.html', pagination=pagination)


@bp.route('/roles/new', methods=['GET', 'POST'])
@login_required
@permission_required('rbac.manage')
def role_new():
    """新建角色 + 权限勾选矩阵。"""
    form = RoleForm()
    fill_role_choices(form)
    if form.validate_on_submit():
        if Role.query.filter_by(code=form.code.data.strip()).first():
            flash('角色编码已存在', 'danger')
            return render_template('rbac/role_form.html', form=form, title='新建角色',
                                   registry=PERMISSION_REGISTRY)
        role = Role(
            code=form.code.data.strip(),
            name=form.name.data.strip(),
            is_builtin=False,
            remark=form.remark.data or '',
        )
        role.permissions = _resolve_permissions(form.permissions.data)
        db.session.add(role)
        db.session.commit()
        flash('角色创建成功', 'success')
        return redirect(url_for('rbac.role_list'))
    return render_template('rbac/role_form.html', form=form, title='新建角色',
                           registry=PERMISSION_REGISTRY)


@bp.route('/roles/<int:role_id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('rbac.manage')
def role_edit(role_id):
    """编辑角色（含权限矩阵）。"""
    role = db.get_or_404(Role, role_id)
    form = RoleForm(obj=role)
    fill_role_choices(form)
    if request.method == 'GET':
        form.permissions.data = [p.code for p in role.permissions]
    if form.validate_on_submit():
        exist = Role.query.filter(Role.code == form.code.data.strip(),
                                  Role.id != role.id).first()
        if exist:
            flash('角色编码已存在', 'danger')
            return render_template('rbac/role_form.html', form=form, title='编辑角色',
                                   target=role, registry=PERMISSION_REGISTRY)
        role.code = form.code.data.strip()
        role.name = form.name.data.strip()
        role.remark = form.remark.data or ''
        role.permissions = _resolve_permissions(form.permissions.data)
        db.session.commit()
        flash('角色已保存', 'success')
        return redirect(url_for('rbac.role_list'))
    return render_template('rbac/role_form.html', form=form, title='编辑角色',
                           target=role, registry=PERMISSION_REGISTRY)


@register_bulk_delete('role', permission='rbac.manage', label='角色')
def _delete_role(role_id):
    """角色软删除统一 handler：单条路由与批量删除共用。"""
    role = db.get_or_404(Role, role_id)
    if role.is_builtin:
        return False, '内置角色不能删除'
    refs = find_references(role)
    active_users = [u for u in role.users if not u.is_deleted]
    if active_users:
        refs['users'] = len(active_users)
    if refs:
        return False, '角色「%s」仍被 %s 引用，不能删除' % (
            role.name, format_references(refs))
    name = role.name
    mark_deleted(role, module='rbac', target_type='role',
                 summary='删除角色「%s」，可在回收站恢复' % name)
    return True, '角色「%s」已删除，可在系统管理→回收站恢复' % name


@bp.route('/roles/<int:role_id>/delete', methods=['POST'])
@login_required
@permission_required('rbac.manage')
def role_delete(role_id):
    """软删除角色：内置角色或有用户持有时拒绝，可从回收站恢复。"""
    ok, message = _delete_role(role_id)
    flash(message, 'success' if ok else 'danger')
    return redirect(url_for('rbac.role_list'))


@bp.route('/permissions')
@login_required
@permission_required('rbac.manage')
def permission_list():
    """权限点总览（只读，来自注册表）。"""
    return render_template('rbac/permission_list.html', registry=PERMISSION_REGISTRY)


def _resolve_permissions(codes):
    """把权限码列表解析为 Permission 对象列表（过滤非法码）。"""
    from app.models.rbac import Permission
    if not codes:
        return []
    return Permission.query.filter(Permission.code.in_(codes)).all()
