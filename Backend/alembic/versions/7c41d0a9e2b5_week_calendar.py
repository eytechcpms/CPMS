"""week calendar (rule, per-month weeks, audit)
Revision ID: 7c41d0a9e2b5
Revises: 66e909b6e8eb
"""
from alembic import op
import sqlalchemy as sa

revision = '7c41d0a9e2b5'
down_revision = '66e909b6e8eb'
branch_labels = None
depends_on = None


def _stamps():
    return [sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('week_calendar_rule',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('week_start', sa.String(length=10), nullable=False),
        sa.Column('block_days', sa.Integer(), nullable=False),
        sa.Column('short_week', sa.String(length=10), nullable=False),
        sa.Column('min_days', sa.Integer(), nullable=False),
        sa.Column('weekly_off', sa.String(length=40), nullable=False),
        sa.Column('updated_by', sa.String(length=100), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_week_calendar_rule')))
    op.create_table('week_calendar_week',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('month', sa.String(length=7), nullable=False),
        sa.Column('week_no', sa.Integer(), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('working_days', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(length=60), nullable=True),
        sa.Column('updated_by', sa.String(length=100), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_week_calendar_week')),
        sa.UniqueConstraint('month', 'week_no', name='uq_week_calendar_week_month_no'))
    op.create_index(op.f('ix_week_calendar_week_month'), 'week_calendar_week', ['month'], unique=False)
    op.create_table('week_calendar_audit',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('actor', sa.String(length=100), nullable=False),
        sa.Column('action', sa.String(length=30), nullable=False),
        sa.Column('month', sa.String(length=7), nullable=True),
        sa.Column('detail', sa.Text(), nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_week_calendar_audit')))
    op.create_index(op.f('ix_week_calendar_audit_month'), 'week_calendar_audit', ['month'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_week_calendar_audit_month'), table_name='week_calendar_audit')
    op.drop_table('week_calendar_audit')
    op.drop_index(op.f('ix_week_calendar_week_month'), table_name='week_calendar_week')
    op.drop_table('week_calendar_week')
    op.drop_table('week_calendar_rule')
