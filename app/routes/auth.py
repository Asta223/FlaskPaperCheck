"""认证路由：登录/登出/个人信息/修改密码/头像（自助注册已移除，账号由管理员创建）。"""
import os
import uuid

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_login import current_user, login_required, login_user, logout_user

from app import db
from app.forms.auth import AvatarForm, LoginForm, PasswordChangeForm
from app.models.user import User
from app.utils.avatar import (AVATAR_EXTENSIONS, avatar_folder, avatar_path, avatar_url,
                              is_avatar_filename)

bp = Blueprint('auth', __name__, url_prefix='/auth')


@bp.route('/login', methods=['GET', 'POST'])
def login():
    """登录（停用账号拒绝登录）。"""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data.strip()).first()
        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash('账号已停用，请联系管理员', 'danger')
                return render_template('login.html', form=form)
            login_user(user, remember=True)
            # P1-15：登录成功写操作日志（显式传 operator_id，此时登录态刚建立）
            from app.services.log_service import log_operation
            log_operation(module='auth', action='login', target_type='user',
                          target_id=user.id,
                          summary='%s 登录成功' % user.display_name(),
                          operator_id=user.id)
            db.session.commit()
            next_page = request.args.get('next')
            # 开放重定向防护：仅允许本站相对路径（拒绝 //evil.com、/\evil.com、绝对 URL）
            if (not next_page
                    or not next_page.startswith('/')
                    or next_page.startswith('//')
                    or next_page.startswith('/\\')):
                next_page = url_for('main.index')
            return redirect(next_page)
        flash('用户名或密码错误', 'danger')
    return render_template('login.html', form=form)


@bp.route('/logout')
@login_required
def logout():
    """登出。"""
    logout_user()
    return redirect(url_for('auth.login'))


@bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    """个人信息 + 上传头像 + 修改密码（form_type 区分同页两张表单）。"""
    form = PasswordChangeForm()
    avatar_form = AvatarForm()
    if request.method == 'POST':
        if request.form.get('form_type') == 'avatar':
            if avatar_form.validate_on_submit() and _save_avatar(avatar_form.avatar.data):
                return redirect(url_for('auth.profile'))
        elif form.validate_on_submit():
            if not current_user.check_password(form.old_password.data):
                flash('原密码错误', 'danger')
            else:
                current_user.set_password(form.new_password.data)
                db.session.commit()
                flash('密码修改成功', 'success')
                return redirect(url_for('auth.profile'))
    return render_template('profile.html', user=current_user, form=form,
                           avatar_form=avatar_form, profile_avatar_url=avatar_url(current_user))


def _save_avatar(upload) -> bool:
    """校验并保存头像：成功返回 True，失败写 flash 返回 False。"""
    if upload is None or not upload.filename:
        flash('请选择要上传的头像图片', 'danger')
        return False
    ext = os.path.splitext(upload.filename)[1].lower()
    if ext not in AVATAR_EXTENSIONS:
        flash('头像仅支持 PNG / JPG / GIF / WebP 格式', 'danger')
        return False
    upload.seek(0, os.SEEK_END)
    size_bytes = upload.tell()
    upload.seek(0)
    if size_bytes == 0:
        flash('头像文件为空，请重新选择', 'danger')
        return False
    if size_bytes > current_app.config['AVATAR_MAX_BYTES']:
        flash('头像图片不能超过 2MB', 'danger')
        return False

    stored_name = uuid.uuid4().hex + ext
    folder = avatar_folder()
    try:
        os.makedirs(folder, exist_ok=True)
        upload.save(avatar_path(stored_name))
    except OSError:
        flash('头像保存失败，请稍后重试', 'danger')
        return False

    old_name = current_user.avatar
    current_user.avatar = stored_name
    from app.services.log_service import log_operation
    log_operation(module='auth', action='update', target_type='user_avatar',
                  target_id=current_user.id, summary='上传个人头像')
    db.session.commit()
    # 旧头像在业务提交成功后才删除；删除失败不影响本次上传
    if is_avatar_filename(old_name):
        try:
            os.remove(avatar_path(old_name))
        except OSError:
            pass
    flash('头像上传成功', 'success')
    return True


@bp.route('/avatar/<path:filename>')
@login_required
def avatar(filename):
    """读取头像：仅登录用户可访问，文件名白名单校验阻断路径穿越。"""
    if not is_avatar_filename(filename):
        abort(404)
    full_path = avatar_path(filename)
    if not os.path.isfile(full_path):
        abort(404)
    return send_from_directory(avatar_folder(), filename, max_age=3600)
