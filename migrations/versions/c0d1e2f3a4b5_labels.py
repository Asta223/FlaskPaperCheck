"""标签打印：label_templates 模板表。

Revision ID: c0d1e2f3a4b5
Revises: b9c0d1e2f3a4
"""
from alembic import op
import sqlalchemy as sa

revision = 'c0d1e2f3a4b5'
down_revision = 'b9c0d1e2f3a4'
branch_labels = None
depends_on = None


def upgrade():
    if 'label_templates' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'label_templates',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('source_type', sa.String(length=20), nullable=False),
        sa.Column('barcode_format', sa.String(length=16), nullable=False,
                  server_default='code128'),
        sa.Column('title', sa.String(length=80), nullable=False, server_default=''),
        sa.Column('field_keys', sa.Text(), nullable=False),
        sa.Column('width_mm', sa.Integer(), nullable=False, server_default='60'),
        sa.Column('height_mm', sa.Integer(), nullable=False, server_default='40'),
        sa.Column('font_size', sa.Integer(), nullable=False, server_default='11'),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index('ix_label_templates_is_deleted', 'label_templates', ['is_deleted'])


def downgrade():
    op.drop_table('label_templates')
