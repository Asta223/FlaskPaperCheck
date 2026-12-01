"""FAQ 知识库建表迁移。

Revision ID: a2b3c4d5e6f7
Revises: 9c0d1e2f3a4b

faq_items 表无外键、无复合唯一索引；question 不建索引，兼容 MySQL 5.5 utf8mb4
单索引 767 字节限制。category/is_active/created_at/is_deleted 建普通索引。
"""
from alembic import op
import sqlalchemy as sa

revision = 'a2b3c4d5e6f7'
down_revision = '9c0d1e2f3a4b'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'faq_items',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('question', sa.String(length=255), nullable=False,
                  comment='用户问题；唯一性由应用层校验，不建索引'),
        sa.Column('answer', sa.Text(), nullable=False, comment='纯文本答案，保留换行'),
        sa.Column('category', sa.String(length=32), nullable=False, server_default='通用',
                  comment='分类字符串'),
        sa.Column('keywords', sa.String(length=500), nullable=False, server_default='',
                  comment='关键词，顿号或逗号分隔'),
        sa.Column('sort_weight', sa.Integer(), nullable=False, server_default='50',
                  comment='排序权重 0~100'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1',
                  comment='是否启用'),
        sa.Column('created_at', sa.DateTime(), nullable=False,
                  comment='创建时间，由模型默认值写入'),
        sa.Column('updated_at', sa.DateTime(), nullable=False,
                  comment='更新时间，由模型默认值写入'),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0',
                  comment='软删除标记'),
    )
    op.create_index('ix_faq_category', 'faq_items', ['category'])
    op.create_index('ix_faq_active', 'faq_items', ['is_active'])
    op.create_index('ix_faq_created', 'faq_items', ['created_at'])
    op.create_index('ix_faq_deleted', 'faq_items', ['is_deleted'])


def downgrade():
    op.drop_index('ix_faq_deleted', table_name='faq_items')
    op.drop_index('ix_faq_created', table_name='faq_items')
    op.drop_index('ix_faq_active', table_name='faq_items')
    op.drop_index('ix_faq_category', table_name='faq_items')
    op.drop_table('faq_items')
