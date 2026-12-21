"""Location master: projects and their state > discom > zone > circle > division > sub-division, from the WFM files.

Revision ID: a3f8d2c47b19
Revises: 9e63c2f1a7d4
"""
import sqlalchemy as sa
from alembic import op

revision = 'a3f8d2c47b19'
down_revision = '9e63c2f1a7d4'
branch_labels = None
depends_on = None


def _ts():
    return [sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table(
        'project_master',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('code', sa.String(20), nullable=False, unique=True, index=True),
        sa.Column('tender_no', sa.String(20), nullable=False, unique=True),
        sa.Column('name', sa.String(200)), sa.Column('discom', sa.String(100)),
        sa.Column('state_code', sa.String(10)), sa.Column('state_name', sa.String(100)),
        sa.Column('employee_project', sa.String(100)),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default='0') for c in ('circles', 'divisions', 'subdivisions')],
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
    )
    op.create_table(
        'location_master',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('state_code', sa.String(10), index=True), sa.Column('state_name', sa.String(100)),
        sa.Column('discom', sa.String(100)), sa.Column('zone_code', sa.String(40)), sa.Column('zone_name', sa.String(150)),
        sa.Column('tender_no', sa.String(20), nullable=False, index=True),
        sa.Column('project_code', sa.String(20), nullable=False), sa.Column('project_name', sa.String(200)),
        sa.Column('circle_code', sa.String(40), nullable=False, index=True), sa.Column('circle_name', sa.String(150)),
        sa.Column('division_code', sa.String(40), nullable=False, index=True), sa.Column('division_name', sa.String(150)),
        sa.Column('subdivision_code', sa.String(40), nullable=False, index=True),
        sa.Column('subdivision_name', sa.String(150)),
        *[sa.Column(c, sa.Integer(), nullable=False, server_default='0') for c in (
            'substations', 'feeders', 'dts', 'dt_rows', 'htct_rows', 'ltct_rows', 'gateway_rows', 'nic_rows', 'wc_rows')],
        sa.Column('first_date', sa.Date()), sa.Column('last_date', sa.Date()),
        sa.Column('name_variants', sa.String(1000)),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        sa.UniqueConstraint('tender_no', 'circle_code', 'division_code', 'subdivision_code', name='uq_location_master'),
    )


    op.create_table(
        'location_node',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('level', sa.String(12), nullable=False, index=True),
        sa.Column('code', sa.String(40), nullable=False, index=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('state_id', sa.String(36), nullable=False, index=True),
        sa.Column('parent_id', sa.String(36), index=True), sa.Column('project_id', sa.String(36), index=True),
        sa.Column('tender_no', sa.String(20)), sa.Column('discom', sa.String(100)),
        sa.Column('zone_code', sa.String(40)), sa.Column('zone_name', sa.String(150)),
        sa.Column('source', sa.String(10), nullable=False, server_default='MANUAL'),
        sa.Column('updated_by', sa.String(100)),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts(),
        sa.UniqueConstraint('level', 'parent_id', 'state_id', 'code', name='uq_location_node'),
    )


def downgrade():
    op.drop_table('location_node')
    op.drop_table('location_master')
    op.drop_table('project_master')
