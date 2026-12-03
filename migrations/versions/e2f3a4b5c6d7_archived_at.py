"""数据归档：8 张终态业务表增加 archived_at 列。

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6

归档行不删除、不改动业务状态，只是默认从查询中排除。
"""
from alembic import op
import sqlalchemy as sa

revision = 'e2f3a4b5c6d7'
down_revision = 'd1e2f3a4b5c6'
branch_labels = None
depends_on = None

TABLES = (
    'work_orders', 'sales_orders', 'purchase_orders', 'inspection_orders',
    'leave_requests', 'overtime_requests', 'salary_records', 'attendance_records',
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in TABLES:
        if table not in inspector.get_table_names():
            continue
        columns = {col['name'] for col in inspector.get_columns(table)}
        indexes = {index['name'] for index in inspector.get_indexes(table)}
        if 'archived_at' not in columns:
            op.add_column(table, sa.Column('archived_at', sa.DateTime(), nullable=True))
        index_name = 'ix_%s_archived_at' % table
        if index_name not in indexes:
            try:
                op.create_index(index_name, table, ['archived_at'])
            except (sa.exc.OperationalError, sa.exc.ProgrammingError):
                pass


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in reversed(TABLES):
        if table not in inspector.get_table_names():
            continue
        indexes = {index['name'] for index in inspector.get_indexes(table)}
        index_name = 'ix_%s_archived_at' % table
        if index_name in indexes:
            op.drop_index(index_name, table_name=table)
        if 'archived_at' in {col['name'] for col in inspector.get_columns(table)}:
            op.drop_column(table, 'archived_at')
