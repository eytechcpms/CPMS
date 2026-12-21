"""Month calendar (Setup > Month Calendar): holidays per month (for every project, or one project) and the number of
working days of the month.

Working days of a month = calendar days - weekly off days (Week calendar rule) - holidays, unless an administrator
set the number for the month (then that number is the month's total; the day-by-day spread still skips the offs
and the holidays). A project reads the 'ALL' holidays plus its own, and its own number, else the 'ALL' number.
Every working-day calculation reads this through app/services/workdays.py.
"""
import calendar
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee
from app.models.location import ProjectMaster
from app.models.month_calendar import ALL, MonthCalendarAudit, MonthCalendarHoliday, MonthCalendarMonth
from app.models.week_calendar import WeekCalendarRule
from app.services import workdays

MANAGE_PERM = 'month_calendar:manage'
DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
DAY_NAME = dict(zip(DAYS, ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']))


def parse_month(ym: str) -> tuple[date, date]:
    try:
        y, m = (int(x) for x in str(ym).split('-')[:2])
        first = date(y, m, 1)
    except (ValueError, TypeError):
        raise HTTPException(422, 'Month must be YYYY-MM.')
    return first, first.replace(day=calendar.monthrange(y, m)[1])


def _tender(t: str | None) -> str:
    t = (t or ALL).strip()
    return ALL if t.upper() in ('', 'ALL') else t


class MonthCalendarService:
    def __init__(self, db: AsyncSession, me: Employee | None, perms: set[str]):
        self.db, self.me = db, me
        self.can_manage = MANAGE_PERM in perms or '*' in perms

    def _need_manage(self):
        if not self.can_manage:
            raise HTTPException(403, 'Only an administrator can change the month calendar.')

    @property
    def actor(self) -> str:
        return self.me.full_name if self.me else 'system'

    async def _check_tender(self, t: str) -> None:
        if t != ALL and not await self.db.scalar(select(ProjectMaster.id).where(ProjectMaster.tender_no == t)):
            raise HTTPException(422, f'Project {t} is not in the Project Master.')

    async def projects(self) -> list[dict]:
        rows = (await self.db.execute(select(ProjectMaster.tender_no, ProjectMaster.code, ProjectMaster.name)
                                      .where(ProjectMaster.is_active == True))).all()  # noqa: E712
        key = lambda r: (0, int(r[0])) if str(r[0]).isdigit() else (1, str(r[0]))  # noqa: E731
        return [{'id': ALL, 'label': 'All projects'}] + [
            {'id': t, 'label': f'{c or "TN-" + t}{f" {n}" if n and n != c and len(n) < 50 else ""}'} for t, c, n in sorted(rows, key=key)]

    async def _weekly_off(self) -> list[str]:
        r = await self.db.scalar(select(WeekCalendarRule).limit(1))
        return [x for x in ((r.weekly_off if r else 'SUN') or '').split(',') if x in DAYS]

    async def month(self, ym: str, tender: str | None = None) -> dict:
        first, last = parse_month(ym)
        t = _tender(tender)
        ym = f'{first:%Y-%m}'
        offs = await self._weekly_off()
        off_idx = {DAYS.index(o) for o in offs}
        tenders = [ALL] if t == ALL else [ALL, t]
        hols = (await self.db.scalars(select(MonthCalendarHoliday).where(
            MonthCalendarHoliday.month == ym, MonthCalendarHoliday.tender_no.in_(tenders))
            .order_by(MonthCalendarHoliday.holiday_date))).all()
        rows = {r.tender_no: r for r in (await self.db.scalars(select(MonthCalendarMonth).where(
            MonthCalendarMonth.month == ym, MonthCalendarMonth.tender_no.in_(tenders)))).all()}
        by_day: dict[date, list] = {}
        for h in hols:
            by_day.setdefault(h.holiday_date, []).append(h)
        days = []
        d = first
        while d <= last:
            hs = by_day.get(d, [])
            off = d.weekday() in off_idx
            days.append({'date': d.isoformat(), 'day': d.day, 'weekday': DAYS[d.weekday()], 'off': off,
                         'holiday': [{'id': h.id, 'name': h.name, 'tender': h.tender_no} for h in hs],
                         'working': not off and not hs})
            d += timedelta(days=1)
        n_off = sum(1 for x in days if x['off'])
        n_hol = sum(1 for x in days if x['holiday'] and not x['off'])
        counted = len(days) - n_off - n_hol
        own = rows.get(t)
        inherited = rows.get(ALL) if t != ALL else None
        override = own.working_days if own and own.working_days is not None else (
            inherited.working_days if inherited and inherited.working_days is not None else None)
        return {'month': ym, 'label': f'{first:%B %Y}', 'tender': t, 'can_manage': self.can_manage,
                'weekly_off': offs, 'weekly_off_text': ', '.join(DAY_NAME[o] for o in offs) or 'none',
                'calendar_days': len(days), 'off_days': n_off, 'holiday_days': n_hol, 'counted': counted,
                'override': own.working_days if own else None, 'override_remarks': own.remarks if own else None,
                'override_all': inherited.working_days if inherited else None,
                'working_days': override if override is not None else counted,
                'source': 'set' if override is not None else 'counted',
                'holidays': [{'id': h.id, 'date': h.holiday_date.isoformat(), 'name': h.name, 'tender': h.tender_no,
                              'on_off_day': h.holiday_date.weekday() in off_idx,
                              'updated_by': h.updated_by} for h in hols],
                'days': days, 'first_weekday': first.weekday()}

    async def year(self, year: int, tender: str | None = None) -> dict:
        t = _tender(tender)
        months = []
        for m in range(1, 13):
            x = await self.month(f'{year}-{m:02d}', t)
            months.append({k: x[k] for k in ('month', 'label', 'calendar_days', 'off_days', 'holiday_days', 'counted',
                                             'working_days', 'source')})
        return {'year': year, 'tender': t, 'months': months, 'projects': await self.projects(),
                'can_manage': self.can_manage, 'weekly_off': await self._weekly_off()}

    async def _audit(self, action: str, ym: str | None, t: str | None, detail: str) -> None:
        self.db.add(MonthCalendarAudit(actor=self.actor, action=action, month=ym, tender_no=t, detail=detail))

    async def add_holiday(self, tender: str | None, day: str, name: str) -> dict:
        self._need_manage()
        t = _tender(tender)
        await self._check_tender(t)
        try:
            d = date.fromisoformat(str(day))
        except ValueError:
            raise HTTPException(422, {'message': 'Enter a valid date.', 'errors': [{'field': 'date', 'message': 'Enter a valid date.'}]})
        name = (name or '').strip()[:120]
        if not name:
            raise HTTPException(422, {'message': 'Give the holiday a name.', 'errors': [{'field': 'name', 'message': 'Required.'}]})
        h = await self.db.scalar(select(MonthCalendarHoliday).where(MonthCalendarHoliday.tender_no == t,
                                                                   MonthCalendarHoliday.holiday_date == d))
        if h:
            h.name, h.updated_by = name, self.actor
        else:
            self.db.add(MonthCalendarHoliday(month=f'{d:%Y-%m}', tender_no=t, holiday_date=d, name=name, updated_by=self.actor))
        await self._audit('HOLIDAY_ADD', f'{d:%Y-%m}', t, f'{d:%d %b %Y}: {name}')
        await self.db.commit()
        workdays.clear()
        return await self.month(f'{d:%Y-%m}', t)

    async def remove_holiday(self, hid: str, tender: str | None = None) -> dict:
        self._need_manage()
        h = await self.db.get(MonthCalendarHoliday, hid)
        if not h:
            raise HTTPException(404, 'Holiday not found.')
        ym, t = h.month, h.tender_no
        await self._audit('HOLIDAY_REMOVE', ym, t, f'{h.holiday_date:%d %b %Y}: {h.name}')
        await self.db.delete(h)
        await self.db.commit()
        workdays.clear()
        return await self.month(ym, tender or t)

    async def set_days(self, ym: str, tender: str | None, n, remarks: str | None) -> dict:
        self._need_manage()
        first, last = parse_month(ym)
        ym = f'{first:%Y-%m}'
        t = _tender(tender)
        await self._check_tender(t)
        if n is not None and n != '':
            try:
                n = int(n)
            except (TypeError, ValueError):
                raise HTTPException(422, {'message': 'Working days must be a whole number.', 'errors': [{'field': 'working_days', 'message': 'Whole number.'}]})
            if not 0 <= n <= last.day:
                raise HTTPException(422, {'message': f'Working days must be between 0 and {last.day}.',
                                          'errors': [{'field': 'working_days', 'message': f'0 to {last.day}.'}]})
        else:
            n = None
        row = await self.db.scalar(select(MonthCalendarMonth).where(MonthCalendarMonth.month == ym, MonthCalendarMonth.tender_no == t))
        if n is None:
            if row:
                await self.db.delete(row)
            await self._audit('DAYS_CLEAR', ym, t, 'Working days: counted (calendar days - weekly offs - holidays).')
        else:
            if not row:
                row = MonthCalendarMonth(month=ym, tender_no=t)
                self.db.add(row)
            row.working_days, row.remarks, row.updated_by = n, (remarks or '').strip()[:300] or None, self.actor
            await self._audit('DAYS_SET', ym, t, f'Working days set to {n}' + (f' ({row.remarks})' if row.remarks else ''))
        await self.db.commit()
        workdays.clear()
        return await self.month(ym, t)

    async def copy(self, ym: str, tender: str | None, to_months: list[str], to_tenders: list[str]) -> dict:
        """Copy this month's holidays (of the chosen project, or 'All projects') to other months (same day of the
        month; days the target month does not have are skipped) and / or other projects (same dates)."""
        self._need_manage()
        first, _ = parse_month(ym)
        ym = f'{first:%Y-%m}'
        t = _tender(tender)
        src = (await self.db.scalars(select(MonthCalendarHoliday).where(
            MonthCalendarHoliday.month == ym, MonthCalendarHoliday.tender_no == t))).all()
        if not src:
            raise HTTPException(422, 'There are no holidays in this month to copy.')
        dest_tenders = [_tender(x) for x in (to_tenders or [])] or [t]
        for x in dest_tenders:
            await self._check_tender(x)
        dest_months = [f'{parse_month(m)[0]:%Y-%m}' for m in (to_months or [])] or [ym]
        added = skipped = 0
        for dm in dest_months:
            mf, ml = parse_month(dm)
            for dt in dest_tenders:
                if dm == ym and dt == t:
                    continue
                for h in src:
                    if h.holiday_date.day > ml.day:
                        skipped += 1
                        continue
                    d = mf.replace(day=h.holiday_date.day)
                    have = await self.db.scalar(select(MonthCalendarHoliday).where(
                        MonthCalendarHoliday.tender_no == dt, MonthCalendarHoliday.holiday_date == d))
                    if have:
                        skipped += 1
                        continue
                    self.db.add(MonthCalendarHoliday(month=dm, tender_no=dt, holiday_date=d, name=h.name, updated_by=self.actor))
                    added += 1
        await self._audit('COPY', ym, t, f'{len(src)} holiday(s) copied to months {", ".join(dest_months)} and projects '
                                         f'{", ".join(dest_tenders)}: {added} added, {skipped} skipped.')
        await self.db.commit()
        workdays.clear()
        return {'added': added, 'skipped': skipped}

    async def audit(self) -> list[dict]:
        rows = (await self.db.scalars(select(MonthCalendarAudit).order_by(MonthCalendarAudit.created_at.desc()).limit(200))).all()
        return [{'id': a.id, 'actor': a.actor, 'action': a.action, 'month': a.month, 'tender': a.tender_no,
                 'detail': a.detail, 'at': a.created_at.isoformat() if a.created_at else None} for a in rows]
