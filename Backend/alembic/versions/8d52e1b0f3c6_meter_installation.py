"""meter installations from WFM exports (rows, import batches, installer-days, area owners)
Revision ID: 8d52e1b0f3c6
Revises: 7c41d0a9e2b5
"""
from alembic import op
import sqlalchemy as sa

revision = '8d52e1b0f3c6'
down_revision = '7c41d0a9e2b5'
branch_labels = None
depends_on = None


def _stamps():
    return [sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def _s(name, n, nullable=True):
    return sa.Column(name, sa.String(length=n), nullable=nullable)


def upgrade():
    op.create_table('wfm_meter_installation',
        _s('id', 36, False), _s('category', 10, False), _s('response_id', 60, False), _s('tender_no', 20, False),
        _s('project_code', 20, False), sa.Column('installed_at', sa.DateTime(), nullable=True),
        sa.Column('work_date', sa.Date(), nullable=True), _s('discom', 100), _s('zone_code', 40), _s('zone_name', 150),
        _s('circle_code', 40), _s('circle_name', 150), _s('division_code', 40), _s('division_name', 150),
        _s('subdivision_code', 40), _s('subdivision_name', 150), _s('installer_id', 40), _s('installer_name', 150),
        _s('created_by', 200), _s('agency_name', 150), _s('install_type', 60), _s('new_meter_serial', 60),
        _s('l1_status', 30), _s('l2_status', 30), sa.Column('is_valid', sa.Boolean(), nullable=False),
        _s('invalid_reason', 120), _s('source_file', 255), _s('batch_id', 36), *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_wfm_meter_installation')),
        sa.UniqueConstraint('category', 'response_id', name='uq_wfm_mi_category_response'))
    op.create_index('ix_wfm_mi_tender_date', 'wfm_meter_installation', ['tender_no', 'work_date'])
    op.create_index(op.f('ix_wfm_meter_installation_tender_no'), 'wfm_meter_installation', ['tender_no'])
    op.create_index(op.f('ix_wfm_meter_installation_installer_id'), 'wfm_meter_installation', ['installer_id'])

    op.create_table('wfm_install_batch',
        _s('id', 36, False), _s('project_code', 20, False), _s('category', 10, False), _s('file_name', 255, False),
        sa.Column('total_rows', sa.Integer(), nullable=False), sa.Column('valid_rows', sa.Integer(), nullable=False),
        sa.Column('invalid_rows', sa.Integer(), nullable=False), sa.Column('first_date', sa.Date(), nullable=True),
        sa.Column('last_date', sa.Date(), nullable=True), _s('imported_by', 100, False), *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_wfm_install_batch')))

    op.create_table('wfm_install_installer_day',
        _s('id', 36, False), sa.Column('work_date', sa.Date(), nullable=False), _s('tender_no', 20, False),
        _s('project_code', 20, False), _s('circle_code', 40, False), _s('division_code', 40, False),
        _s('subdivision_code', 40, False), _s('installer_id', 40, False),
        *[sa.Column(c, sa.Integer(), nullable=False) for c in ('dt_mi', 'htct_mi', 'ltct_mi', 'valid_mi')], *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_wfm_install_installer_day')),
        sa.UniqueConstraint('work_date', 'tender_no', 'circle_code', 'division_code', 'subdivision_code', 'installer_id',
                            name='uq_wfm_install_installer_day'))
    op.create_index(op.f('ix_wfm_install_installer_day_work_date'), 'wfm_install_installer_day', ['work_date'])
    op.create_index(op.f('ix_wfm_install_installer_day_tender_no'), 'wfm_install_installer_day', ['tender_no'])

    op.create_table('wfm_install_project_day',
        _s('id', 36, False), sa.Column('work_date', sa.Date(), nullable=False), _s('tender_no', 20, False),
        _s('project_code', 20, False), _s('installer_id', 40, False),
        *[sa.Column(c, sa.Integer(), nullable=False) for c in ('dt_mi', 'htct_mi', 'ltct_mi', 'valid_mi')], *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_wfm_install_project_day')),
        sa.UniqueConstraint('work_date', 'tender_no', 'installer_id', name='uq_wfm_install_project_day'))
    op.create_index(op.f('ix_wfm_install_project_day_work_date'), 'wfm_install_project_day', ['work_date'])
    op.create_index(op.f('ix_wfm_install_project_day_tender_no'), 'wfm_install_project_day', ['tender_no'])

    op.create_table('bulk_upload_job',
        _s('id', 36, False), _s('kind', 20, False), _s('category', 10), sa.Column('year', sa.Integer(), nullable=True),
        _s('file_name', 255, False), *[sa.Column(c, sa.Integer(), nullable=False) for c in ('size_bytes', 'chunk_size', 'total_chunks')],
        _s('chunks', 200, False), _s('status', 20, False),
        *[sa.Column(c, sa.Integer(), nullable=False) for c in ('rows_read', 'rows_valid', 'rows_invalid')],
        _s('invalid_summary', 2000), _s('projects', 200), _s('message', 1000), _s('uploaded_by', 100, False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True), *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_bulk_upload_job')))
    op.create_index(op.f('ix_bulk_upload_job_status'), 'bulk_upload_job', ['status'])

    op.create_table('install_area_owner',
        _s('id', 36, False), _s('employee_id', 36, False), _s('level', 12, False), _s('tender_no', 20, False),
        _s('area_code', 40, False), _s('area_name', 150), _s('source', 10, False), _s('updated_by', 100), *_stamps(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_install_area_owner')),
        sa.UniqueConstraint('employee_id', 'level', 'tender_no', 'area_code', name='uq_install_area_owner'))
    op.create_index(op.f('ix_install_area_owner_employee_id'), 'install_area_owner', ['employee_id'])


def downgrade():
    op.drop_table('install_area_owner')
    op.drop_table('wfm_install_project_day')
    op.drop_table('bulk_upload_job')
    op.drop_table('wfm_install_installer_day')
    op.drop_table('wfm_install_batch')
    op.drop_index('ix_wfm_mi_tender_date', table_name='wfm_meter_installation')
    op.drop_table('wfm_meter_installation')
