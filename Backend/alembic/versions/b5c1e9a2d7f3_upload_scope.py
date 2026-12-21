"""Bulk upload scope: the project (Tender No) and circle chosen before a WFM upload.

Revision ID: b5c1e9a2d7f3
Revises: a3f8d2c47b19
"""
import sqlalchemy as sa
from alembic import op

revision = 'b5c1e9a2d7f3'
down_revision = 'a3f8d2c47b19'
branch_labels = None
depends_on = None


COLS = (('scope_state', 10), ('scope_tender', 20), ('scope_circle', 40), ('scope_division', 40),
        ('scope_subdivision', 40))


def upgrade():
    for name, n in COLS:
        op.add_column('bulk_upload_job', sa.Column(name, sa.String(n)))


def downgrade():
    for name, _n in reversed(COLS):
        op.drop_column('bulk_upload_job', name)
