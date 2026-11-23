"""盘点与调拨：盘点单/盘点明细/调拨单三表，复用已有 warehouse.stocktake 权限。

Revision ID: 5f6a7b8c9d0e1
Revises: 4e5f6a7b8c9d0
"""
from alembic import op
import sqlalchemy as sa

revision = '5f6a7b8c9d0e1'
down_revision = '4e5f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'stocktakings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('taking_no', sa.String(32), nullable=False),
        sa.Column('warehouse_id', sa.Integer(), nullable=False),
        sa.Column('taking_date', sa.Date(), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='draft'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.UniqueConstraint('taking_no', name='uq_stocktaking_no'),
    )
    op.create_index('ix_stocktaking_no', 'stocktakings', ['taking_no'])
    op.create_index('ix_stocktakings_is_deleted', 'stocktakings', ['is_deleted'])

    op.create_table(
        'stocktaking_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('taking_id', sa.Integer(), nullable=False),
        sa.Column('material_id', sa.Integer(), nullable=False),
        sa.Column('material_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('book_qty', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('actual_qty', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('diff_qty', sa.Integer(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['taking_id'], ['stocktakings.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id']),
    )
    op.create_index('ix_stocktaking_items_taking', 'stocktaking_items', ['taking_id'])

    op.create_table(
        'stock_transfers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('transfer_no', sa.String(32), nullable=False),
        sa.Column('from_wh_id', sa.Integer(), nullable=False),
        sa.Column('to_wh_id', sa.Integer(), nullable=False),
        sa.Column('material_id', sa.Integer(), nullable=False),
        sa.Column('material_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_id', sa.Integer(), nullable=True),
        sa.Column('unit_name', sa.String(32), nullable=False, server_default=''),
        sa.Column('factor', sa.Float(), nullable=True),
        sa.Column('input_quantity', sa.Integer(), nullable=True),
        sa.Column('transfer_date', sa.Date(), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='draft'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['from_wh_id'], ['warehouses.id']),
        sa.ForeignKeyConstraint(['to_wh_id'], ['warehouses.id']),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id']),
        sa.ForeignKeyConstraint(['unit_id'], ['units.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.UniqueConstraint('transfer_no', name='uq_stock_transfer_no'),
    )
    op.create_index('ix_stock_transfer_no', 'stock_transfers', ['transfer_no'])
    op.create_index('ix_stock_transfers_is_deleted', 'stock_transfers', ['is_deleted'])


def downgrade():
    op.drop_table('stock_transfers')
    op.drop_table('stocktaking_items')
    op.drop_table('stocktakings')
