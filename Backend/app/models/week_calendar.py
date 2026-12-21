"""Week calendar (Administration): how the company splits each month into reporting weeks.

One company-wide rule (week_calendar_rule, a single row) builds every month's weeks. An administrator can replace
the weeks of any month by hand (week_calendar_week rows for that month); a month with rows uses them, any other
month follows the rule. Every change is written to week_calendar_audit.
"""
from datetime import date

from sqlalchemy import Date, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.entities import uid


class WeekCalendarRule(Base, TimestampMixin):
    __tablename__ = 'week_calendar_rule'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    # DAY1 = fixed blocks from the 1st (1-7, 8-14, ...); MON..SUN = weeks start on that weekday
    week_start: Mapped[str] = mapped_column(String(10), default='DAY1')
    block_days: Mapped[int] = mapped_column(Integer, default=7)  # DAY1 only: days per block
    # What happens to a short week at the start / end of the month: MERGE into its neighbour, or KEEP it
    short_week: Mapped[str] = mapped_column(String(10), default='MERGE')
    min_days: Mapped[int] = mapped_column(Integer, default=4)  # a week shorter than this is "short"
    weekly_off: Mapped[str] = mapped_column(String(40), default='SUN')  # comma list of MON..SUN, not counted
    updated_by: Mapped[str | None] = mapped_column(String(100))


class WeekCalendarWeek(Base, TimestampMixin):
    __tablename__ = 'week_calendar_week'
    __table_args__ = (UniqueConstraint('month', 'week_no', name='uq_week_calendar_week_month_no'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    month: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    week_no: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    working_days: Mapped[int] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(String(60))
    updated_by: Mapped[str | None] = mapped_column(String(100))


class WeekCalendarAudit(Base, TimestampMixin):
    __tablename__ = 'week_calendar_audit'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(30))  # RULE | MONTH_SET | MONTH_RESET
    month: Mapped[str | None] = mapped_column(String(7), index=True)
    detail: Mapped[str | None] = mapped_column(Text)
