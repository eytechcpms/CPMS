"""Meter installations read from the WFM (Installer Pulse) exports: DT, HTCT and LTCT CSVs, one folder per project.

wfm_meter_installation   one row per Response ID and category, with the fields the KPIs use and why a row is not valid
wfm_install_batch        one row per imported file (how many rows, how many valid)
wfm_install_installer_day one row per installer, day and area: valid installations that day (feeds KPI1 and KPI2)
install_area_owner       who owns which area: CPM = project (Tender No), CI = circle, DI = division, SDI = sub-division
"""
from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, String, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class MeterInstallation(Base, TimestampMixin):
    __tablename__ = 'wfm_meter_installation'
    __table_args__ = (
        UniqueConstraint('category', 'response_id', name='uq_wfm_mi_category_response'),
        Index('ix_wfm_mi_tender_date', 'tender_no', 'work_date'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    category: Mapped[str] = mapped_column(String(10))  # DT | HTCT | LTCT | WC
    response_id: Mapped[str] = mapped_column(String(60))
    tender_no: Mapped[str] = mapped_column(String(20), index=True)  # e.g. 60
    project_code: Mapped[str] = mapped_column(String(20))  # e.g. TN-60
    installed_at: Mapped[datetime | None] = mapped_column(DateTime)
    work_date: Mapped[date | None] = mapped_column(Date)
    discom: Mapped[str | None] = mapped_column(String(100))
    zone_code: Mapped[str | None] = mapped_column(String(40))
    zone_name: Mapped[str | None] = mapped_column(String(150))
    circle_code: Mapped[str | None] = mapped_column(String(40))
    circle_name: Mapped[str | None] = mapped_column(String(150))
    division_code: Mapped[str | None] = mapped_column(String(40))
    division_name: Mapped[str | None] = mapped_column(String(150))
    subdivision_code: Mapped[str | None] = mapped_column(String(40))
    subdivision_name: Mapped[str | None] = mapped_column(String(150))
    installer_id: Mapped[str | None] = mapped_column(String(40), index=True)
    installer_name: Mapped[str | None] = mapped_column(String(150))
    created_by: Mapped[str | None] = mapped_column(String(200))
    agency_name: Mapped[str | None] = mapped_column(String(150))
    install_type: Mapped[str | None] = mapped_column(String(60))  # New Meter Installation / Meter Replacement / Meter O&M
    new_meter_serial: Mapped[str | None] = mapped_column(String(60))
    l1_status: Mapped[str | None] = mapped_column(String(30))
    l2_status: Mapped[str | None] = mapped_column(String(30))
    # 'Is OLD Meter as Check Meter?' (or 'Meter Category') says Check Meter / Yes: the old meter stays as a check meter.
    is_check_meter: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # 'Is Active' column (0 = not valid)
    meter_no: Mapped[str | None] = mapped_column(String(60), nullable=True)  # new meter serial, trimmed, upper case
    is_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    invalid_reason: Mapped[str | None] = mapped_column(String(120))
    source_file: Mapped[str | None] = mapped_column(String(255))
    batch_id: Mapped[str | None] = mapped_column(String(36))


class MeterInstallBatch(Base, TimestampMixin):
    __tablename__ = 'wfm_install_batch'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_code: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(10))
    file_name: Mapped[str] = mapped_column(String(255))
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0)
    first_date: Mapped[date | None] = mapped_column(Date)
    last_date: Mapped[date | None] = mapped_column(Date)
    imported_by: Mapped[str] = mapped_column(String(100))


