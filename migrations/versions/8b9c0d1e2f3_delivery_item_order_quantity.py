"""发货明细增加产品口径发货数量字段。

Revision ID: 8b9c0d1e2f3
Revises: 7a8b9c0d1e2f

发货单从销售订单带出产品时，库存按出库物料扣减，而订单累计发货数按产品数量回写。
历史明细只记录物料数量，新增字段为空时服务层沿用旧口径，保证向后兼容。
"""
from alembic import op
import sqlalchemy as sa

revision = '8b9c0d1e2f3'
down_revision = '7a8b9c0d1e2f'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'delivery_note_items',
        sa.Column('order_quantity', sa.Integer(), nullable=True,
                  comment='按销售订单产品口径的本次发货数量（仅订单行；空则沿用物料数量）'),
    )


def downgrade():
    op.drop_column('delivery_note_items', 'order_quantity')
