"""Approval workflow: a request raised by a person goes to their reporting manager, who approves, rejects or sends it
back; every step is written to approval_event so the whole life cycle can be tracked.

Status life cycle:
  SUBMITTED  waiting for the approver
  RETURNED   the approver sent it back for changes; the requester edits and resubmits (-> SUBMITTED)
  APPROVED   approved; the change was applied (applied_at set) or could not be (apply_error set)
  REJECTED   refused (final)
  CANCELLED  withdrawn by the requester (final)
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Identity, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.entities import uid


def now():
    return datetime.now(timezone.utc)


class ApprovalRequest(Base, TimestampMixin):
    __tablename__ = 'approval_request'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    seq: Mapped[int] = mapped_column(Integer, Identity(start=1), unique=True)   # APR-00001
    type: Mapped[str] = mapped_column(String(20), index=True)                   # GENERAL | PLAN | KPI_ACCESS | AREA
    title: Mapped[str] = mapped_column(String(200))
    details: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[str | None] = mapped_column(Text)                           # JSON the type needs to apply the change
    requester_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    approver_id: Mapped[str | None] = mapped_column(ForeignKey('employee_master.id'), index=True)
    status: Mapped[str] = mapped_column(String(12), default='SUBMITTED', index=True)
    priority: Mapped[str] = mapped_column(String(8), default='NORMAL')          # LOW | NORMAL | HIGH
    level: Mapped[int] = mapped_column(Integer, default=1)                      # 1 = reporting manager, 2+ = escalated
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_id: Mapped[str | None] = mapped_column(String(36))
    decision_note: Mapped[str | None] = mapped_column(String(1000))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    apply_error: Mapped[str | None] = mapped_column(String(500))


class ApprovalEvent(Base):
    __tablename__ = 'approval_event'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    request_id: Mapped[str] = mapped_column(ForeignKey('approval_request.id'), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    actor_id: Mapped[str | None] = mapped_column(String(36))
    actor_name: Mapped[str | None] = mapped_column(String(150))
    action: Mapped[str] = mapped_column(String(14))   # RAISED RESUBMITTED COMMENTED APPROVED REJECTED RETURNED CANCELLED REASSIGNED ESCALATED APPLIED APPLY_FAILED
    from_status: Mapped[str | None] = mapped_column(String(12))
    to_status: Mapped[str | None] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(String(1000))
