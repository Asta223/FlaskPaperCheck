"""用户表增加头像文件名。

Revision ID: 9c0d1e2f3a4b
Revises: 8b9c0d1e2f3

只存头像磁盘文件名（uuid4 + 扩展名），实际文件位于 data/avatars；
历史用户该字段为空，展示层统一回退默认头像。
"""
from alembic import op
import sqlalchemy as sa

revision = '9c0d1e2f3a4b'
down_revision = '8b9c0d1e2f3'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'users',
        sa.Column('avatar', sa.String(length=128), nullable=True,
                  comment='头像磁盘文件名（uuid+扩展名，存 data/avatars；空则用默认头像）'),
    )


def downgrade():
    op.drop_column('users', 'avatar')
