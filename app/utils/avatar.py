"""头像统一口径：存储目录、文件名白名单、默认头像与展示 URL。

约定：
- 头像文件单独存放于 data/avatars，不进文件管理的 data/uploads；
- 数据库只存磁盘文件名（uuid4 + 扩展名），不存绝对路径，便于迁移；
- 读取走 /auth/avatar/<filename> 登录后才可访问，文件名严格白名单防穿越；
- 任何用户（含历史数据无头像）都能拿到可用的展示 URL，模板无需判空。
"""
import os
import re

from flask import current_app, has_request_context, url_for

# 允许的头像格式（与上传控件 accept 保持一致）
AVATAR_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}

# 磁盘文件名由 uuid4().hex + 扩展名生成，绝不接受用户原始文件名参与路径拼接
AVATAR_FILENAME_RE = re.compile(r'^[0-9a-f]{32}\.(?:png|jpe?g|gif|webp)$', re.IGNORECASE)

# 默认头像为本地静态资源，离线可用、不依赖外部 CDN
DEFAULT_AVATAR_FILENAME = 'avatar-default.svg'


def avatar_folder() -> str:
    """当前应用的头像存储目录（可通过 AVATAR_FOLDER 环境变量覆盖）。"""
    return current_app.config['AVATAR_FOLDER']


def is_avatar_filename(filename: str) -> bool:
    """是否为合法的头像磁盘文件名（同时阻断路径穿越与非图片扩展名）。"""
    return bool(filename) and bool(AVATAR_FILENAME_RE.fullmatch(filename))


def default_avatar_url() -> str:
    """默认头像 URL（本地 SVG，无外部依赖）。"""
    if has_request_context():
        return url_for('static', filename=DEFAULT_AVATAR_FILENAME)
    # 后台任务/离线脚本无请求上下文时，端点路径固定，直接返回站内相对路径
    return '/static/' + DEFAULT_AVATAR_FILENAME


def avatar_url(user=None) -> str:
    """用户头像 URL：无头像 / 历史脏数据一律回退默认头像。"""
    if user is not None:
        filename = getattr(user, 'avatar', None)
        if is_avatar_filename(filename):
            if has_request_context():
                return url_for('auth.avatar', filename=filename)
            return '/auth/avatar/' + filename
    return default_avatar_url()


def avatar_path(filename: str) -> str:
    """拼出头像磁盘绝对路径（调用方须先用 is_avatar_filename 校验）。"""
    return os.path.join(avatar_folder(), os.path.basename(filename))
