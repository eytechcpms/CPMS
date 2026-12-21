"""KPI access control: per-user KPI grants / revokes and team-visibility grants (on top of kpi_designation)."""
from decimal import Decimal

from sqlalchemy import String, ForeignKey, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class KpiUserAccess(Base, TimestampMixin):
    """GRANT = extra KPI for this person; REVOKE = hide a KPI their designation would give them."""
    __tablename__ = 'kpi_user_access'
    __table_args__ = (UniqueConstraint('employee_id', 'kpi_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    kpi_id: Mapped[str] = mapped_column(ForeignKey('kpi_master.id'), index=True)
    mode: Mapped[str] = mapped_column(String(10))  # GRANT | REVOKE
    granted_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))
    remarks: Mapped[str | None] = mapped_column(String(300))


class KpiPersonWeight(Base, TimestampMixin):
    """Weightage (%) of a KPI in one person's score, set by their manager (or an admin) with the KPI access.
    A person's weights total 100; with no weights the score is the plain average of their scored KPIs."""
    __tablename__ = 'kpi_person_weight'
    __table_args__ = (UniqueConstraint('employee_id', 'kpi_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    kpi_id: Mapped[str] = mapped_column(ForeignKey('kpi_master.id'), index=True)
    weight: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    set_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))


class TeamViewGrant(Base, TimestampMixin):
    """Per-person override of whose scorecards / KPI data they may see below them."""
    __tablename__ = 'kpi_team_view_grant'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), unique=True)
    scope: Mapped[str] = mapped_column(String(10))  # NONE | DIRECT | SUBTREE
    granted_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))
    remarks: Mapped[str | None] = mapped_column(String(300))


class DesignationTeamView(Base, TimestampMixin):
    """Default team visibility for a designation (EH/CPM see their whole tree, CI their direct reports, ...)."""
    __tablename__ = 'kpi_designation_team_view'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    designation_code: Mapped[str] = mapped_column(String(30), unique=True)
    scope: Mapped[str] = mapped_column(String(10))  # NONE | DIRECT | SUBTREE


class KpiAccessAudit(Base, TimestampMixin):
    __tablename__ = 'kpi_access_audit'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str | None] = mapped_column(String(150))
    detail: Mapped[str | None] = mapped_column(Text)
