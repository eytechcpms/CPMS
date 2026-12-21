"""Location master read from the WFM exports (DT / HTCT / LTCT / Gateway / NIC / WC consumer files, one folder per
project): which projects exist and every state > discom > zone > circle > division > sub-division under each.

project_master   one row per project (Tender No), e.g. TN-60 = AVVNL, Genus ... SPV, Rajasthan
location_master  one row per project and sub-division, with all its parent codes and names, how many substations,
                 feeders and DTs it has, and how many rows of each file type mention it
Loaded by scripts/import_location_master.py; circle_master is filled from the same scan.
"""
from datetime import date

from sqlalchemy import Boolean, Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class LocationNode(Base, TimestampMixin):
    """The location hierarchy maintained in Setup › Location Master: State (state_master) > Project > Circle >
    Division > Sub-division. One row per project / circle / division / sub-division; parent_id is the node above
    (NULL for a project, which hangs off its state). project_master, location_master and circle_master are kept in
    step with this table (app.management.locations.service.sync_flat)."""
    __tablename__ = 'location_node'
    __table_args__ = (UniqueConstraint('level', 'parent_id', 'state_id', 'code', name='uq_location_node'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    level: Mapped[str] = mapped_column(String(12), index=True)  # PROJECT | CIRCLE | DIVISION | SUBDIVISION
    code: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(200))
    state_id: Mapped[str] = mapped_column(String(36), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), index=True)  # the project above (itself for a project)
    tender_no: Mapped[str | None] = mapped_column(String(20))  # projects: Tender No (WFM); defaults to the code
    discom: Mapped[str | None] = mapped_column(String(100))  # projects (inherited below)
    zone_code: Mapped[str | None] = mapped_column(String(40))  # circles
    zone_name: Mapped[str | None] = mapped_column(String(150))
    source: Mapped[str] = mapped_column(String(10), default='MANUAL')  # WFM | UPLOAD | MANUAL
    updated_by: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectMaster(Base, TimestampMixin):
    __tablename__ = 'project_master'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # TN-60
    tender_no: Mapped[str] = mapped_column(String(20), unique=True)  # 60
    name: Mapped[str | None] = mapped_column(String(200))  # agency / SPV name in the WFM data
    discom: Mapped[str | None] = mapped_column(String(100))
    state_code: Mapped[str | None] = mapped_column(String(10))
    state_name: Mapped[str | None] = mapped_column(String(100))
    employee_project: Mapped[str | None] = mapped_column(String(100))  # Employee Master's project, e.g. AVVNL (GAV-60)
    circles: Mapped[int] = mapped_column(Integer, default=0)
    divisions: Mapped[int] = mapped_column(Integer, default=0)
    subdivisions: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class LocationMaster(Base, TimestampMixin):
    __tablename__ = 'location_master'
    __table_args__ = (UniqueConstraint('tender_no', 'circle_code', 'division_code', 'subdivision_code',
                                       name='uq_location_master'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    state_code: Mapped[str | None] = mapped_column(String(10), index=True)
    state_name: Mapped[str | None] = mapped_column(String(100))
    discom: Mapped[str | None] = mapped_column(String(100))
    zone_code: Mapped[str | None] = mapped_column(String(40))
    zone_name: Mapped[str | None] = mapped_column(String(150))
    tender_no: Mapped[str] = mapped_column(String(20), index=True)
    project_code: Mapped[str] = mapped_column(String(20))
    project_name: Mapped[str | None] = mapped_column(String(200))
    circle_code: Mapped[str] = mapped_column(String(40), default='', index=True)
    circle_name: Mapped[str | None] = mapped_column(String(150))
    division_code: Mapped[str] = mapped_column(String(40), default='', index=True)
    division_name: Mapped[str | None] = mapped_column(String(150))
    subdivision_code: Mapped[str] = mapped_column(String(40), default='', index=True)
    subdivision_name: Mapped[str | None] = mapped_column(String(150))
    substations: Mapped[int] = mapped_column(Integer, default=0)
    feeders: Mapped[int] = mapped_column(Integer, default=0)
    dts: Mapped[int] = mapped_column(Integer, default=0)
    dt_rows: Mapped[int] = mapped_column(Integer, default=0)
    htct_rows: Mapped[int] = mapped_column(Integer, default=0)
    ltct_rows: Mapped[int] = mapped_column(Integer, default=0)
    gateway_rows: Mapped[int] = mapped_column(Integer, default=0)
    nic_rows: Mapped[int] = mapped_column(Integer, default=0)
    wc_rows: Mapped[int] = mapped_column(Integer, default=0)
    first_date: Mapped[date | None] = mapped_column(Date)
    last_date: Mapped[date | None] = mapped_column(Date)
    name_variants: Mapped[str | None] = mapped_column(String(1000))  # other spellings seen for these codes
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
