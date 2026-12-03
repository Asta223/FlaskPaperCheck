"""密码安全与登录失败机制：users 增加改密时间、失败计数、锁定时间与最近登录信息。

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1

只增加可空/带默认值列，存量数据自动兼容；密码哈希算法升级在下次成功登录时透明完成。
"""
from alembic import op
import sqlalchemy as sa

revision = 'f7a8b9c0d1e2'
down_revision = 'e6f7a8b9c0d1'
branch_labels = None
depends_on = None

COLUMNS = (
    ('password_changed_at', sa.DateTime(), 'nullable=True'),
    ('failed_login_count', sa.Integer(), "nullable=False, server_default='0'"),
    ('locked_until', sa.DateTime(), 'nullable=True'),
    ('last_login_at', sa.DateTime(), 'nullable=True'),
    ('last_login_ip', sa.String(length=64), 'nullable=True'),
)


def upgrade():
    bind = op.get_bind()
    existing = {col['name'] for col in sa.inspect(bind).get_columns('users')}
    for name, coltype, _ in COLUMNS:
        if name not in existing:
            op.add_column('users', sa.Column(name, coltype,
                                             nullable=(name in ('password_changed_at',
                                                                'locked_until',
                                                                'last_login_at',
                                                                'last_login_ip')),
                                             server_default=('0' if name == 'failed_login_count'
                                                             else None)))


def downgrade():
    bind = op.get_bind()
    existing = {col['name'] for col in sa.inspect(bind).get_columns('users')}
    for name, _, _ in reversed(COLUMNS):
        if name in existing:
            op.drop_column('users', name)
