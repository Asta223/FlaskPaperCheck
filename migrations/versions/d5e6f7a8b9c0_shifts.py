"""多班次迁移：新增 shifts 表、users.shift_id，种子白班/夜班并回填。

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9

不新增权限点（复用 system.attendance.manage）；attendance_configs 保留兼容。
"""
from alembic import op
import sqlalchemy as sa

revision = 'd5e6f7a8b9c0'
down_revision = 'c4d5e6f7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()

    if 'shifts' not in tables:
        op.create_table(
            'shifts',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('name', sa.String(length=32), nullable=False, comment='班次名称'),
            sa.Column('code', sa.String(length=32), nullable=False, comment='班次编码'),
            sa.Column('start_time', sa.String(length=5), nullable=False, server_default='09:00'),
            sa.Column('end_time', sa.String(length=5), nullable=False, server_default='18:00'),
            sa.Column('late_grace_min', sa.Integer(), nullable=False, server_default='15'),
            sa.Column('early_grace_min', sa.Integer(), nullable=False, server_default='15'),
            # MySQL 5.5 不允许 TEXT 列带默认值，由 INSERT/模型提供
            sa.Column('rest_ranges', sa.Text(), nullable=False),
            sa.Column('is_cross_day', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )
        # MySQL 5.5 复合唯一索引会被外键借用，这里只建普通索引保证查询性能；
        # 编码唯一性由应用层校验（软删记录不占编码）
        op.create_index('ix_shifts_code', 'shifts', ['code'])
        op.create_index('ix_shifts_is_deleted', 'shifts', ['is_deleted'])

    # users.shift_id：SQLite 用 ALTER，MySQL 同样支持
    cols = {c['name'] for c in sa.inspect(bind).get_columns('users')}
    if 'shift_id' not in cols:
        op.add_column('users', sa.Column('shift_id', sa.Integer(), nullable=True,
                                        comment='所属班次，空=默认白班'))

    from_dual = ' FROM DUAL' if bind.dialect.name == 'mysql' else ''
    # 种子白班/夜班：已存在则不插入（不覆盖管理员改过的值）
    op.execute(
        "INSERT INTO shifts "
        "(name, code, start_time, end_time, late_grace_min, early_grace_min, "
        "rest_ranges, is_cross_day, is_deleted, created_at, updated_at) "
        "SELECT '白班', 'day', '09:00', '18:00', 15, 15, "
        "'[{\"start\":\"12:00\",\"end\":\"13:00\"}]', 0, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP"
        + from_dual + " WHERE NOT EXISTS (SELECT 1 FROM shifts WHERE code = 'day')")
    op.execute(
        "INSERT INTO shifts "
        "(name, code, start_time, end_time, late_grace_min, early_grace_min, "
        "rest_ranges, is_cross_day, is_deleted, created_at, updated_at) "
        "SELECT '夜班', 'night', '22:00', '06:00', 15, 15, "
        "'[{\"start\":\"00:00\",\"end\":\"00:30\"}]', 1, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP"
        + from_dual + " WHERE NOT EXISTS (SELECT 1 FROM shifts WHERE code = 'night')")

    # 回填：所有未指定班次的用户指向白班（MySQL/SQLite 均支持子查询）
    op.execute(
        "UPDATE users SET shift_id = (SELECT id FROM shifts WHERE code = 'day' LIMIT 1) "
        "WHERE shift_id IS NULL")


def downgrade():
    op.execute("UPDATE users SET shift_id = NULL")
    op.drop_column('users', 'shift_id')
    op.drop_table('shifts')
