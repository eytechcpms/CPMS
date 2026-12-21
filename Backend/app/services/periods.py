"""Reporting periods used across the app: Day, Week, Month, Quarter, Half-year and Year.

  DAY      one date                                   key 2026-12-07
  WEEK     a week of the admin Week calendar          key 2026-12-W2   (weeks never cross a month end)
  MONTH    a calendar month                           key 2026-12
  QUARTER  financial-year quarter (Q1 = Apr-Jun)      key FY2026-Q3    (FY2026 = Apr 2026 - Mar 2027)
  HALF     financial-year half (H1 = Apr-Sep)         key FY2026-H1
  YEAR     financial year (Apr-Mar)                   key FY2026

Targets, plans and actuals are kept per month. A period covers one or more months, each fully or in part:
`parts` gives every month in the period with the share of its working days the period covers (1 = whole month).
Working days follow the Week calendar's weekly off days and the Month calendar's holidays and month totals
(app/services/workdays.py).
"""
import calendar
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.management.week_calendar.service import WeekCalendarService, working_days

TYPES = [
    {'id': 'DAY', 'label': 'Day'}, {'id': 'WEEK', 'label': 'Week'}, {'id': 'MONTH', 'label': 'Month'},
    {'id': 'QUARTER', 'label': 'Quarter'}, {'id': 'HALF', 'label': 'Half-yearly'}, {'id': 'YEAR', 'label': 'Yearly'},
]
TYPE_IDS = {t['id'] for t in TYPES}
FY_START = 4  # April


def _m_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def _fy(d: date) -> int:
    return d.year if d.month >= FY_START else d.year - 1


def _fy_label(fy: int) -> str:
    return f'FY {fy}-{str(fy + 1)[2:]}'


class Periods:
    def __init__(self, db: AsyncSession):
        self.cal = WeekCalendarService(db, None, set())
        self._rule = None
        self._months: dict[str, dict] = {}

    async def rule(self) -> dict:
        if self._rule is None:
            self._rule = await self.cal.rule()
        return self._rule

    async def month(self, d: date) -> dict:
        ym = f'{d:%Y-%m}'
        if ym not in self._months:
            self._months[ym] = await self.cal.month(ym, await self.rule())
        return self._months[ym]

    async def wdays(self, a: date, b: date) -> int:
        """Working days a..b: weekly offs (Week calendar) and holidays (Month calendar) skipped (app/services/workdays)."""
        from app.services import workdays
        await workdays.load(self.cal.db)
        return workdays.working_days(a, b)

    async def month_wdays(self, m: date) -> int:
        """The month's total: the Month calendar's number when an administrator set one, else the counted days."""
        from app.services import workdays
        await workdays.load(self.cal.db)
        return workdays.month_working_days(m)

    # ------------------------------------------------------------------ key <-> range
    async def _range(self, ptype: str, key: str) -> tuple[date, date, str]:
        try:
            if ptype == 'DAY':
                d = date.fromisoformat(key)
                return d, d, f'{d:%a, %d %b %Y}'
            if ptype == 'MONTH':
                y, m = (int(x) for x in key.split('-')[:2])
                d = date(y, m, 1)
                return d, _m_end(d), f'{d:%B %Y}'
            if ptype == 'WEEK':
                ym, w = key.rsplit('-W', 1)
                y, m = (int(x) for x in ym.split('-'))
                weeks = (await self.month(date(y, m, 1)))['weeks']
                wk = weeks[int(w) - 1]
                a, b = date.fromisoformat(wk['start']), date.fromisoformat(wk['end'])
                return a, b, f'{wk["label"]} · {a:%d %b} – {b:%d %b %Y}'
            fy = int(key[2:6])
            if ptype == 'YEAR':
                return date(fy, FY_START, 1), _m_end(date(fy + 1, FY_START - 1, 1)), _fy_label(fy)
            n = int(key.split('-')[1][1:])
            size = 3 if ptype == 'QUARTER' else 6
            if not 1 <= n <= 12 // size:
                raise ValueError
            a = _add_months(date(fy, FY_START, 1), (n - 1) * size)
            b = _m_end(_add_months(a, size - 1))
            tag = f'Q{n}' if ptype == 'QUARTER' else f'H{n}'
            return a, b, f'{tag} {_fy_label(fy)} · {a:%b} – {b:%b %Y}'
        except (ValueError, IndexError, KeyError):
            raise HTTPException(422, f'Period "{key}" is not a valid {ptype.lower()}.')

    async def key_of(self, ptype: str, d: date) -> str:
        """The key of the period of this type that contains the date."""
        if ptype == 'DAY':
            return d.isoformat()
        if ptype == 'MONTH':
            return f'{d:%Y-%m}'
        if ptype == 'WEEK':
            for w in (await self.month(d))['weeks']:
                if w['start'] <= d.isoformat() <= w['end']:
                    return f'{d:%Y-%m}-W{w["week_no"]}'
            return f'{d:%Y-%m}-W1'
        fy = _fy(d)
        if ptype == 'YEAR':
            return f'FY{fy}'
        idx = (d.month - FY_START) % 12
        return f'FY{fy}-Q{idx // 3 + 1}' if ptype == 'QUARTER' else f'FY{fy}-H{idx // 6 + 1}'

    async def resolve(self, ptype: str | None, key: str | None = None, on: date | None = None) -> dict:
        """The period (type + key, or the one containing `on`, default today) with its months and neighbours."""
        ptype = (ptype or 'MONTH').upper()
        if ptype not in TYPE_IDS:
            raise HTTPException(422, f'Period type must be one of {", ".join(sorted(TYPE_IDS))}.')
        if not key:
            key = await self.key_of(ptype, on or date.today())
        a, b, label = await self._range(ptype, key)
        parts = []
        m = a.replace(day=1)
        while m <= b:
            lo, hi = max(a, m), min(b, _m_end(m))
            whole = lo == m and hi == _m_end(m)
            mw = await self.month_wdays(m)
            share = 1.0 if whole else ((await self.wdays(lo, hi)) / mw if mw else 0.0)
            parts.append({'month': m, 'from': lo, 'to': hi, 'share': share, 'whole': whole})
            m = _add_months(m, 1)
        today = date.today()
        if len(parts) > 1 and a <= today <= b:
            label += ' (to date)'
        return {'type': ptype, 'key': key, 'label': label, 'start': a, 'end': b,
                'prev': await self.key_of(ptype, a - timedelta(days=1)),
                'next': await self.key_of(ptype, b + timedelta(days=1)),
                'current': a <= today <= b, 'working_days': await self.wdays(a, b),
                'parts': parts, 'whole_months': all(p['whole'] for p in parts)}


def public(p: dict) -> dict:
    """The period as the API returns it."""
    return {'type': p['type'], 'key': p['key'], 'label': p['label'], 'start': p['start'].isoformat(),
            'end': p['end'].isoformat(), 'prev': p['prev'], 'next': p['next'], 'current': p['current'],
            'working_days': p['working_days'], 'months': [f'{x["month"]:%Y-%m}' for x in p['parts']],
            'whole_months': p['whole_months']}
