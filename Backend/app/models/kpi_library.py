"""KPI Library: versioned KPI definitions, data APIs, formula tests, maker-checker workflow and engine results."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import String, Boolean, ForeignKey, Date, DateTime, Text, Integer, Numeric, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class DataApi(Base, TimestampMixin):
    """Admin-defined API over a registered source dataset: filters + group-by + measures (aggregations / formulas)."""
    __tablename__ = 'kl_data_api'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)  # URL slug
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    dataset: Mapped[str] = mapped_column(String(60))
    group_by: Mapped[str | None] = mapped_column(String(60))  # dimension field, NULL = one row per period
    filters: Mapped[str] = mapped_column(Text, default='[]')  # JSON [{field, op, value}]
    measures: Mapped[str] = mapped_column(Text, default='[]')  # JSON [{name, agg, field} | {name, expr}]
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = mapped_column(String(100))
    updated_by: Mapped[str | None] = mapped_column(String(100))


class KpiVersion(Base, TimestampMixin):
    """One version of a KPI definition. KPI Code is the stable identifier across versions."""
    __tablename__ = 'kl_kpi_version'
    __table_args__ = (UniqueConstraint('kpi_code', 'version_no'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kpi_code: Mapped[str] = mapped_column(String(50), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    # DRAFT | SUBMITTED | RETURNED | REJECTED | APPROVED (scheduled) | PUBLISHED | SUPERSEDED | SUSPENDED | RETIRED
    status: Mapped[str] = mapped_column(String(20), default='DRAFT', index=True)
    name: Mapped[str] = mapped_column(String(200))
    definition: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(30))
    category: Mapped[str | None] = mapped_column(String(60))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))
    frequency: Mapped[str | None] = mapped_column(String(20))
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    # Calculation & sources
    source_mode: Mapped[str] = mapped_column(String(20), default='FORMULA')  # FORMULA | ROLLUP
    operands: Mapped[str] = mapped_column(Text, default='{}')  # JSON {name: {api, measure, filter{}, rollup}}
    plan_mode: Mapped[str] = mapped_column(String(20), default='FORMULA')  # FORMULA | CONSTANT | NONE
    plan_constant: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    plan_formula: Mapped[str | None] = mapped_column(Text)
    actual_formula: Mapped[str | None] = mapped_column(Text)
    precision: Mapped[int] = mapped_column(Integer, default=2)
    rounding: Mapped[str] = mapped_column(String(20), default='HALF_UP')
    missing_data_rule: Mapped[str | None] = mapped_column(String(20))  # NO_RESULT | ZERO
    zero_denominator_rule: Mapped[str | None] = mapped_column(String(20))  # NO_RESULT | ZERO
    direction: Mapped[str | None] = mapped_column(String(20))  # HIGHER | LOWER | RANGE
    polarity_type: Mapped[str | None] = mapped_column(String(30))  # Achievement+ / Consistency+ / Limit Loss- ...
    lower_limit: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    upper_limit: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    floor_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    cap_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    boundary_inclusive: Mapped[bool] = mapped_column(Boolean, default=True)
    # Frequency & aggregation
    horizontal_aggregation: Mapped[str | None] = mapped_column(String(30))  # SUM | AVERAGE | FIRST | LAST | RATIO_OF_SUMS
    vertical_aggregation: Mapped[str | None] = mapped_column(String(30))  # SUM | AVERAGE | RATIO_OF_SUMS | NONE
    parent_code: Mapped[str | None] = mapped_column(String(50))
    contribution_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    in_scorecard: Mapped[bool] = mapped_column(Boolean, default=True)
    # Workflow
    revision_reason: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    config_hash: Mapped[str | None] = mapped_column(String(64))
    editors: Mapped[str] = mapped_column(Text, default='[]')  # JSON list of employee ids who edited the draft
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))
    submitted_by_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[str | None] = mapped_column(Text)  # locked review snapshot (JSON)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_remarks: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publication_ref: Mapped[str | None] = mapped_column(String(40))
    publication_error: Mapped[str | None] = mapped_column(String(500))
    batch_id: Mapped[str | None] = mapped_column(String(40))
    # Suspension / retirement request (routed for approval)
    lifecycle_action: Mapped[str | None] = mapped_column(String(20))  # SUSPEND | RETIRE
    lifecycle_reason: Mapped[str | None] = mapped_column(Text)
    lifecycle_effective: Mapped[date | None] = mapped_column(Date)
    lifecycle_status: Mapped[str | None] = mapped_column(String(20))  # PENDING | APPROVED | REJECTED
    lifecycle_requested_by_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))
    lifecycle_reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))


class KpiTestCase(Base, TimestampMixin):
    __tablename__ = 'kl_test_case'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey('kl_kpi_version.id'), index=True)
    name: Mapped[str] = mapped_column(String(150))
    case_type: Mapped[str] = mapped_column(String(20))  # NORMAL | BOUNDARY | MISSING | ZERO_DEN
    target: Mapped[str] = mapped_column(String(20), default='ACTUAL')  # ACTUAL | PLAN
    inputs: Mapped[str] = mapped_column(Text, default='{}')  # JSON {operand: number | null}
    expected_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    expect_no_result: Mapped[bool] = mapped_column(Boolean, default=False)
    actual_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    result: Mapped[str | None] = mapped_column(String(10))  # PASS | FAIL | None (not run / invalidated)
    message: Mapped[str | None] = mapped_column(String(300))
    run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    config_hash: Mapped[str | None] = mapped_column(String(64))


class KpiUploadBatch(Base, TimestampMixin):
    __tablename__ = 'kl_upload_batch'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    batch_code: Mapped[str] = mapped_column(String(40), unique=True)
    file_name: Mapped[str] = mapped_column(String(255))
    file_hash: Mapped[str] = mapped_column(String(64), index=True)
    template_version: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # INVALID | VALIDATED | STAGED
    result: Mapped[str] = mapped_column(Text, default='{}')  # JSON rows / errors / classification
    staged_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str | None] = mapped_column(String(100))


class KpiChangeRequest(Base, TimestampMixin):
    __tablename__ = 'kl_change_request'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    kpi_code: Mapped[str] = mapped_column(String(50), index=True)
    version_id: Mapped[str | None] = mapped_column(ForeignKey('kl_kpi_version.id'))
    reporting_period: Mapped[str | None] = mapped_column(String(7))  # YYYY-MM
    reason: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='OPEN')  # OPEN | IN_REVIEW | RESOLVED | REJECTED
    raised_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))
    assigned_to_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'))
    resolution: Mapped[str | None] = mapped_column(Text)


class KpiLibraryAudit(Base, TimestampMixin):
    __tablename__ = 'kl_audit'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kpi_code: Mapped[str | None] = mapped_column(String(50), index=True)
    version_id: Mapped[str | None] = mapped_column(String(36))
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(Text)


class KpiCalcResult(Base, TimestampMixin):
    """Engine output per KPI / owner / period, with the version and operand values used (traceability)."""
    __tablename__ = 'kl_calc_result'
    __table_args__ = (UniqueConstraint('kpi_code', 'employee_id', 'period_start'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    kpi_code: Mapped[str] = mapped_column(String(50), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey('kl_kpi_version.id'))
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))
    period_start: Mapped[date] = mapped_column(Date)
    plan_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    actual_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    achievement_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    status: Mapped[str] = mapped_column(String(20))  # OK | NO_RESULT | ERROR
    message: Mapped[str | None] = mapped_column(String(500))
    operand_values: Mapped[str] = mapped_column(Text, default='{}')
    run_ref: Mapped[str | None] = mapped_column(String(40))


class KpiPeriodLock(Base, TimestampMixin):
    """Locked reporting cycle: the engine never rewrites results for a locked month."""
    __tablename__ = 'kl_period_lock'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    period_start: Mapped[date] = mapped_column(Date, unique=True)
    locked_by: Mapped[str] = mapped_column(String(100))
