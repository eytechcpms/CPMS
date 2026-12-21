"""Month calendar (Setup > Month Calendar): holidays and the number of working days of each month.

  month_calendar_holiday  one row per holiday: the date, its name, and the project it applies to (tender_no 'ALL' =
                          every project). A project's holidays are the ALL ones plus its own.
  month_calendar_month    optional, per month and project ('ALL' = every project): an explicit working-day count for
                          the month that wins over the computed one (calendar days - weekly offs - holidays).
  month_calendar_audit    every change.
The weekly off days come from the Week calendar rule (week_calendar_rule.weekly_off). app/services/workdays.py reads
these tables for every working-day calculation (Today, Command centre, Plan pages, My KPIs periods).
"""
from datetime import date

from sqlalchemy import Date, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.entities import uid

ALL = 'ALL'


class MonthCalendarHoliday(Base, TimestampMixin):
    __tablename__ = 'month_calendar_holiday'
    __table_args__ = (UniqueConstraint('tender_no', 'holiday_date', name='uq_month_calendar_holiday_tender_date'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    month: Mapped[str] = mapped_column(String(7), index=True)          # YYYY-MM of holiday_date
    tender_no: Mapped[str] = mapped_column(String(20), default=ALL)     # 'ALL' or a project's tender number
    holiday_date: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(120))
    updated_by: Mapped[str | None] = mapped_column(String(100))


class MonthCalendarMonth(Base, TimestampMixin):
    __tablename__ = 'month_calendar_month'
    __table_args__ = (UniqueConstraint('month', 'tender_no', name='uq_month_calendar_month_month_tender'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    month: Mapped[str] = mapped_column(String(7))                       # YYYY-MM
    tender_no: Mapped[str] = mapped_column(String(20), default=ALL)
    working_days: Mapped[int | None] = mapped_column(Integer)           # explicit override; NULL = computed
    remarks: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[str | None] = mapped_column(String(100))


class MonthCalendarAudit(Base, TimestampMixin):
    __tablename__ = 'month_calendar_audit'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(30))   # HOLIDAY_ADD | HOLIDAY_REMOVE | DAYS_SET | DAYS_CLEAR | COPY
    month: Mapped[str | None] = mapped_column(String(7), index=True)
    tender_no: Mapped[str | None] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(Text)
