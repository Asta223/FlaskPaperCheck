"""成本核算：成本参数表 + 成本记录表 + 2 个权限点。

Revision ID: 2c3d4e5f6071
Revises: 1b2c3d4e5f60
"""
from alembic import op
import sqlalchemy as sa

revision = '2c3d4e5f6071'
down_revision = '1b2c3d4e5f60'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'cost_configs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('labor_rate', sa.Numeric(10, 2), nullable=False, server_default='0'),
        sa.Column('remark', sa.String(255), nullable=False, server_default=''),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id']),
    )
    op.create_table(
        'cost_records',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('scope', sa.String(16), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=False),
        sa.Column('target_name', sa.String(128), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('material_cost', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('labor_cost', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('total_cost', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('unit_cost', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('missing_price', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('calculated_by', sa.Integer(), nullable=True),
        sa.Column('calculated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['calculated_by'], ['users.id']),
    )
    op.create_index('ix_cost_record_target', 'cost_records', ['scope', 'target_id'])
    op.create_index('ix_cost_records_is_deleted', 'cost_records', ['is_deleted'])


def downgrade():
    op.drop_table('cost_records')
    op.drop_table('cost_configs')