class MeterInstallInstallerDay(Base, TimestampMixin):
    __tablename__ = 'wfm_install_installer_day'
    __table_args__ = (
        UniqueConstraint('work_date', 'tender_no', 'circle_code', 'division_code', 'subdivision_code', 'installer_id',
                         name='uq_wfm_install_installer_day'),
        Index('ix_wfm_iid_installer_date', 'installer_id', 'work_date'),  # the installer dashboard reads one installer
        Index('ix_wfm_iid_tender_sub_date', 'tender_no', 'subdivision_code', 'work_date'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    work_date: Mapped[date] = mapped_column(Date, index=True)
    tender_no: Mapped[str] = mapped_column(String(20), index=True)
    project_code: Mapped[str] = mapped_column(String(20))
    circle_code: Mapped[str] = mapped_column(String(40), default='')
    division_code: Mapped[str] = mapped_column(String(40), default='')
    subdivision_code: Mapped[str] = mapped_column(String(40), default='')
    installer_id: Mapped[str] = mapped_column(String(40))
    dt_mi: Mapped[int] = mapped_column(Integer, default=0)
    htct_mi: Mapped[int] = mapped_column(Integer, default=0)
    ltct_mi: Mapped[int] = mapped_column(Integer, default=0)
    wc_mi: Mapped[int] = mapped_column(Integer, default=0)
    valid_mi: Mapped[int] = mapped_column(Integer, default=0)
    check_mi: Mapped[int] = mapped_column(Integer, default=0)  # valid installations that are check meters


class MeterInstallProjectMonth(Base, TimestampMixin):
    """One row per project and month, with the distinct counts the WFM KPIs need (Data API formulas read these).

    meters_in_wfm   distinct Response IDs dated in the month (valid or not)
    valid_mi        distinct valid Response IDs                          (GEN_001 / GEN_004B)
    working_days    distinct installation dates with >= 1 valid meter    (GEN_006BA)
    installer_count distinct installers (Created By) with >= 1 valid meter (GEN_009A)
    installer_days  distinct (installer, date) pairs                     (productivity denominator)
    check_mi        distinct valid Response IDs that are check meters    (GEN_011A)
    """
    __tablename__ = 'wfm_install_project_month'
    __table_args__ = (UniqueConstraint('month_start', 'tender_no', name='uq_wfm_install_project_month'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    month_start: Mapped[date] = mapped_column(Date, index=True)
    tender_no: Mapped[str] = mapped_column(String(20), index=True)
    project_code: Mapped[str] = mapped_column(String(20))
    meters_in_wfm: Mapped[int] = mapped_column(Integer, default=0)
    valid_mi: Mapped[int] = mapped_column(Integer, default=0)
    working_days: Mapped[int] = mapped_column(Integer, default=0)
    installer_count: Mapped[int] = mapped_column(Integer, default=0)
    installer_days: Mapped[int] = mapped_column(Integer, default=0)
    check_mi: Mapped[int] = mapped_column(Integer, default=0)
    dt_mi: Mapped[int] = mapped_column(Integer, default=0)
    htct_mi: Mapped[int] = mapped_column(Integer, default=0)
    ltct_mi: Mapped[int] = mapped_column(Integer, default=0)
    wc_mi: Mapped[int] = mapped_column(Integer, default=0)


class MeterInstallProjectDay(Base, TimestampMixin):
    """One row per project, day and installer: COUNT of rows = exact distinct installer-days (Data API formulas)."""
    __tablename__ = 'wfm_install_project_day'
    __table_args__ = (UniqueConstraint('work_date', 'tender_no', 'installer_id', name='uq_wfm_install_project_day'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    work_date: Mapped[date] = mapped_column(Date, index=True)
    tender_no: Mapped[str] = mapped_column(String(20), index=True)
    project_code: Mapped[str] = mapped_column(String(20))
    installer_id: Mapped[str] = mapped_column(String(40))
    dt_mi: Mapped[int] = mapped_column(Integer, default=0)
    htct_mi: Mapped[int] = mapped_column(Integer, default=0)
    ltct_mi: Mapped[int] = mapped_column(Integer, default=0)
    wc_mi: Mapped[int] = mapped_column(Integer, default=0)
    valid_mi: Mapped[int] = mapped_column(Integer, default=0)


class BulkUploadJob(Base, TimestampMixin):
    """A bulk upload (WFM installations or meter devolution), sent in 1 MB chunks and processed in batches.

    status: UPLOADING (chunks arriving) -> QUEUED -> PROCESSING -> DONE | FAILED; CANCELLED if abandoned.
    chunks: one character per chunk, '1' once that chunk is stored on disk.
    """
    __tablename__ = 'bulk_upload_job'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(20))  # WFM | DEVOLUTION
    category: Mapped[str | None] = mapped_column(String(10))  # DT | HTCT | LTCT (WFM); None = from the file name
    year: Mapped[int | None] = mapped_column(Integer)  # DEVOLUTION: year of the month headings
    file_name: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    chunk_size: Mapped[int] = mapped_column(Integer)
    total_chunks: Mapped[int] = mapped_column(Integer)
    chunks: Mapped[str] = mapped_column(String(1000), default='')  # one char per 1 MB chunk (inventory: up to 500)
    status: Mapped[str] = mapped_column(String(20), default='UPLOADING', index=True)
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    rows_valid: Mapped[int] = mapped_column(Integer, default=0)
    rows_invalid: Mapped[int] = mapped_column(Integer, default=0)
    invalid_summary: Mapped[str | None] = mapped_column(String(2000))  # JSON {reason: count}
    projects: Mapped[str | None] = mapped_column(String(200))
    # Chosen before the upload (WFM): only rows of this project (Tender No) / circle are saved, and only that
    # project's / circle's earlier rows of the category are replaced. NULL = every project in the file.
    scope_state: Mapped[str | None] = mapped_column(String(10))  # state code: only that state's projects
    scope_tender: Mapped[str | None] = mapped_column(String(20))
    scope_circle: Mapped[str | None] = mapped_column(String(40))
    scope_division: Mapped[str | None] = mapped_column(String(40))
    scope_subdivision: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str | None] = mapped_column(String(1000))
    uploaded_by: Mapped[str] = mapped_column(String(100))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstallAreaOwner(Base, TimestampMixin):
    __tablename__ = 'install_area_owner'
    __table_args__ = (UniqueConstraint('employee_id', 'level', 'tender_no', 'area_code', name='uq_install_area_owner'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    employee_id: Mapped[str] = mapped_column(String(36), index=True)
    level: Mapped[str] = mapped_column(String(12))  # PROJECT | CIRCLE | DIVISION | SUBDIVISION
    tender_no: Mapped[str] = mapped_column(String(20))
    area_code: Mapped[str] = mapped_column(String(40), default='')  # '' for PROJECT
    area_name: Mapped[str | None] = mapped_column(String(150))
    source: Mapped[str] = mapped_column(String(10), default='MANUAL')  # AUTO (from employee project) | MANUAL
    updated_by: Mapped[str | None] = mapped_column(String(100))
