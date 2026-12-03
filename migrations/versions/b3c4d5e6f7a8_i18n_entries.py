"""国际化字典建表迁移。

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7

translation_entries 表无外键；source 不建唯一索引（兼容 MySQL 5.5 utf8mb4 767 字节限制，
唯一性由应用层校验并排除已删除记录）。分类/启用/创建时间/软删建普通索引。
"""
from alembic import op
import sqlalchemy as sa

revision = 'b3c4d5e6f7a8'
down_revision = 'a2b3c4d5e6f7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'translation_entries',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('source', sa.String(length=255), nullable=False,
                  comment='中文原文，唯一性由应用层校验'),
        sa.Column('en', sa.String(length=500), nullable=False, server_default='',
                  comment='英文译文'),
        sa.Column('ja', sa.String(length=500), nullable=False, server_default='',
                  comment='日文译文'),
        sa.Column('ko', sa.String(length=500), nullable=False, server_default='',
                  comment='韩文译文'),
        sa.Column('category', sa.String(length=64), nullable=False, server_default='自定义',
                  comment='分类'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1',
                  comment='是否启用'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0',
                  comment='软删除标记'),
    )
    op.create_index('ix_i18n_source', 'translation_entries', ['source'])
    op.create_index('ix_i18n_category', 'translation_entries', ['category'])
    op.create_index('ix_i18n_active', 'translation_entries', ['is_active'])
    op.create_index('ix_i18n_created', 'translation_entries', ['created_at'])
    op.create_index('ix_i18n_deleted', 'translation_entries', ['is_deleted'])


def downgrade():
    op.drop_index('ix_i18n_deleted', table_name='translation_entries')
    op.drop_index('ix_i18n_created', table_name='translation_entries')
    op.drop_index('ix_i18n_active', table_name='translation_entries')
    op.drop_index('ix_i18n_category', table_name='translation_entries')
    op.drop_index('ix_i18n_source', table_name='translation_entries')
    op.drop_table('translation_entries')
