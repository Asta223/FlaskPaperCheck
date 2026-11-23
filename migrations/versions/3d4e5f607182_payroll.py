"""薪资核算：薪资档案表 + 月度薪资单表 + 2 个权限点。

Revision ID: 3d4e5f607182
Revises: 2c3d4e5f6071
"""
from alembic import op
import sqlalchemy as sa

revision = '3d4e5f607182'
down_revision = '2c3d4e5f6071'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'salary_profiles',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('monthly_base', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('hourly_rate', sa.Numeric(10, 2), nullable=False, server_default='0'),
        sa.Column('remark', sa.String(255), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id']),
    )
    op.create_index('ix_salary_profile_user', 'salary_profiles', ['user_id'])
    op.create_index('ix_salary_profiles_is_deleted', 'salary_profiles', ['is_deleted'])

    op.create_table(
        'salary_records',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('period', sa.String(7), nullable=False),
        sa.Column('attendance_days', sa.Float(), nullable=False, server_default='0'),
        sa.Column('leave_days', sa.Float(), nullable=False, server_default='0'),
        sa.Column('workdays', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('base_salary', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('overtime_hours', sa.Float(), nullable=False, server_default='0'),
        sa.Column('overtime_pay', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('allowance', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('deduction', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('gross_pay', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('net_pay', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('remark', sa.String(500), nullable=False, server_default=''),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.UniqueConstraint('user_id', 'period', name='uq_salary_user_period'),
    )
    op.create_index('ix_salary_record_period', 'salary_records', ['period'])
    op.create_index('ix_salary_records_is_deleted', 'salary_records', ['is_deleted'])


def downgrade():
    op.drop_table('salary_records')
    op.drop_table('salary_profiles')
