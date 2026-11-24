"""销售订单明细增加单位快照字段。

Revision ID: 7a8b9c0d1e2f
Revises: 6a7b8c9d0e1f
"""
from alembic import op
import sqlalchemy as sa

revision = '7a8b9c0d1e2f'
down_revision = '6a7b8c9d0e1f'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'sales_order_items',
        sa.Column('unit_name', sa.String(length=32), nullable=False, server_default='',
                  comment='订购单位快照（产品档案单位）'),
    )
    op.execute(
        "UPDATE sales_order_items "
        "SET unit_name = COALESCE(("
        "SELECT p.unit FROM products p WHERE p.id = sales_order_items.product_id"
        "), '') "
        "WHERE unit_name = ''"
    )


def downgrade():
    op.drop_column('sales_order_items', 'unit_name')
