"""应用工厂：初始化扩展、注册全部蓝图、注入模板上下文（权限菜单/时间过滤器）。"""
import os

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import LoginManager, current_user
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect

from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
csrf = CSRFProtect()


def create_app(config_class=Config):
    """创建并配置 Flask 应用（应用工厂模式）。"""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # 自定义 Jinja 环境：编译期把模板中文文本包成 t('...')，运行时按当前语言翻译
    from app.utils.i18n_jinja import I18nEnvironment
    app.jinja_environment = I18nEnvironment

    # 静态资源版本号：取 app.css 的修改时间，样式升级后 URL 自动变化，规避浏览器旧缓存
    css_path = os.path.join(app.root_path, 'static', 'app.css')
    app.config['STATIC_VERSION'] = int(os.path.getmtime(css_path)) if os.path.exists(css_path) else 1

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    login_manager.login_view = 'auth.login'
    login_manager.login_message = '请先登录'

    # 注册全部业务蓝图
    from app.routes import attendance, auth, chat, cost, data_import, files, help, hr, i18n, main, \
        material, payroll, production, purchase, quality, rbac, sales, stockops, system, warehouse
    app.register_blueprint(auth.bp)
    app.register_blueprint(main.bp)
    app.register_blueprint(hr.bp)
    app.register_blueprint(rbac.bp)
    app.register_blueprint(attendance.bp)
    app.register_blueprint(production.bp)
    app.register_blueprint(material.bp)
    app.register_blueprint(warehouse.bp)
    app.register_blueprint(files.bp)
    app.register_blueprint(chat.bp)
    app.register_blueprint(system.bp)
    app.register_blueprint(data_import.bp)
    app.register_blueprint(sales.bp)
    app.register_blueprint(purchase.bp)
    app.register_blueprint(cost.bp)
    app.register_blueprint(payroll.bp)
    app.register_blueprint(quality.bp)
    app.register_blueprint(stockops.bp)
    app.register_blueprint(help.bp)
    app.register_blueprint(i18n.bp)

    # 加载模型包（迁移自动发现 + user_loader 绑定）
    from app import models  # noqa: F401

    # 请求级语言：?lang=xx 优先并写入会话，供 t() 与语言切换入口使用
    from app.utils.i18n_context import current_lang, localize_menu, set_request_lang, t
    from app.utils.i18n_wtforms import patch_wtforms_i18n
    patch_wtforms_i18n()
    from app.services.config_i18n import config_text
    app.jinja_env.globals['tr'] = t
    app.add_template_filter(t, 'tr')
    # 配置数据只做整条精确匹配翻译，避免短词把人名/业务名拆开误伤
    app.jinja_env.globals['ct'] = config_text
    app.add_template_filter(config_text, 'ct')

    @app.before_request
    def resolve_language():
        set_request_lang()

    # 全局登录拦截：新增路由忘记加 @login_required 时也不会漏防；
    # 公开入口只放登录页、语言切换、静态资源与 favicon，聊天 API 必须登录后才能调用
    @app.before_request
    def require_login():
        if current_user.is_authenticated:
            return None
        if request.endpoint in ('auth.login', 'i18n.switch', 'static'):
            return None
        if request.path.startswith('/static/') or request.path == '/favicon.ico':
            return None
        if request.endpoint is None:  # 未匹配路由交给 404 错误页处理
            return None
        target = request.path
        if request.query_string:
            target += '?' + request.query_string.decode('utf-8', 'replace')
        flash('请先登录', 'warning')
        return redirect(url_for('auth.login', next=target))

    # 历史遗留凭证清理：旧版用 remember=True 写出的 remember_token（一年期）
    # 现已不再被 Flask-Login 读取（COOKIE_NAME 已改），这里主动删除浏览器残留，
    # 避免用户误以为还能「自动登录」，也防止凭证长期滞留。
    @app.after_request
    def purge_legacy_remember_cookie(response):
        if 'remember_token' in request.cookies:
            response.delete_cookie('remember_token', path='/')
        return response

    # 业务页面不做浏览器缓存：模板/权限调整后刷新即生效，避免看到旧表单
    @app.after_request
    def disable_page_cache(response):
        if not request.path.startswith('/static/'):
            response.headers['Cache-Control'] = 'no-store, must-revalidate'
        return response

    # 统一错误页
    @app.errorhandler(403)
    def forbidden(_error):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def page_not_found(_error):
        return render_template('errors/404.html'), 404

    # 模板上下文：按权限过滤后的左侧菜单
    from app.utils.menu import get_current_menu

    @app.context_processor
    def inject_base_context():
        menu = []
        if current_user.is_authenticated:
            menu = localize_menu(get_current_menu(current_user))
        from app.forms.unit import unit_name_choices
        from app.utils.avatar import avatar_url, default_avatar_url
        from app.models.i18n import LANGUAGE_LABELS, LANGUAGES
        return {'current_menu': menu, 'static_version': app.config['STATIC_VERSION'],
                'unit_name_choices': unit_name_choices,
                'avatar_url': avatar_url, 'default_avatar_url': default_avatar_url,
                'current_lang': current_lang(), 'languages': LANGUAGES,
                'language_labels': LANGUAGE_LABELS, 'tr': t}

    # 模板过滤器：时间/日期格式化（YYYY-MM-DD HH:mm / YYYY-MM-DD）
    from app.utils.time_utils import fmt_date, fmt_dt
    app.add_template_filter(fmt_dt, 'fmt_dt')
    app.add_template_filter(fmt_date, 'fmt_date')

    # 模板过滤器：返回用户权限码集合（模板中 'xxx' in user|perm_codes 判断）
    from app.utils.permissions import get_user_permission_codes
    app.add_template_filter(get_user_permission_codes, 'perm_codes')

    return app
