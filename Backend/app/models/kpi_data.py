"""Raw / processed source datasets that feed the KPI library (GEN_xxx)."""
from datetime import date
from decimal import Decimal
from sqlalchemy import String, Boolean, Numeric, Date, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class MIPlanActual(Base, TimestampMixin):
    """Monthly meter-installation plan vs actual per circle / CI (GEN_001)."""
    __tablename__ = 'mi_plan_actual'
    __table_args__ = (UniqueConstraint('circle_code', 'month_start'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project: Mapped[str] = mapped_column(String(20))
    circle_code: Mapped[str] = mapped_column(String(20))
    ci_name: Mapped[str] = mapped_column(String(100))
    month_start: Mapped[date] = mapped_column(Date)
    plan: Mapped[int] = mapped_column(Integer)
    actual: Mapped[int] = mapped_column(Integer)
    is_mtd: Mapped[bool] = mapped_column(Boolean, default=False)


class SATProgress(Base, TimestampMixin):
    """Site Acceptance Tests completed and reported to Discom (GEN_002)."""
    __tablename__ = 'sat_progress'
    __table_args__ = (UniqueConstraint('project', 'month_start'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project: Mapped[str] = mapped_column(String(20))
    month_start: Mapped[date] = mapped_column(Date)
    plan: Mapped[int] = mapped_column(Integer)
    actual: Mapped[int] = mapped_column(Integer)
    cumulative: Mapped[int] = mapped_column(Integer)


class MeterDevolution(Base, TimestampMixin):
    """Old-meter devolution tracker (GEN_003). scope = cumulative MI - NSC installed; gap = scope - devolved."""
    __tablename__ = 'meter_devolution'
    __table_args__ = (UniqueConstraint('project', 'month_start', 'meter_type'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project: Mapped[str] = mapped_column(String(20))
    month_start: Mapped[date] = mapped_column(Date)
    meter_type: Mapped[str] = mapped_column(String(20))
    cumulative_mi: Mapped[int] = mapped_column(Integer)
    nsc_installed: Mapped[int | None] = mapped_column(Integer)
    scope: Mapped[int] = mapped_column(Integer)
    devolved: Mapped[int] = mapped_column(Integer)
    gap: Mapped[int] = mapped_column(Integer)


class NeverCommRecord(Base, TimestampMixin):
    """Never-communicating meters with ageing buckets (GEN_004 / 004a / 004b)."""
    __tablename__ = 'never_comm'
    __table_args__ = (UniqueConstraint('project', 'month_start'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project: Mapped[str] = mapped_column(String(20))
    month_start: Mapped[date] = mapped_column(Date)
    total_cases: Mapped[int] = mapped_column(Integer)
    age_3_30: Mapped[int] = mapped_column(Integer)
    age_30_60: Mapped[int] = mapped_column(Integer)
    age_60_90: Mapped[int] = mapped_column(Integer)
    age_90_180: Mapped[int] = mapped_column(Integer)
    age_gt_180: Mapped[int] = mapped_column(Integer)
    cumulative_mi: Mapped[int] = mapped_column(Integer)
    percent: Mapped[Decimal] = mapped_column(Numeric(10, 6))


class SLAPenalty(Base, TimestampMixin):
    """AMISP SLA penalty by requirement, month and circle (GEN_005)."""
    __tablename__ = 'sla_penalty'
    __table_args__ = (UniqueConstraint('sl_no', 'month_start', 'circle_code'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    sl_no: Mapped[int] = mapped_column(Integer)
    data_type: Mapped[str] = mapped_column(String(200))
    requirement: Mapped[str] = mapped_column(String(30))
    time_duration: Mapped[str | None] = mapped_column(String(50))
    penalty_calculation: Mapped[str | None] = mapped_column(Text)
    penalty_rule: Mapped[str | None] = mapped_column(Text)
    max_penalty: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    month_start: Mapped[date] = mapped_column(Date)
    circle_code: Mapped[str] = mapped_column(String(20))
    penalty_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4))


class WfmMdmSync(Base, TimestampMixin):
    """WFM vs MDM meter count snapshots (GEN_008). gap_wfm_mdm = WFM - MDM; gap_l2 as reported in the tracker."""
    __tablename__ = 'wfm_mdm_sync'
    __table_args__ = (UniqueConstraint('as_on_date', 'package', 'meter_type'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    as_on_date: Mapped[date] = mapped_column(Date)
    package: Mapped[str] = mapped_column(String(20))
    meter_type: Mapped[str] = mapped_column(String(20))
    meters_wfm: Mapped[int] = mapped_column(Integer)
    l1_approved: Mapped[int] = mapped_column(Integer)
    l2_approved: Mapped[int] = mapped_column(Integer)
    meters_mdm: Mapped[int] = mapped_column(Integer)
    gap_l2: Mapped[int] = mapped_column(Integer)
    gap_wfm_mdm: Mapped[int] = mapped_column(Integer)


class InvoiceSubmission(Base, TimestampMixin):
    """Monthly invoice submission status per circle / CI."""
    __tablename__ = 'invoice_submission'
    __table_args__ = (UniqueConstraint('circle_code', 'month_start'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project: Mapped[str] = mapped_column(String(20))
    circle_code: Mapped[str] = mapped_column(String(20))
    ci_name: Mapped[str] = mapped_column(String(100))
    month_start: Mapped[date] = mapped_column(Date)
    submitted: Mapped[bool] = mapped_column(Boolean)
    raw_value: Mapped[str] = mapped_column(String(50))


class InstallerProductivityMonthly(Base, TimestampMixin):
    """Monthly MI-per-person calculation detail (GEN_009 / 009a)."""
    __tablename__ = 'installer_productivity_monthly'
    __table_args__ = (UniqueConstraint('scope', 'month_start'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    scope: Mapped[str] = mapped_column(String(20))
    role_owner: Mapped[str] = mapped_column(String(100))
    month_start: Mapped[date] = mapped_column(Date)
    coverage: Mapped[str] = mapped_column(String(20))
    valid_mi: Mapped[int] = mapped_column(Integer)
    installer_days: Mapped[int] = mapped_column(Integer)
    activity_days: Mapped[int] = mapped_column(Integer)
    days_used: Mapped[int] = mapped_column(Integer)
    avg_active_installers: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    mi_per_person: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    mi_per_installer_day: Mapped[Decimal] = mapped_column(Numeric(12, 4))


class InstallerProductivityDaily(Base, TimestampMixin):
    """Daily installation extract per scope (TN95 and its circles)."""
    __tablename__ = 'installer_productivity_daily'
    __table_args__ = (UniqueConstraint('scope', 'work_date'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    scope: Mapped[str] = mapped_column(String(20))
    work_date: Mapped[date] = mapped_column(Date)
    source_rows: Mapped[int] = mapped_column(Integer)
    missing_response_id: Mapped[int] = mapped_column(Integer)
    duplicate_response_id: Mapped[int] = mapped_column(Integer)
    unusable_installer_id: Mapped[int] = mapped_column(Integer)
    installer_days: Mapped[int] = mapped_column(Integer)
    valid_mi: Mapped[int] = mapped_column(Integer)
    activity_flag: Mapped[bool] = mapped_column(Boolean)
