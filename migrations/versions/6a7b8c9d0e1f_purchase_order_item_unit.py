"""采购订单明细增加单位快照字段。

Revision ID: 6a7b8c9d0e1f
Revises: 5f6a7b8c9d0e1
"""
from alembic import op
import sqlalchemy as sa

revision = '6a7b8c9d0e1f'
down_revision = '5f6a7b8c9d0e1'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'purchase_order_items',
        sa.Column('unit_name', sa.String(length=32), nullable=False, server_default='',
                  comment='订购单位快照（物料基本单位）'),
    )
    op.execute(
        "UPDATE purchase_order_items "
        "SET unit_name = COALESCE(("
        "SELECT m.unit FROM materials m WHERE m.id = purchase_order_items.material_id"
        "), '') "
        "WHERE unit_name = ''"
    )


def downgrade():
    op.drop_column('purchase_order_items', 'unit_name')
