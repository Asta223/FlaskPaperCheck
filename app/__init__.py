"""应用工厂：初始化扩展、注册全部蓝图、注入模板上下文（权限菜单/时间过滤器）。"""
import os

from flask import Flask, render_template, request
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
    from app.routes import attendance, auth, chat, cost, data_import, files, help, hr, main, \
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

    # 加载模型包（迁移自动发现 + user_loader 绑定）
    from app import models  # noqa: F401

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
            menu = get_current_menu(current_user)
        from app.forms.unit import unit_name_choices
        from app.utils.avatar import avatar_url, default_avatar_url
        return {'current_menu': menu, 'static_version': app.config['STATIC_VERSION'],
                'unit_name_choices': unit_name_choices,
                'avatar_url': avatar_url, 'default_avatar_url': default_avatar_url}

    # 模板过滤器：时间/日期格式化（YYYY-MM-DD HH:mm / YYYY-MM-DD）
    from app.utils.time_utils import fmt_date, fmt_dt
    app.add_template_filter(fmt_dt, 'fmt_dt')
    app.add_template_filter(fmt_date, 'fmt_date')

    # 模板过滤器：返回用户权限码集合（模板中 'xxx' in user|perm_codes 判断）
    from app.utils.permissions import get_user_permission_codes
    app.add_template_filter(get_user_permission_codes, 'perm_codes')

    return app
