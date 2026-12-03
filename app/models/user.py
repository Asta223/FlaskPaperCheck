"""用户模型 + 用户-角色关联表。"""
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app import db, login_manager
from app.models.mixins import SoftDeleteMixin
from app.utils.time_utils import now

# 用户-角色 多对多关联表
user_roles = db.Table(
    'user_roles',
    db.Column('user_id', db.Integer, db.ForeignKey('users.id'), primary_key=True),
    db.Column('role_id', db.Integer, db.ForeignKey('roles.id'), primary_key=True),
)


class User(UserMixin, SoftDeleteMixin, db.Model):
    """员工账号：既是登录主体，也是人员档案（工号/部门/岗位/入职离职）。"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    # 唯一性由业务层只校验未删除记录（软删记录仍占库，故不放数据库唯一约束）
    username = db.Column(db.String(64), nullable=False, comment='登录名')
    employee_no = db.Column(db.String(32), nullable=False, comment='工号')
    name = db.Column(db.String(64), nullable=False, comment='真实姓名')
    email = db.Column(db.String(120), nullable=True, comment='邮箱，可空')
    phone = db.Column(db.String(20), nullable=True, comment='手机号，可空')
    avatar = db.Column(db.String(128), nullable=True,
                       comment='头像磁盘文件名（uuid+扩展名，存 data/avatars；空则用默认头像）')
    password_hash = db.Column(db.String(256), nullable=False, comment='密码哈希')
    position = db.Column(db.String(64), nullable=True, comment='岗位')
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True,
                              comment='单部门归属，可空')
    shift_id = db.Column(db.Integer, db.ForeignKey('shifts.id'), nullable=True,
                         comment='所属班次，空=按默认白班判定')
    hire_date = db.Column(db.Date, nullable=True, comment='入职日期')
    leave_date = db.Column(db.Date, nullable=True, comment='离职日期')
    is_active = db.Column(db.Boolean, nullable=False, default=True, comment='离职=停用')
    created_at = db.Column(db.DateTime, nullable=False, default=now, comment='创建时间')

    # 密码安全：哈希算法升级为 scrypt；记录最近一次改密时间用于有效期策略
    password_changed_at = db.Column(db.DateTime, nullable=True, comment='最近一次修改密码时间')
    # 登录失败机制：连续失败达到阈值后临时锁定，成功后清零
    failed_login_count = db.Column(db.Integer, nullable=False, default=0, comment='连续登录失败次数')
    locked_until = db.Column(db.DateTime, nullable=True, comment='账号临时锁定截止时间')
    last_login_at = db.Column(db.DateTime, nullable=True, comment='最近一次成功登录时间')
    last_login_ip = db.Column(db.String(64), nullable=True, comment='最近一次成功登录 IP')

    department = db.relationship('Department', backref='employees', foreign_keys=[department_id])
    shift = db.relationship('Shift', backref='employees', foreign_keys=[shift_id])
    roles = db.relationship('Role', secondary=user_roles, backref='users', lazy='select')

    def set_password(self, raw_password: str, validate: bool = True,
                     touch_changed_at: bool = True) -> None:
        """设置密码：scrypt 哈希存储 + 弱密码校验 + 记录改密时间。

        种子脚本用 ``validate=False`` 保留历史初始口令（首登必须改密）；
        其它业务入口一律走默认校验，避免新建弱口令。
        """
        if validate:
            from app.utils.password_policy import validate_password
            validate_password(raw_password, self)
        self.password_hash = generate_password_hash(raw_password, method='scrypt')
        # 哈希算法透明升级不算「用户改密」，不能刷新有效期计时
        if touch_changed_at:
            self.password_changed_at = now()

    def check_password(self, raw_password: str) -> bool:
        """校验密码；旧 PBKDF2 哈希仍然兼容。"""
        return check_password_hash(self.password_hash, raw_password)

    def needs_password_rehash(self) -> bool:
        """旧算法哈希需要在下次成功登录时透明升级为 scrypt。"""
        return not self.password_hash.startswith('scrypt:')

    def is_locked(self) -> bool:
        """账号是否处于登录失败锁定状态。"""
        if not self.locked_until:
            return False
        return self.locked_until > now()

    def register_failed_login(self, max_attempts: int = 5,
                              lock_minutes: int = 15) -> bool:
        """登记一次登录失败；达到阈值则锁定，返回本次是否触发锁定。"""
        from datetime import timedelta
        self.failed_login_count = (self.failed_login_count or 0) + 1
        if self.failed_login_count >= max_attempts:
            self.locked_until = now() + timedelta(minutes=lock_minutes)
            return True
        return False

    def register_successful_login(self, ip: str = '') -> None:
        """登录成功：清零失败计数与锁定、记录时间与 IP。"""
        self.failed_login_count = 0
        self.locked_until = None
        self.last_login_at = now()
        self.last_login_ip = (ip or '')[:64]

    def has_role(self, code: str) -> bool:
        """是否持有指定编码的角色。"""
        return any(role.code == code for role in self.roles)

    def display_name(self) -> str:
        """展示名：真实姓名优先，其次登录名。"""
        return self.name or self.username

    def __repr__(self) -> str:
        return '<User %s %s>' % (self.employee_no, self.username)


@login_manager.user_loader
def load_user(user_id):
    """Flask-Login 用户加载器。"""
    return db.session.get(User, int(user_id))
