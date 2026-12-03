"""200 并发性能优化：为高频查询字段补索引（幂等，重复执行无副作用）。

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a4b5

只新增普通索引，不碰唯一索引与外键，兼容 MySQL 5.5。
"""
from alembic import op
import sqlalchemy as sa

revision = 'd1e2f3a4b5c6'
down_revision = 'c0d1e2f3a4b5'
branch_labels = None
depends_on = None

INDEXES = (
    ('ix_users_username', 'users', ['username']),
    ('ix_users_created_at', 'users', ['created_at']),
    ('ix_work_orders_status_created', 'work_orders', ['status', 'created_at']),
    ('ix_work_orders_created_at', 'work_orders', ['created_at']),
    ('ix_materials_code', 'materials', ['code']),
    ('ix_materials_name', 'materials', ['name']),
    ('ix_attendance_user_date', 'attendance_records', ['user_id', 'work_date']),
    ('ix_stock_documents_created', 'stock_documents', ['created_at']),
    ('ix_sales_orders_status_created', 'sales_orders', ['status', 'created_at']),
    ('ix_purchase_orders_status_created', 'purchase_orders', ['status', 'created_at']),
    ('ix_inspection_orders_created', 'inspection_orders', ['created_at']),
    ('ix_leave_requests_applicant_status', 'leave_requests', ['applicant_id', 'status']),
    ('ix_overtime_requests_applicant_status', 'overtime_requests', ['applicant_id', 'status']),
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    for name, table, columns in INDEXES:
        if table not in tables:
            continue
        existing = {index['name'] for index in inspector.get_indexes(table)}
        if name not in existing:
            try:
                op.create_index(name, table, columns)
            except (sa.exc.OperationalError, sa.exc.ProgrammingError):
                pass


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for name, table, _ in reversed(INDEXES):
        if table in inspector.get_table_names():
            if name in {index['name'] for index in inspector.get_indexes(table)}:
                op.drop_index(name, table_name=table)
