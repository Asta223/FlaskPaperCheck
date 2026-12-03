"""考勤班次配置迁移。

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8

新增单例 attendance_configs 表并写入默认班次，同时注册「考勤班次设置」权限点。
"""
from alembic import op
import sqlalchemy as sa

revision = 'c4d5e6f7a8b9'
down_revision = 'b3c4d5e6f7a8'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # MySQL DDL 非事务：中途失败重试时表可能已存在，跳过建表继续补齐数据
    if 'attendance_configs' not in sa.inspect(bind).get_table_names():
        op.create_table(
            'attendance_configs',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column('shift_start', sa.String(length=5), nullable=False,
                      server_default='09:00', comment='标准上班时间 HH:MM'),
            sa.Column('shift_end', sa.String(length=5), nullable=False,
                      server_default='18:00', comment='标准下班时间 HH:MM'),
            sa.Column('late_grace_min', sa.Integer(), nullable=False,
                      server_default='15', comment='签到宽限分钟'),
            sa.Column('early_grace_min', sa.Integer(), nullable=False,
                      server_default='15', comment='签退宽限分钟'),
            # MySQL 5.5 不允许 DATETIME 的 now() 作为列默认值，改由模型/插入语句提供
            sa.Column('updated_at', sa.DateTime(), nullable=False,
                      comment='最后修改时间'),
        )
    # MySQL 5.5 的 SELECT 常量必须带 FROM DUAL；SQLite 不接受 DUAL
    from_dual = ' FROM DUAL' if bind.dialect.name == 'mysql' else ''
    op.execute(
        "INSERT INTO attendance_configs "
        "(id, shift_start, shift_end, late_grace_min, early_grace_min, updated_at) "
        "SELECT 1, '09:00', '18:00', 15, 15, CURRENT_TIMESTAMP" + from_dual + " "
        "WHERE NOT EXISTS (SELECT 1 FROM attendance_configs WHERE id = 1)")
    op.execute(
        "INSERT INTO permissions (code, name, module) "
        "SELECT 'system.attendance.manage', '考勤班次设置', '系统管理'" + from_dual + " "
        "WHERE NOT EXISTS (SELECT 1 FROM permissions "
        "WHERE code = 'system.attendance.manage')")


def downgrade():
    op.execute("DELETE FROM permissions WHERE code = 'system.attendance.manage'")
    op.drop_table('attendance_configs')
