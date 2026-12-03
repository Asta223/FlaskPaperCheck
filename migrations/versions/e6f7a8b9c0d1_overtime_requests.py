"""加班申请单：新增 overtime_requests 表与两个考勤权限点（权限由 seed 同步）。

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0

不改动既有表结构；加班审批通过后小时数可直接带入薪资单（无需落新字段）。
"""
from alembic import op
import sqlalchemy as sa

revision = 'e6f7a8b9c0d1'
down_revision = 'd5e6f7a8b9c0'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if 'overtime_requests' in tables:
        return

    op.create_table(
        'overtime_requests',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('applicant_id', sa.Integer(),
                  sa.ForeignKey('users.id'), nullable=False, comment='申请人'),
        sa.Column('department_id', sa.Integer(),
                  sa.ForeignKey('departments.id'), nullable=True, comment='申请时所属部门'),
        sa.Column('work_date', sa.Date(), nullable=False, comment='加班日期'),
        sa.Column('start_time', sa.Time(), nullable=False, comment='开始时间'),
        sa.Column('end_time', sa.Time(), nullable=False, comment='结束时间（≤开始视为跨天）'),
        sa.Column('hours', sa.Float(), nullable=False, server_default='0', comment='加班小时数'),
        sa.Column('overtime_type', sa.String(length=16), nullable=False,
                  server_default='工作日', comment='工作日/周末/法定节假日'),
        sa.Column('reason', sa.String(length=500), nullable=False, server_default='', comment='加班事由'),
        sa.Column('status', sa.String(length=16), nullable=False,
                  server_default='pending', comment='pending/approved/rejected'),
        sa.Column('approver_id', sa.Integer(),
                  sa.ForeignKey('users.id'), nullable=True, comment='审批人'),
        sa.Column('approved_at', sa.DateTime(), nullable=True, comment='审批时间'),
        sa.Column('approve_comment', sa.String(length=500), nullable=False,
                  server_default='', comment='审批意见'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index('ix_overtime_dept_status', 'overtime_requests',
                    ['department_id', 'status'])
    op.create_index('ix_overtime_applicant_created', 'overtime_requests',
                    ['applicant_id', 'created_at'])
    op.create_index('ix_overtime_requests_is_deleted', 'overtime_requests', ['is_deleted'])


def downgrade():
    op.drop_table('overtime_requests')
