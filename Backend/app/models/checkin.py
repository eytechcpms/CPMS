"""Check-in Management: periodic structured check-ins, assignee responses and in-app notifications."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import String, Boolean, ForeignKey, Date, DateTime, Text, Integer, Numeric, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class CheckinType(Base, TimestampMixin):
    __tablename__ = 'checkin_type'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    period: Mapped[str] = mapped_column(String(20))  # WEEKLY | MONTHLY | QUARTERLY | HALF_YEARLY | YEARLY | ADHOC
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Checkin(Base, TimestampMixin):
    __tablename__ = 'checkin'
    __table_args__ = (
        Index('ux_checkin_request_key', 'request_key', unique=True,
              mssql_where=text('request_key IS NOT NULL'), sqlite_where=text('request_key IS NOT NULL')),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True)
    type_code: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(200))
    checkin_date: Mapped[date] = mapped_column(Date)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    accepting: Mapped[bool] = mapped_column(Boolean, default=True, index=True)  # True = Accepting, False = Closed
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)  # deletes archive; history is kept
    request_key: Mapped[str | None] = mapped_column(String(64))
    updated_by: Mapped[str | None] = mapped_column(String(100))


class CheckinAssignee(Base, TimestampMixin):
    __tablename__ = 'checkin_assignee'
    __table_args__ = (UniqueConstraint('checkin_id', 'employee_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    checkin_id: Mapped[str] = mapped_column(ForeignKey('checkin.id'), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    status: Mapped[str] = mapped_column(String(20), default='PENDING')  # PENDING | SUBMITTED
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notify_error: Mapped[str | None] = mapped_column(String(300))


class CheckinCard(Base, TimestampMixin):
    __tablename__ = 'checkin_card'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    checkin_id: Mapped[str] = mapped_column(ForeignKey('checkin.id'), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)  # response owner
    category: Mapped[str] = mapped_column(String(20))  # HITS | IMPROVEMENT | PRIORITY | SUPPORT
    body: Mapped[str] = mapped_column(Text)
    author_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'))


class CheckinKpiValue(Base, TimestampMixin):
    __tablename__ = 'checkin_kpi_value'
    __table_args__ = (UniqueConstraint('checkin_id', 'employee_id', 'kpi_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    checkin_id: Mapped[str] = mapped_column(ForeignKey('checkin.id'), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    kpi_id: Mapped[str] = mapped_column(ForeignKey('kpi_master.id'))
    actual_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    updated_by: Mapped[str | None] = mapped_column(String(100))


class CheckinActivity(Base, TimestampMixin):
    __tablename__ = 'checkin_activity'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    checkin_id: Mapped[str] = mapped_column(ForeignKey('checkin.id'), index=True)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(String(500))


class AppNotification(Base, TimestampMixin):
    """In-app notification inbox (bell icon)."""
    __tablename__ = 'app_notification'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employee_master.id'), index=True)
    category: Mapped[str] = mapped_column(String(30))  # CHECKIN | ...
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(String(1000))
    link_view: Mapped[str | None] = mapped_column(String(50))
    link_ref: Mapped[str | None] = mapped_column(String(36))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
