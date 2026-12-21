"""WFM installation KPIs: check-meter flag, check meters per installer-day, and the monthly per-project table.

Revision ID: 9e63c2f1a7d4
Revises: 8d52e1b0f3c6
"""
import sqlalchemy as sa
from alembic import op

revision = '9e63c2f1a7d4'
down_revision = '8d52e1b0f3c6'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('wfm_meter_installation',
                  sa.Column('is_check_meter', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('wfm_install_installer_day',
                  sa.Column('check_mi', sa.Integer(), nullable=False, server_default='0'))
    op.create_table(
        'wfm_install_project_month',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('month_start', sa.Date(), nullable=False, index=True),
        sa.Column('tender_no', sa.String(20), nullable=False, index=True),
        sa.Column('project_code', sa.String(20), nullable=False),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default='0') for c in (
            'meters_in_wfm', 'valid_mi', 'working_days', 'installer_count', 'installer_days', 'check_mi',
            'dt_mi', 'htct_mi', 'ltct_mi')],
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('month_start', 'tender_no', name='uq_wfm_install_project_month'),
    )


def downgrade():
    op.drop_table('wfm_install_project_month')
    op.drop_column('wfm_install_installer_day', 'check_mi')
    op.drop_column('wfm_meter_installation', 'is_check_meter')
