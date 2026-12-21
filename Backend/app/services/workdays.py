"""Working days: the one place that says whether a day is worked and how many working days a span or a month has.

A day is a working day unless it is
  * a weekly off day of the Week calendar rule (Setup > Week Calendar, week_calendar_rule.weekly_off; default Sunday), or
  * a holiday of the Month calendar (Setup > Month Calendar, month_calendar_holiday) - the 'ALL' holidays apply to
    every project, a project's own holidays to that project only.
A month's working-day total is the explicit number an administrator set for it (month_calendar_month.working_days:
the project's own row, else the 'ALL' row) when there is one, else the count of its working days.

    is_working(day, tender=None)          True / False
    working_days(a, b, tender=None)       working days from a to b, both included (holidays and offs skipped)
    month_working_days(month, tender=None)  the month's total (override, else counted)

The tables are tiny: they are read into memory by `await load(db)` (refreshed every 60 s, and at once after a save
through `clear()`), so the functions above are synchronous and cheap (pages call them thousands of times).
tender=None reads the request's scope (`scope`, set by the page builders when the person reads a single project),
else the 'ALL' calendar.
"""
import bisect
import calendar
import time
from contextvars import ContextVar
from datetime import date, timedelta

DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
ALL = 'ALL'
TTL = 60.0

scope: ContextVar[str | None] = ContextVar('workdays_tender', default=None)

_C: dict = {'at': -1e9, 'off': {6}, 'hol': {}, 'names': {}, 'ovr': {}, 'merged': {}}


def clear() -> None:
    _C['at'] = -1e9


async def load(db, force: bool = False) -> None:
    if not force and time.monotonic() - _C['at'] < TTL:
        return
    from sqlalchemy import select, text
    from app.models.month_calendar import MonthCalendarHoliday, MonthCalendarMonth
    from app.models.week_calendar import WeekCalendarRule
    # Ask first whether the tables exist (no failing statement, so no rollback that would expire the caller's objects).
    have = set((await db.execute(text(
        "SELECT name FROM sys.tables WHERE name IN ('week_calendar_rule', 'month_calendar_holiday', 'month_calendar_month')"
    ))).scalars().all())
    off_txt = (await db.scalar(select(WeekCalendarRule.weekly_off).limit(1))) if 'week_calendar_rule' in have else None
    hols = (await db.execute(select(MonthCalendarHoliday.tender_no, MonthCalendarHoliday.holiday_date,
                                    MonthCalendarHoliday.name))).all() if 'month_calendar_holiday' in have else []
    months = (await db.execute(select(MonthCalendarMonth.month, MonthCalendarMonth.tender_no,
                                      MonthCalendarMonth.working_days))).all() if 'month_calendar_month' in have else []
    offs = [x for x in ((off_txt if off_txt is not None else 'SUN') or '').split(',') if x in DAYS]
    hol: dict[str, set] = {}
    names: dict = {}
    for t, d, n in hols:
        hol.setdefault(t or ALL, set()).add(d)
        names[(t or ALL, d)] = n
    _C.update(at=time.monotonic(), off={DAYS.index(o) for o in offs}, hol=hol, names=names,
              ovr={(m, t or ALL): n for m, t, n in months if n is not None}, merged={})


def _tender(tender):
    return tender if tender is not None else scope.get()


def _holidays(tender) -> list[date]:
    """Sorted holidays of the scope that fall on a day that is not a weekly off (so they are not counted twice)."""
    key = tender or ALL
    got = _C['merged'].get(key)
    if got is None:
        s = set(_C['hol'].get(ALL, ()))
        if tender and tender != ALL:
            s |= _C['hol'].get(tender, set())
        got = _C['merged'][key] = sorted(d for d in s if d.weekday() not in _C['off'])
    return got


def holiday_name(d: date, tender=None) -> str | None:
    t = _tender(tender)
    return _C['names'].get((t, d)) if t and (t, d) in _C['names'] else _C['names'].get((ALL, d))


def weekly_off() -> set[int]:
    return set(_C['off'])


def is_working(d: date, tender=None) -> bool:
    if d.weekday() in _C['off']:
        return False
    h = _holidays(_tender(tender))
    i = bisect.bisect_left(h, d)
    return not (i < len(h) and h[i] == d)


def working_days(a: date, b: date, tender=None) -> int:
    """Working days from a to b, both included: weekly offs and holidays skipped (arithmetic, no day loop)."""
    if b < a:
        return 0
    off = _C['off']
    days = (b - a).days + 1
    weeks, rest = divmod(days, 7)
    n = weeks * (7 - len(off))
    wd = a.weekday()
    for i in range(rest):
        n += (wd + i) % 7 not in off
    h = _holidays(_tender(tender))
    if h:
        n -= bisect.bisect_right(h, b) - bisect.bisect_left(h, a)
    return max(n, 0)


def month_override(m: date, tender=None) -> int | None:
    ym = f'{m:%Y-%m}'
    t = _tender(tender)
    if t and t != ALL and (ym, t) in _C['ovr']:
        return _C['ovr'][(ym, t)]
    return _C['ovr'].get((ym, ALL))


def month_working_days(m: date, tender=None) -> int:
    """The month's working-day total: the administrator's number for the month when set, else the counted days."""
    o = month_override(m, tender)
    if o is not None:
        return o
    first = m.replace(day=1)
    return working_days(first, first.replace(day=calendar.monthrange(m.year, m.month)[1]), tender)


def counted_month_days(m: date, tender=None) -> int:
    first = m.replace(day=1)
    return working_days(first, first.replace(day=calendar.monthrange(m.year, m.month)[1]), tender)


def days_of(a: date, b: date, tender=None) -> list[date]:
    out, d = [], a
    while d <= b:
        if is_working(d, tender):
            out.append(d)
        d += timedelta(days=1)
    return out
