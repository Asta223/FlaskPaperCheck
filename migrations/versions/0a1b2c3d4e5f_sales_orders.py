"""销售订单与发货单：4 张表 + 2 个权限点。

Revision ID: 0a1b2c3d4e5f
Revises: e0f1a2b3c4d5

变更：
- sales_orders / sales_order_items：销售订单及产品明细（金额/累计发货数）
- delivery_notes / delivery_note_items：发货单及出库明细（stock_doc_id 精确关联出库单）
- 权限点 sales.view / sales.manage（由 seed 幂等写入）
- MySQL 5.5：所有外键列先建普通索引，复合唯一/外键引用列不做删除。
"""
from alembic import op
import sqlalchemy as sa

revision = '0a1b2c3d4e5f'
down_revision = 'e0f1a2b3c4d5'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'sales_orders',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('order_no', sa.String(32), nullable=False, unique=True),
        sa.Column('customer_id', sa.Integer(), nullable=True),
        sa.Column('customer_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('order_date', sa.Date(), nullable=True),
        sa.Column('delivery_date', sa.Date(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        sa.Column('total_amount', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
    )
    op.create_index('ix_sales_orders_is_deleted', 'sales_orders', ['is_deleted'])
    op.create_index('ix_sales_orders_customer', 'sales_orders', ['customer_id'])

    op.create_table(
        'sales_order_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=True),
        sa.Column('product_name', sa.String(128), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('unit_price', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('amount', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('shipped_qty', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['order_id'], ['sales_orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id']),
    )
    op.create_index('ix_so_item_order', 'sales_order_items', ['order_id'])
    op.create_index('ix_so_item_product', 'sales_order_items', ['product_id'])
    op.create_index('ix_sales_order_items_is_deleted', 'sales_order_items', ['is_deleted'])

    op.create_table(
        'delivery_notes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('delivery_no', sa.String(32), nullable=False, unique=True),
        sa.Column('sales_order_id', sa.Integer(), nullable=True),
        sa.Column('customer_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('warehouse_id', sa.Integer(), nullable=False),
        sa.Column('delivery_date', sa.Date(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='draft'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['sales_order_id'], ['sales_orders.id']),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
    )
    op.create_index('ix_delivery_notes_is_deleted', 'delivery_notes', ['is_deleted'])
    op.create_index('ix_delivery_notes_order', 'delivery_notes', ['sales_order_id'])

    op.create_table(
        'delivery_note_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('delivery_id', sa.Integer(), nullable=False),
        sa.Column('sales_order_item_id', sa.Integer(), nullable=True),
        sa.Column('product_id', sa.Integer(), nullable=True),
        sa.Column('product_name', sa.String(128), nullable=False),
        sa.Column('material_id', sa.Integer(), nullable=True),
        sa.Column('material_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('unit_id', sa.Integer(), nullable=True),
        sa.Column('unit_name', sa.String(32), nullable=False, server_default=''),
        sa.Column('factor', sa.Float(), nullable=True),
        sa.Column('input_quantity', sa.Integer(), nullable=True),
        sa.Column('stock_doc_id', sa.Integer(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['delivery_id'], ['delivery_notes.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['sales_order_item_id'], ['sales_order_items.id']),
        sa.ForeignKeyConstraint(['product_id'], ['products.id']),
        sa.ForeignKeyConstraint(['material_id'], ['materials.id']),
        sa.ForeignKeyConstraint(['unit_id'], ['units.id']),
        sa.ForeignKeyConstraint(['stock_doc_id'], ['stock_documents.id']),
    )
    op.create_index('ix_dn_item_delivery', 'delivery_note_items', ['delivery_id'])
    op.create_index('ix_dn_item_order_item', 'delivery_note_items', ['sales_order_item_id'])
    op.create_index('ix_delivery_note_items_is_deleted', 'delivery_note_items', ['is_deleted'])


def downgrade():
    op.drop_table('delivery_note_items')
    op.drop_table('delivery_notes')
    op.drop_table('sales_order_items')
    op.drop_table('sales_orders')
