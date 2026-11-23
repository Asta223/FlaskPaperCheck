"""独立质检：质检单表 + 检验项目明细表 + 2 个权限点。

Revision ID: 4e5f6a7b8c9d0
Revises: 3d4e5f607182
"""
from alembic import op
import sqlalchemy as sa

revision = '4e5f6a7b8c9d0'
down_revision = '3d4e5f607182'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'inspection_orders',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('inspection_no', sa.String(32), nullable=False),
        sa.Column('type', sa.String(8), nullable=False, server_default='iqc'),
        sa.Column('source_type', sa.String(16), nullable=False, server_default='other'),
        sa.Column('source_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('material_id', sa.Integer(), nullable=True),
        sa.Column('material_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('product_id', sa.Integer(), nullable=True),
        sa.Column('product_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('work_order_id', sa.Integer(), nullable=True),
        sa.Column('supplier_id', sa.Integer(), nullable=True),
        sa.Column('inspection_date', sa.Date(), nullable=False),
        sa.Column('result', sa.String(10), nullable=False, server_default='pending'),
        sa.Column('inspector_id', sa.Integer(), nullable=True),
        sa.Column('defect_reason_id', sa.Integer(), nullable=True),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id']),
        sa.ForeignKeyConstraint(['product_id'], ['products.id']),
        sa.ForeignKeyConstraint(['work_order_id'], ['work_orders.id']),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id']),
        sa.ForeignKeyConstraint(['inspector_id'], ['users.id']),
        sa.ForeignKeyConstraint(['defect_reason_id'], ['defect_reasons.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.UniqueConstraint('inspection_no', name='uq_inspection_no'),
    )
    op.create_index('ix_inspection_order_no', 'inspection_orders', ['inspection_no'])
    op.create_index('ix_inspection_type_result', 'inspection_orders', ['type', 'result'])
    op.create_index('ix_inspection_orders_is_deleted', 'inspection_orders', ['is_deleted'])

    op.create_table(
        'inspection_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('inspection_id', sa.Integer(), nullable=False),
        sa.Column('item_name', sa.String(128), nullable=False),
        sa.Column('standard', sa.String(255), nullable=False, server_default=''),
        sa.Column('measured', sa.String(255), nullable=False, server_default=''),
        sa.Column('result', sa.String(8), nullable=False, server_default='pending'),
        sa.Column('remark', sa.String(255), nullable=False, server_default=''),
        sa.ForeignKeyConstraint(['inspection_id'], ['inspection_orders.id'],
                                ondelete='CASCADE'),
    )
    op.create_index('ix_inspection_items_order', 'inspection_items', ['inspection_id'])


def downgrade():
    op.drop_table('inspection_items')
    op.drop_table('inspection_orders')
