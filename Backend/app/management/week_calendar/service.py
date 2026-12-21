"""Week calendar: how each month is split into reporting weeks.

The company rule builds every month's weeks:
  * week_start DAY1  - fixed blocks from the 1st of the month (1-7, 8-14, 15-21, 22-28, 29-31 ...), block_days long;
  * week_start MON..SUN - a week starts on that weekday; the days before the first one form a part week.
  * short_week MERGE - a part week at the start or end of the month shorter than min_days joins its neighbour
    (so 29-31 joins 22-28 and the month has 4 weeks); KEEP leaves it as its own week.
  * weekly_off - weekdays that are not counted as working days (e.g. SUN).
An administrator can set any month's weeks by hand; that month then uses its own weeks until reset to the rule.
"""
import calendar
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Employee
from app.models.week_calendar import WeekCalendarAudit, WeekCalendarRule, WeekCalendarWeek

DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
DAY_NAME = dict(zip(DAYS, ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']))
STARTS = ['DAY1', *DAYS]
DEFAULT_RULE = {'week_start': 'DAY1', 'block_days': 7, 'short_week': 'MERGE', 'min_days': 4, 'weekly_off': ['SUN']}
MANAGE_PERM = 'calendar:manage'


def month_key(d: date) -> str:
    return f'{d:%Y-%m}'


def parse_month(ym: str) -> tuple[date, date]:
    try:
        y, m = (int(x) for x in ym.split('-'))
        first = date(y, m, 1)
    except (ValueError, TypeError):
        raise HTTPException(422, 'Month must be YYYY-MM.')
    return first, first.replace(day=calendar.monthrange(y, m)[1])


def working_days(start: date, end: date, offs: list[str]) -> int:
    off = {DAYS.index(o) for o in offs if o in DAYS}
    return sum(1 for i in range((end - start).days + 1) if (start + timedelta(days=i)).weekday() not in off)


def build_weeks(ym: str, rule: dict) -> list[dict]:
    """The weeks of one month under the rule: [{week_no, start, end, days, working_days, label}]."""
    first, last = parse_month(ym)
    chunks: list[list[date]] = []
    if rule['week_start'] == 'DAY1':
        size = max(1, int(rule.get('block_days') or 7))
        s = first
        while s <= last:
            e = min(last, s + timedelta(days=size - 1))
            chunks.append([s, e])
            s = e + timedelta(days=1)
    else:
        wd = DAYS.index(rule['week_start'])
        s = first
        while s <= last:
            # end = the day before the next week start, or month end
            days_to_next = (wd - s.weekday() - 1) % 7 + 1
            e = min(last, s + timedelta(days=days_to_next - 1))
            chunks.append([s, e])
            s = e + timedelta(days=1)
    if rule.get('short_week', 'MERGE') == 'MERGE':
        need = max(1, int(rule.get('min_days') or 1))
        length = lambda c: (c[1] - c[0]).days + 1  # noqa: E731
        while len(chunks) > 1 and length(chunks[0]) < need:
            chunks[1][0] = chunks[0][0]
            chunks.pop(0)
        while len(chunks) > 1 and length(chunks[-1]) < need:
            chunks[-2][1] = chunks[-1][1]
            chunks.pop()
    offs = rule.get('weekly_off') or []
    return [{'week_no': i + 1, 'start': s.isoformat(), 'end': e.isoformat(), 'days': (e - s).days + 1,
             'working_days': working_days(s, e, offs), 'label': f'Week {i + 1}'} for i, (s, e) in enumerate(chunks)]


def describe(rule: dict) -> str:
    if rule['week_start'] == 'DAY1':
        n = rule['block_days']
        base = f'Weeks are fixed {n}-day blocks from the 1st (1–{n}, {n + 1}–{2 * n}, …)'
    else:
        base = f'Weeks run {DAY_NAME[rule["week_start"]]} to {DAY_NAME[DAYS[(DAYS.index(rule["week_start"]) + 6) % 7]]}'
    edge = (f'; a week of fewer than {rule["min_days"]} days at the start or end of the month joins the next / previous week'
            if rule['short_week'] == 'MERGE' else '; short weeks at the month edges are kept as their own week')
    off = ', '.join(DAY_NAME[o] for o in rule['weekly_off']) or 'none'
    return f'{base}{edge}. Not counted as working days: {off}.'


class WeekCalendarService:
    def __init__(self, db: AsyncSession, me: Employee, perms: set[str]):
        self.db, self.me = db, me
        self.can_manage = MANAGE_PERM in perms

    def _need_manage(self):
        if not self.can_manage:
            raise HTTPException(403, 'Only an administrator can change the week calendar.')

    async def _rule_row(self) -> WeekCalendarRule | None:
        return await self.db.scalar(select(WeekCalendarRule).limit(1))

    async def rule(self) -> dict:
        r = await self._rule_row()
        if not r:
            return {**DEFAULT_RULE, 'updated_by': None, 'updated_at': None}
        return {'week_start': r.week_start, 'block_days': r.block_days, 'short_week': r.short_week,
                'min_days': r.min_days, 'weekly_off': [x for x in (r.weekly_off or '').split(',') if x],
                'updated_by': r.updated_by, 'updated_at': r.updated_at.isoformat() if r.updated_at else None}

    async def month(self, ym: str, rule: dict | None = None) -> dict:
        first, _ = parse_month(ym)
        rule = rule or await self.rule()
        rows = (await self.db.scalars(select(WeekCalendarWeek).where(WeekCalendarWeek.month == ym)
                                      .order_by(WeekCalendarWeek.week_no))).all()
        if rows:
            weeks = [{'week_no': w.week_no, 'start': w.start_date.isoformat(), 'end': w.end_date.isoformat(),
                      'days': (w.end_date - w.start_date).days + 1, 'working_days': w.working_days,
                      'label': w.label or f'Week {w.week_no}'} for w in rows]
            src = {'source': 'custom', 'updated_by': rows[0].updated_by,
                   'updated_at': max(w.updated_at for w in rows).isoformat() if rows[0].updated_at else None}
        else:
            weeks, src = build_weeks(ym, rule), {'source': 'rule'}
            # holidays of the Month calendar (Setup > Month Calendar) are not working days either
            from app.services import workdays
            await workdays.load(self.db)
            for w in weeks:
                w['working_days'] = workdays.working_days(date.fromisoformat(w['start']), date.fromisoformat(w['end']), 'ALL')
        return {'month': ym, 'label': f'{first:%B %Y}', **src, 'weeks': weeks,
                'days': sum(w['days'] for w in weeks), 'working_days': sum(w['working_days'] for w in weeks),
                'by_rule': build_weeks(ym, rule)}

    async def year(self, year: int) -> dict:
        rule = await self.rule()
        months = [await self.month(f'{year}-{m:02d}', rule) for m in range(1, 13)]
        today = date.today()
        return {'year': year, 'rule': rule, 'rule_text': describe(rule), 'can_manage': self.can_manage,
                'weekdays': [{'id': d, 'label': DAY_NAME[d]} for d in DAYS], 'months': months,
                'today': today.isoformat(), 'this_week': await self.week_of(today)}

    async def week_of(self, d: date) -> dict | None:
        m = await self.month(month_key(d))
        for w in m['weeks']:
            if w['start'] <= d.isoformat() <= w['end']:
                return {**w, 'month': m['month'], 'weeks_in_month': len(m['weeks'])}
        return None

    async def save_rule(self, body: dict) -> dict:
        self._need_manage()
        errors = {}
        ws = body.get('week_start')
        if ws not in STARTS:
            errors['week_start'] = 'Choose the 1st of the month or a weekday.'
        bd = int(body.get('block_days') or 7)
        if ws == 'DAY1' and not 5 <= bd <= 10:
            errors['block_days'] = 'A block is 5 to 10 days.'
        sw = body.get('short_week', 'MERGE')
        if sw not in ('MERGE', 'KEEP'):
            errors['short_week'] = 'Choose merge or keep.'
        md = int(body.get('min_days') or 1)
        if not 1 <= md <= 7:
            errors['min_days'] = 'Between 1 and 7 days.'
        offs = [o for o in body.get('weekly_off') or [] if o in DAYS]
        if len(offs) > 3:
            errors['weekly_off'] = 'At most 3 weekly off days.'
        if errors:
            raise HTTPException(422, {'message': 'Please correct the highlighted fields.',
                                      'errors': [{'field': k, 'message': v} for k, v in errors.items()]})
        before = await self.rule()
        r = await self._rule_row()
        if not r:
            r = WeekCalendarRule()
            self.db.add(r)
        r.week_start, r.block_days, r.short_week, r.min_days = ws, bd, sw, md
        r.weekly_off = ','.join(d for d in DAYS if d in offs)
        r.updated_by = self.me.full_name
        after = {'week_start': ws, 'block_days': bd, 'short_week': sw, 'min_days': md, 'weekly_off': [d for d in DAYS if d in offs]}
        self.db.add(WeekCalendarAudit(actor=self.me.full_name, action='RULE',
                                      detail=f'Before: {describe({**DEFAULT_RULE, **before})}\nAfter: {describe(after)}'))
        await self.db.commit()
        return await self.rule()

    async def save_month(self, ym: str, weeks_in: list[dict]) -> dict:
        self._need_manage()
        first, last = parse_month(ym)
        rule = await self.rule()
        errs = []
        weeks = []
        for i, w in enumerate(weeks_in):
            try:
                s, e = date.fromisoformat(str(w.get('start'))), date.fromisoformat(str(w.get('end')))
            except ValueError:
                errs.append(f'Week {i + 1}: enter a valid start and end date.')
                continue
            weeks.append({'start': s, 'end': e, 'working_days': w.get('working_days'), 'label': (w.get('label') or '').strip()[:60]})
        weeks.sort(key=lambda w: w['start'])
        if not 1 <= len(weeks) <= 6:
            errs.append('A month has 1 to 6 weeks.')
        prev_end = first - timedelta(days=1)
        for i, w in enumerate(weeks):
            n = i + 1
            if w['end'] < w['start']:
                errs.append(f'Week {n}: the end date is before the start date.')
            if w['start'] != prev_end + timedelta(days=1):
                errs.append(f'Week {n}: must start on {prev_end + timedelta(days=1):%d %b} (the day after the previous week ends); '
                            'weeks cannot overlap or leave gaps.')
            if w['start'] < first or w['end'] > last:
                errs.append(f'Week {n}: must stay inside {first:%B %Y}.')
            days = (w['end'] - w['start']).days + 1
            wd = w['working_days']
            if wd is None or wd == '':
                w['working_days'] = working_days(w['start'], w['end'], rule['weekly_off'])
            else:
                try:
                    w['working_days'] = int(wd)
                except (TypeError, ValueError):
                    errs.append(f'Week {n}: working days must be a whole number.')
                    w['working_days'] = 0
                if not 0 <= w['working_days'] <= days:
                    errs.append(f'Week {n}: working days must be between 0 and {days}.')
            prev_end = w['end']
        if weeks and weeks[-1]['end'] != last:
            errs.append(f'The last week must end on {last:%d %b} (the month end).')
        if errs:
            raise HTTPException(422, {'message': 'The weeks are not valid.', 'errors': [{'field': 'weeks', 'message': m} for m in errs]})
        await self.db.execute(delete(WeekCalendarWeek).where(WeekCalendarWeek.month == ym))
        for i, w in enumerate(weeks):
            self.db.add(WeekCalendarWeek(month=ym, week_no=i + 1, start_date=w['start'], end_date=w['end'],
                                         working_days=w['working_days'], label=w['label'] or None, updated_by=self.me.full_name))
        self.db.add(WeekCalendarAudit(actor=self.me.full_name, action='MONTH_SET', month=ym, detail='\n'.join(
            f'Week {i + 1}: {w["start"]:%d %b} – {w["end"]:%d %b}, {w["working_days"]} working day(s)'
            + (f' ({w["label"]})' if w['label'] else '') for i, w in enumerate(weeks))))
        await self.db.commit()
        return await self.month(ym)

    async def reset_month(self, ym: str) -> dict:
        self._need_manage()
        parse_month(ym)
        n = (await self.db.execute(delete(WeekCalendarWeek).where(WeekCalendarWeek.month == ym))).rowcount
        if n:
            self.db.add(WeekCalendarAudit(actor=self.me.full_name, action='MONTH_RESET', month=ym,
                                          detail='Custom weeks removed; the month follows the company rule again.'))
        await self.db.commit()
        return await self.month(ym)

    async def audit(self) -> list[dict]:
        rows = (await self.db.scalars(select(WeekCalendarAudit).order_by(WeekCalendarAudit.created_at.desc()).limit(200))).all()
        return [{'id': a.id, 'actor': a.actor, 'action': a.action, 'month': a.month, 'detail': a.detail,
                 'at': a.created_at.isoformat() if a.created_at else None} for a in rows]
