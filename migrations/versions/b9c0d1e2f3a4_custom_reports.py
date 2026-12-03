"""自定义报表：custom_reports 报表定义表。

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
"""
from alembic import op
import sqlalchemy as sa

revision = 'b9c0d1e2f3a4'
down_revision = 'a8b9c0d1e2f3'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if 'custom_reports' in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        'custom_reports',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False, server_default=''),
        sa.Column('base_table', sa.String(length=64), nullable=False),
        sa.Column('joins_json', sa.Text(), nullable=False),
        sa.Column('fields_json', sa.Text(), nullable=False),
        sa.Column('filters_json', sa.Text(), nullable=False),
        sa.Column('sorts_json', sa.Text(), nullable=False),
        sa.Column('max_rows', sa.Integer(), nullable=False, server_default='1000'),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index('ix_custom_reports_is_deleted', 'custom_reports', ['is_deleted'])


def downgrade():
    op.drop_table('custom_reports')
