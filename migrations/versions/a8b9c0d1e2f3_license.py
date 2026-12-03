"""软件授权：license_records（许可）与 license_payments（分期流水）。

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2

许可表不使用软删除（属于系统管理记录），到期只读不删数据。
"""
from alembic import op
import sqlalchemy as sa

revision = 'a8b9c0d1e2f3'
down_revision = 'f7a8b9c0d1e2'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if 'license_records' not in tables:
        op.create_table(
            'license_records',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('license_no', sa.String(length=64), nullable=False, unique=True),
            sa.Column('customer_name', sa.String(length=128), nullable=False),
            sa.Column('license_type', sa.String(length=16), nullable=False,
                      server_default='monthly'),
            sa.Column('fingerprint', sa.String(length=64), nullable=False),
            sa.Column('issue_date', sa.Date(), nullable=False),
            sa.Column('expire_date', sa.Date(), nullable=True),
            sa.Column('modules', sa.String(length=500), nullable=False, server_default=''),
            sa.Column('max_users', sa.Integer(), nullable=False, server_default='200'),
            sa.Column('payment_mode', sa.String(length=16), nullable=False,
                      server_default='one_time'),
            sa.Column('total_amount', sa.Float(), nullable=False, server_default='0'),
            sa.Column('paid_amount', sa.Float(), nullable=False, server_default='0'),
            sa.Column('status', sa.String(length=16), nullable=False, server_default='active'),
            sa.Column('signature', sa.String(length=128), nullable=False),
            sa.Column('max_seen_date', sa.Date(), nullable=True),
            sa.Column('remark', sa.String(length=500), nullable=False, server_default=''),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_license_status', 'license_records', ['status'])
    if 'license_payments' not in tables:
        op.create_table(
            'license_payments',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('license_id', sa.Integer(), sa.ForeignKey('license_records.id'),
                      nullable=False),
            sa.Column('period', sa.String(length=16), nullable=False),
            sa.Column('amount', sa.Float(), nullable=False),
            sa.Column('paid_at', sa.DateTime(), nullable=False),
            sa.Column('operator_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
            sa.Column('remark', sa.String(length=200), nullable=False, server_default=''),
        )
        op.create_index('ix_license_payments_license', 'license_payments', ['license_id'])


def downgrade():
    op.drop_table('license_payments')
    op.drop_table('license_records')
