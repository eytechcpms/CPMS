"""Meter data from outside WFM: HES (communication), MDM (SAT meter lists) and the stock ledger, plus the per-area
snapshot the communication / gap KPIs are calculated from.

hes_meter             one row per project and meter number from the HES extract (best row kept when repeated)
mdm_meter             one row per project and meter number from the MDM SAT meter lists
stock_ledger          every stock movement (quantity and value, signed: issues negative)
warehouse_material    one row per meter serial from the warehouse report: invoice / GRN / MRF / MIN / MRN chain
                      through to issue and installation
material_at_installer one row per meter serial issued to a named in-house installer, pending or installed
material_at_contractor one row per meter serial received at a vendor/contractor's store, with the installer it has
                      since been passed to when known
meter_comm_area       per project / circle / division / sub-division, at the report date: WFM, HES and MDM counts for
                      KPIs 7, 7a, 8, 8a, 11, 12, 13, 14, 15 (one row per area; HES / MDM meters with no WFM row are on
                      the project row, whose circle / division / sub-division codes are '')
wfm_mi_day_area       per day and area: WFM rows by agency, validity and reason (dashboards read this, not the raw rows)
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class HesMeter(Base):
    __tablename__ = 'hes_meter'
    __table_args__ = (Index('ix_hes_meter_tender_meter', 'tender_no', 'meter_no', unique=True),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    meter_no: Mapped[str] = mapped_column(String(40))  # trimmed, upper case
    activation: Mapped[bool | None] = mapped_column(Boolean)  # None = blank / '#' (not registered)
    last_comm_at: Mapped[datetime | None] = mapped_column(DateTime)  # None = no date (01-01-1900 is no date)
    comm_sessions: Mapped[int | None] = mapped_column(Integer)
    circle: Mapped[str | None] = mapped_column(String(100))
    division: Mapped[str | None] = mapped_column(String(100))
    report_date: Mapped[date] = mapped_column(Date)  # date of the HES extract (latest communication in the file)
    source_file: Mapped[str] = mapped_column(String(200))


class MeterSourceLoad(Base):
    """What was last loaded per project from HES / MDM (one row per source and project): shown on the page at once,
    without counting the millions of raw rows."""
    __tablename__ = 'meter_source_load'
    __table_args__ = (Index('ix_meter_source_load', 'source', 'tender_no', unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(10))  # HES | MDM
    tender_no: Mapped[str] = mapped_column(String(20))
    file_name: Mapped[str | None] = mapped_column(String(200))
    file_rows: Mapped[int | None] = mapped_column(Integer)
    meters: Mapped[int] = mapped_column(Integer)
    unreadable: Mapped[int | None] = mapped_column(Integer)
    no_date: Mapped[int | None] = mapped_column(Integer)
    registered: Mapped[int | None] = mapped_column(Integer)  # HES: activation True or False
    report_date: Mapped[date | None] = mapped_column(Date)
    loaded_at: Mapped[datetime] = mapped_column(DateTime)


class MdmMeter(Base):
    __tablename__ = 'mdm_meter'
    __table_args__ = (Index('ix_mdm_meter_tender_meter', 'tender_no', 'meter_no', unique=True),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    meter_no: Mapped[str] = mapped_column(String(40))
    meter_type: Mapped[str | None] = mapped_column(String(60))
    sat_no: Mapped[str | None] = mapped_column(String(40))
    installed_on: Mapped[date | None] = mapped_column(Date)
    circle: Mapped[str | None] = mapped_column(String(100))
    division: Mapped[str | None] = mapped_column(String(100))
    subdivision: Mapped[str | None] = mapped_column(String(100))
    comm_type: Mapped[str | None] = mapped_column(String(40))
    report_date: Mapped[date | None] = mapped_column(Date)  # latest installation date in the file
    source_file: Mapped[str] = mapped_column(String(200))


class StockLedger(Base):
    __tablename__ = 'stock_ledger'
    __table_args__ = (Index('ix_stock_ledger_tender_at', 'tender_no', 'moved_at'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str | None] = mapped_column(String(20))
    movement_type: Mapped[str | None] = mapped_column(String(20))
    document_no: Mapped[str | None] = mapped_column(String(60))
    material_code: Mapped[str | None] = mapped_column(String(40))
    material_name: Mapped[str | None] = mapped_column(String(200))
    store_location: Mapped[str | None] = mapped_column(String(100))
    store: Mapped[str | None] = mapped_column(String(200))
    vendor_name: Mapped[str | None] = mapped_column(String(200))
    qty: Mapped[Decimal] = mapped_column(Numeric(18, 3))
    uom: Mapped[str | None] = mapped_column(String(20))
    rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    signed_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))  # value with the sign of the quantity
    moved_at: Mapped[datetime] = mapped_column(DateTime)
    source_file: Mapped[str] = mapped_column(String(200))


class WarehouseMaterial(Base):
    """Per meter-serial lifecycle snapshot from the warehouse report (Inventory\\warehouse-report*.csv): invoice /
    GRN / MRF / MIN / MRN chain through to issue and installation. Replaced wholesale on each load."""
    __tablename__ = 'warehouse_material'
    __table_args__ = (Index('ix_warehouse_material_serial', 'meter_serial_no', unique=True),
                      Index('ix_warehouse_material_tender', 'tender_no'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str | None] = mapped_column(String(20))
    organization_type: Mapped[str | None] = mapped_column(String(40))
    organization_name: Mapped[str | None] = mapped_column(String(200))
    material_name: Mapped[str | None] = mapped_column(String(300))
    material_code: Mapped[str | None] = mapped_column(String(40))
    invoice_no: Mapped[str | None] = mapped_column(String(60))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    grn_no: Mapped[str | None] = mapped_column(String(60))
    grn_created_at: Mapped[date | None] = mapped_column(Date)
    grn_store: Mapped[str | None] = mapped_column(String(150))
    current_store: Mapped[str | None] = mapped_column(String(150))
    mrf_no: Mapped[str | None] = mapped_column(String(60))
    mrf_date: Mapped[date | None] = mapped_column(Date)
    mrf_approver: Mapped[str | None] = mapped_column(String(150))
    min_no: Mapped[str | None] = mapped_column(String(60))
    min_created_at: Mapped[date | None] = mapped_column(Date)
    min_store: Mapped[str | None] = mapped_column(String(150))
    mrn_no: Mapped[str | None] = mapped_column(String(60))
    mrn_created_at: Mapped[date | None] = mapped_column(Date)
    mrn_status: Mapped[str | None] = mapped_column(String(40))
    mrn_remark: Mapped[str | None] = mapped_column(String(300))
    installer_name: Mapped[str | None] = mapped_column(String(150))
    meter_issued_at: Mapped[date | None] = mapped_column(Date)
    meter_serial_no: Mapped[str] = mapped_column(String(40))
    material_type: Mapped[str | None] = mapped_column(String(60))
    meter_status: Mapped[str | None] = mapped_column(String(40))
    meter_installed_at: Mapped[date | None] = mapped_column(Date)
    transaction_no: Mapped[str | None] = mapped_column(String(60))
    consumer_no: Mapped[str | None] = mapped_column(String(60))
    ct_ratio: Mapped[str | None] = mapped_column(String(40))
    comm_type: Mapped[str | None] = mapped_column(String(40))
    circle_name: Mapped[str | None] = mapped_column(String(150))
    division_name: Mapped[str | None] = mapped_column(String(150))
    subdivision_name: Mapped[str | None] = mapped_column(String(150))
    source_file: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = mapped_column(DateTime)


class MaterialAtInstaller(Base):
    """Per meter-serial material issued to a named in-house installer, pending or completed installation (Inventory\\
    In-House Installer Material Aging\\at_installer*.csv). Replaced wholesale on each load."""
    __tablename__ = 'material_at_installer'
    __table_args__ = (Index('ix_material_at_installer_serial', 'item_serial_no', unique=True),
                      Index('ix_material_at_installer_tender', 'tender_no'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str | None] = mapped_column(String(20))
    contractor_name: Mapped[str | None] = mapped_column(String(200))
    store: Mapped[str | None] = mapped_column(String(150))
    material_type: Mapped[str | None] = mapped_column(String(60))
    item_serial_no: Mapped[str] = mapped_column(String(40))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime)
    installer_name: Mapped[str | None] = mapped_column(String(150))
    installer_code: Mapped[str | None] = mapped_column(String(40))
    transaction_no: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str | None] = mapped_column(String(40))
    installed_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_file: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = mapped_column(DateTime)


class MaterialAtContractor(Base):
    """Per meter-serial material received at a vendor/contractor's store (Inventory\\Vendor Material Aging\\
    at_contractor*.csv); installer_name/installer_code/installer_issued_at are filled in when the matching
    "available_at_installer" file for that vendor says the item has since been passed on to a named installer and
    is still pending installation. Replaced wholesale on each load."""
    __tablename__ = 'material_at_contractor'
    __table_args__ = (Index('ix_material_at_contractor_serial', 'item_serial_no', unique=True),
                      Index('ix_material_at_contractor_tender', 'tender_no'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str | None] = mapped_column(String(20))
    contractor_name: Mapped[str | None] = mapped_column(String(200))
    store: Mapped[str | None] = mapped_column(String(150))
    material_type: Mapped[str | None] = mapped_column(String(60))
    item_serial_no: Mapped[str] = mapped_column(String(40))
    transaction_no: Mapped[str | None] = mapped_column(String(60))
    received_at: Mapped[datetime | None] = mapped_column(DateTime)
    installer_name: Mapped[str | None] = mapped_column(String(150))
    installer_code: Mapped[str | None] = mapped_column(String(40))
    installer_issued_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_file: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = mapped_column(DateTime)


class MeterCommArea(Base):
    __tablename__ = 'meter_comm_area'
    __table_args__ = (Index('ix_meter_comm_area', 'tender_no', 'circle_code', 'division_code', 'subdivision_code'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    circle_code: Mapped[str] = mapped_column(String(40), default='')
    division_code: Mapped[str] = mapped_column(String(40), default='')
    subdivision_code: Mapped[str] = mapped_column(String(40), default='')
    report_date: Mapped[date | None] = mapped_column(Date)  # HES report date of the project
    mdm_report_date: Mapped[date | None] = mapped_column(Date)
    total_mi: Mapped[int] = mapped_column(Integer, default=0)       # GEN_004B valid, installed <= report date
    total_mi_n3: Mapped[int] = mapped_column(Integer, default=0)    # GEN_010B valid, installed <= report date - 3
    never_comm: Mapped[int] = mapped_column(Integer, default=0)     # GEN_004A
    nc_not_in_hes: Mapped[int] = mapped_column(Integer, default=0)  #   meter not found in HES
    nc_not_registered: Mapped[int] = mapped_column(Integer, default=0)  # activation blank / '#'
    nc_inactive: Mapped[int] = mapped_column(Integer, default=0)    #   activation False
    nc_no_date: Mapped[int] = mapped_column(Integer, default=0)     #   activation True, no valid last communication
    comm_ever: Mapped[int] = mapped_column(Integer, default=0)      # activation True with a last communication date
    live: Mapped[int] = mapped_column(Integer, default=0)           # comm_ever, last communication <= 3 days ago
    non_comm: Mapped[int] = mapped_column(Integer, default=0)       # GEN_010A comm_ever, > 3 days ago
    hes_installed: Mapped[int] = mapped_column(Integer, default=0)  # GEN_012A meters registered in HES (True/False)
    missing_in_hes: Mapped[int] = mapped_column(Integer, default=0)  # valid WFM meters not registered in HES
    missing_in_wfm_hes: Mapped[int] = mapped_column(Integer, default=0)  # HES-registered meters with no valid WFM row
    wfm_meters: Mapped[int] = mapped_column(Integer, default=0)     # valid WFM meters (all dates), for the gaps
    wfm_meters_mdm: Mapped[int] = mapped_column(Integer, default=0)  # valid WFM meters installed <= MDM report date
    mdm_meters: Mapped[int] = mapped_column(Integer, default=0)     # GEN_008B meters in MDM, installed <= its report date
    mdm_matched: Mapped[int] = mapped_column(Integer, default=0)
    missing_in_mdm: Mapped[int] = mapped_column(Integer, default=0)
    missing_in_wfm_mdm: Mapped[int] = mapped_column(Integer, default=0)
    no_meter_no: Mapped[int] = mapped_column(Integer, default=0)    # valid WFM rows without a meter number
    # KPI 16: meters (rows) in the MDM SAT lists that carry a SAT number (SAT-1, SAT-2 ... all added up). Each SAT is counted in one area only (the area
    # of its first matched WFM meter; SATs with no matched meter on the project row), so areas add up exactly.
    sat_count: Mapped[int] = mapped_column(Integer, default=0)


class DevolutionArea(Base):
    """Per sub-division devolution snapshot, from the per-project "TN-nnD" tabs of the Meter Devolution Details
    workbook (a different, newer layout than the old month-heading meter_devolution table: one row per
    sub-division, current cumulative totals, no month). Replaced wholesale per project on each upload.
    mi / devolution / gap are the authoritative, cross-checked figures (summed from whichever columns a
    project's tab uses for them, since the column layout varies project to project); nsc / l2_approved are
    best-effort pass-through, not cross-checked."""
    __tablename__ = 'devolution_area'
    __table_args__ = (Index('ix_devolution_area', 'tender_no', 'circle_name', 'division_name', 'subdivision_name',
                            unique=True),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    circle_code: Mapped[str] = mapped_column(String(40), default='')
    division_code: Mapped[str] = mapped_column(String(40), default='')
    subdivision_code: Mapped[str] = mapped_column(String(40), default='')
    circle_name: Mapped[str] = mapped_column(String(150), default='')
    division_name: Mapped[str] = mapped_column(String(150), default='')
    subdivision_name: Mapped[str] = mapped_column(String(150), default='')
    mi: Mapped[int] = mapped_column(Integer, default=0)
    nsc: Mapped[int | None] = mapped_column(Integer)
    l2_approved: Mapped[int | None] = mapped_column(Integer)
    devolution: Mapped[int] = mapped_column(Integer, default=0)
    gap: Mapped[int] = mapped_column(Integer, default=0)          # always mi - devolution, not the file's own value
    pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))    # always devolution / mi, not the file's own value
    remark: Mapped[str | None] = mapped_column(String(300))
    storage_issue: Mapped[str | None] = mapped_column(String(10))  # Yes | No | None
    source_file: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = mapped_column(DateTime)


class ProjectPlan(Base):
    """Monthly MI target and SAT plan per project, from the "FY plan" workbook (one MI Target row and one SAT Plan
    row per project, a column per month). Months with no figure are stored as 0. Replaced per project and month on
    each upload."""
    __tablename__ = 'project_plan'
    __table_args__ = (Index('ix_project_plan', 'tender_no', 'month_start', unique=True),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    project_code: Mapped[str] = mapped_column(String(60), default='')   # as written in the file, e.g. JVVNL-GJV95
    month_start: Mapped[date] = mapped_column(Date)
    mi_target: Mapped[int] = mapped_column(Integer, default=0)
    sat_plan: Mapped[int] = mapped_column(Integer, default=0)
    source_file: Mapped[str] = mapped_column(String(200))
    loaded_at: Mapped[datetime] = mapped_column(DateTime)


class StockInventoryMonth(Base):
    """Per project and month, from the stock ledger: opening / closing value, consumption (issues to contractors)."""
    __tablename__ = 'stock_inventory_month'
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    month_start: Mapped[date] = mapped_column(Date, index=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    opening_value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    closing_value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    consumption_value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    days: Mapped[int] = mapped_column(Integer)
    inventory_days: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))


class WfmDayArea(Base):
    __tablename__ = 'wfm_mi_day_area'
    __table_args__ = (Index('ix_wfm_mi_day_area_date', 'work_date', 'tender_no'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_date: Mapped[date] = mapped_column(Date)
    tender_no: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(10))
    circle_code: Mapped[str | None] = mapped_column(String(40))
    division_code: Mapped[str | None] = mapped_column(String(40))
    subdivision_code: Mapped[str | None] = mapped_column(String(40))
    agency_name: Mapped[str | None] = mapped_column(String(150))
    is_valid: Mapped[bool] = mapped_column(Boolean)
    invalid_reason: Mapped[str | None] = mapped_column(String(120))
    rows: Mapped[int] = mapped_column(Integer)


class WcExceptionGroup(Base):
    """WC Consumer Exception Form (WFM) rows, counted per project, sub-division, reason (Exception Remark) and kind
    (Survey / Installation). One consumer is counted once per group. The Hindrances page is built from this table."""
    __tablename__ = 'wc_exception_group'
    __table_args__ = (Index('ix_wc_exc_tender_reason', 'tender_no', 'reason'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tender_no: Mapped[str] = mapped_column(String(20))
    discom: Mapped[str | None] = mapped_column(String(30))
    circle_code: Mapped[str] = mapped_column(String(40), default='')
    circle_name: Mapped[str | None] = mapped_column(String(150))
    division_code: Mapped[str] = mapped_column(String(40), default='')
    division_name: Mapped[str | None] = mapped_column(String(150))
    subdivision_code: Mapped[str] = mapped_column(String(40), default='')
    subdivision_name: Mapped[str | None] = mapped_column(String(150))
    reason: Mapped[str] = mapped_column(String(120))
    etype: Mapped[str] = mapped_column(String(20))
    meters: Mapped[int] = mapped_column(Integer)
    first_on: Mapped[date | None] = mapped_column(Date)
    last_on: Mapped[date | None] = mapped_column(Date)
    source_file: Mapped[str | None] = mapped_column(String(200))
    loaded_at: Mapped[datetime | None] = mapped_column(DateTime)


class HindranceArea(Base):
    """Open installation hindrances per month, project, sub-division and reason (Exception Remark), counted as at the
    month's cutoff (the last day of a past month, today for the current one). Built from wc_exception_group
    (WC Consumer Exception Form, kind = Installation) by build_hindrance_area(); the 'hindrance' Data API reads it.

      blocked_mi       meter installations blocked by hindrances (consumers with an open installation exception)
      age_meter_days   SUM over those consumers of (cutoff - earliest survey date) - the numerator of the average ageing
      max_age_days     the oldest open hindrance in the row
      b0_7 .. b_gt60   how many of them are 0-7, 8-15, 16-30, 31-60 and more than 60 days old
    """
    __tablename__ = 'hindrance_area'
    __table_args__ = (Index('ix_hindrance_area_month', 'month_start', 'tender_no'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    month_start: Mapped[date] = mapped_column(Date)
    cutoff_date: Mapped[date] = mapped_column(Date)
    tender_no: Mapped[str] = mapped_column(String(20))
    discom: Mapped[str | None] = mapped_column(String(30))
    circle_code: Mapped[str] = mapped_column(String(40), default='')
    division_code: Mapped[str] = mapped_column(String(40), default='')
    subdivision_code: Mapped[str] = mapped_column(String(40), default='')
    reason: Mapped[str] = mapped_column(String(120))
    blocked_mi: Mapped[int] = mapped_column(Integer, default=0)
    age_meter_days: Mapped[int] = mapped_column(BigInteger, default=0)
    max_age_days: Mapped[int] = mapped_column(Integer, default=0)
    b0_7: Mapped[int] = mapped_column(Integer, default=0)
    b8_15: Mapped[int] = mapped_column(Integer, default=0)
    b16_30: Mapped[int] = mapped_column(Integer, default=0)
    b31_60: Mapped[int] = mapped_column(Integer, default=0)
    b_gt60: Mapped[int] = mapped_column(Integer, default=0)
    # FILE = worked out month by month from the consumer rows of the uploaded form; GROUPS = today's snapshot from wc_exception_group
    basis: Mapped[str] = mapped_column(String(10), default='GROUPS', server_default='GROUPS')
