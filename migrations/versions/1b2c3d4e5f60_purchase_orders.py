"""采购订单与收货单：4 张表 + 2 个权限点。

Revision ID: 1b2c3d4e5f60
Revises: 0a1b2c3d4e5f
"""
from alembic import op
import sqlalchemy as sa

revision = '1b2c3d4e5f60'
down_revision = '0a1b2c3d4e5f'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'purchase_orders',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('order_no', sa.String(32), nullable=False, unique=True),
        sa.Column('supplier_id', sa.Integer(), nullable=True),
        sa.Column('supplier_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('order_date', sa.Date(), nullable=True),
        sa.Column('delivery_date', sa.Date(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        sa.Column('total_amount', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
    )
    op.create_index('ix_purchase_orders_is_deleted', 'purchase_orders', ['is_deleted'])
    op.create_index('ix_purchase_orders_supplier', 'purchase_orders', ['supplier_id'])

    op.create_table(
        'purchase_order_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('material_id', sa.Integer(), nullable=False),
        sa.Column('material_name', sa.String(128), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('unit_price', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('amount', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('received_qty', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['order_id'], ['purchase_orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id']),
    )
    op.create_index('ix_po_item_order', 'purchase_order_items', ['order_id'])
    op.create_index('ix_po_item_material', 'purchase_order_items', ['material_id'])
    op.create_index('ix_purchase_order_items_is_deleted', 'purchase_order_items', ['is_deleted'])

    op.create_table(
        'purchase_receipts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('receipt_no', sa.String(32), nullable=False, unique=True),
        sa.Column('purchase_order_id', sa.Integer(), nullable=True),
        sa.Column('supplier_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('warehouse_id', sa.Integer(), nullable=False),
        sa.Column('receipt_date', sa.Date(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='draft'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['purchase_order_id'], ['purchase_orders.id']),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
    )
    op.create_index('ix_purchase_receipts_is_deleted', 'purchase_receipts', ['is_deleted'])
    op.create_index('ix_purchase_receipts_order', 'purchase_receipts', ['purchase_order_id'])

    op.create_table(
        'purchase_receipt_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('receipt_id', sa.Integer(), nullable=False),
        sa.Column('purchase_order_item_id', sa.Integer(), nullable=True),
        sa.Column('material_id', sa.Integer(), nullable=False),
        sa.Column('material_name', sa.String(128), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('unit_id', sa.Integer(), nullable=True),
        sa.Column('unit_name', sa.String(32), nullable=False, server_default=''),
        sa.Column('factor', sa.Float(), nullable=True),
        sa.Column('input_quantity', sa.Integer(), nullable=True),
        sa.Column('stock_doc_id', sa.Integer(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['receipt_id'], ['purchase_receipts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['purchase_order_item_id'], ['purchase_order_items.id']),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id']),
        sa.ForeignKeyConstraint(['unit_id'], ['units.id']),
        sa.ForeignKeyConstraint(['stock_doc_id'], ['stock_documents.id']),
    )
    op.create_index('ix_pr_item_receipt', 'purchase_receipt_items', ['receipt_id'])
    op.create_index('ix_pr_item_order_item', 'purchase_receipt_items', ['purchase_order_item_id'])
    op.create_index('ix_purchase_receipt_items_is_deleted', 'purchase_receipt_items', ['is_deleted'])


def downgrade():
    op.drop_table('purchase_receipt_items')
    op.drop_table('purchase_receipts')
    op.drop_table('purchase_order_items')
    op.drop_table('purchase_orders')
