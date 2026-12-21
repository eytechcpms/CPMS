"""Technician (installer) dashboard: an installer sees only their own WFM installations.

The installer's login (designation INSTALLER, scripts/create_installer_logins.py) uses the WFM installer id as the employee
code, so everything here is filtered by `installer_id == employee code`. Nothing of other people's is returned except the
installer's rank among the installers of the same sub-division (a number, no names).

`tech[/<period>]` with period today | week | month | quarter | year, read as of a day (`/at-YYYY-MM-DD` is handled by the
caller, as on every DK page): Day = the latest working day up to that date; the others run from the start of the period
(Monday-based week, calendar month, financial-year quarter and year from 1 April) to that date.
"""
from datetime import date, datetime, timedelta

from sqlalchemy import desc, func, select

from app.management.dk_live import route
from app.management.dk_live.ctx import Ctx
from app.models.meter_installation import MeterInstallInstallerDay as D, MeterInstallation as M


DAILY_GOAL = 8   # valid meters an installer is asked to do in a day; the week / month / quarter / year goals are this x working days
# The technician page shows fixed (static) figures for now: goal 8 a day and never more achieved than the goal. Only the
# installer's name, ID, project and sub-division are real. Set False to read the installer's own WFM installations instead.
STATIC_DATA = True
_DAY_PATTERN = [8, 6, 7, 5, 8, 4, 0]   # meters a day, Monday..Sunday (Sunday off); never above DAILY_GOAL
_TYPES = ['Meter Replacement', 'New Meter Installation', 'Meter Replacement']


def _static(kind: str, end: date, base: dict, person: dict) -> dict:
    lo, hi = (end, end) if kind == 'today' else (_start(kind, end), end)
    n = (hi - lo).days + 1
    days = [lo + timedelta(days=i) for i in range(n)]
    val = lambda d: _DAY_PATTERN[d.weekday()]
    valid = sum(val(d) for d in days)
    span = sum(1 for d in days if d.weekday() != 6)
    goal_p = DAILY_GOAL * max(span, 1)
    # bars as the other kinds: a day each (last 30 days for Day), a month each for Quarter and Year
    bars = []
    if kind in ('quarter', 'year'):
        cur = lo.replace(day=1)
        while cur <= hi:
            nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
            ds = [cur + timedelta(days=i) for i in range((min(nxt - timedelta(days=1), hi) - cur).days + 1)]
            bars.append({'label': cur.strftime('%b'), 'valid': sum(val(d) for d in ds)})
            cur = nxt
    else:
        b_lo = end - timedelta(days=29) if kind == 'today' else lo
        for i in range((hi - b_lo).days + 1):
            d = b_lo + timedelta(days=i)
            bars.append({'label': str(d.day), 'date': d.isoformat(), 'valid': val(d)})
    streak = 0
    d = hi
    while d >= lo - timedelta(days=60) and (d.weekday() == 6 or val(d) >= DAILY_GOAL):
        streak += 0 if d.weekday() == 6 else 1
        d -= timedelta(days=1)
    area = person.get('subdivision') or 'Sub-division'
    jobs = []
    for d in sorted((x for x in days if val(x) > 0), reverse=True):
        for i in range(val(d), 0, -1):
            at = datetime(d.year, d.month, d.day, 9 + i, (i * 7) % 60)
            jobs.append({'at': at.isoformat(), 'serial': str(17000000 + d.toordinal() % 100000 * 10 + i), 'type': _TYPES[i % 3],
                         'category': 'WC', 'valid': True, 'reason': None, 'l1': 'Approved', 'l2': 'Approved', 'area': area, 'check': False})
        if len(jobs) >= 60:
            break
    best = max(days, key=val)
    active = sum(1 for d in days if val(d) > 0)
    return {**base, 'asOf': end.isoformat(), 'stale': 0, 'static': True,
            'period': {'kind': kind, 'start': lo.isoformat(), 'end': hi.isoformat()},
            'goal': {'day': DAILY_GOAL, 'period': goal_p, 'streak': streak, 'periodValid': valid, 'dayValid': val(end)},
            'cards': {'valid': valid, 'total': valid, 'activeDays': active, 'perDay': round(valid / active, 1) if active else None,
                      'best': {'date': best.isoformat(), 'valid': val(best)}, 'entries': valid, 'accepted': valid,
                      'rank': 3, 'of': 12, 'lifetime': 4800},
            'bars': bars, 'jobs': jobs[:60]}


def _start(kind: str, end: date) -> date:
    if kind == 'week':
        return end - timedelta(days=end.weekday())
    if kind == 'month':
        return end.replace(day=1)
    fy = end.year if end.month >= 4 else end.year - 1
    if kind == 'year':
        return date(fy, 4, 1)
    if kind == 'quarter':
        m = ((end.month - 4) % 12) // 3 * 3 + 4
        return date(end.year if m <= end.month else end.year - 1, m if m <= 12 else m - 12, 1)
    return end


def _job(r) -> dict:
    return {'at': r[0].isoformat() if r[0] else None, 'serial': r[1], 'type': r[2], 'category': r[3],
            'valid': bool(r[4]), 'reason': r[5], 'l1': r[6], 'l2': r[7], 'area': r[8], 'check': bool(r[9])}


COLS = (M.installed_at, M.new_meter_serial, M.install_type, M.category, M.is_valid, M.invalid_reason,
        M.l1_status, M.l2_status, M.subdivision_name, M.is_check_meter)


@route(r'tech(?:/(?P<period>today|week|month|quarter|year))?')
async def tech(ctx: Ctx, period: str | None = None):
    kind = period or 'today'
    db, emp = ctx.db, ctx.emp
    iid = str(emp.employee_code).strip()
    person = {'id': iid, 'name': emp.full_name, 'project': emp.project, 'subdivision': emp.section,
              'circle': emp.branch_name, 'designation': emp.designation_code}
    base = {'person': person, 'today': ctx.today.isoformat(), 'kind': kind}
    if STATIC_DATA:
        return _static(kind, ctx.today, base, person)

    rows = (await db.execute(
        select(D.work_date, D.tender_no, D.subdivision_code, func.sum(D.valid_mi), func.sum(D.check_mi),
               func.sum(D.dt_mi + D.htct_mi + D.ltct_mi + D.wc_mi))
        .where(D.installer_id == iid, D.work_date <= ctx.today)
        .group_by(D.work_date, D.tender_no, D.subdivision_code))).all()
    if not rows:
        return {**base, 'asOf': None, 'message': 'No installations are recorded against your installer ID yet.',
                'days': [], 'jobs': [], 'cards': {}, 'goal': {}}

    by_day: dict[date, dict] = {}
    for wd, t, sd, valid, chk, total in rows:
        x = by_day.setdefault(wd, {'valid': 0, 'check': 0, 'total': 0})
        x['valid'] += int(valid or 0)
        x['check'] += int(chk or 0)
        x['total'] += int(total or 0)
    newest = max(rows, key=lambda r: r[0])
    tender, sub = newest[1], newest[2]
    last = max(by_day)                          # latest working day up to the date read
    end = ctx.today
    if kind == 'today':
        lo = hi = last
    else:
        lo, hi = _start(kind, end), end
    inrange = {d: v for d, v in by_day.items() if lo <= d <= hi}
    valid = sum(v['valid'] for v in inrange.values())
    total = sum(v['total'] for v in inrange.values())
    active = sum(1 for v in inrange.values() if v['valid'] > 0)

    # the installer's own daily goal: average of valid meters over the days worked in the last 30 days of data
    goal = DAILY_GOAL   # a fixed daily goal for every installer (8 meters a day)
    span = sum(1 for i in range((hi - lo).days + 1) if (lo + timedelta(days=i)).weekday() != 6)  # days but Sundays
    streak = 0
    for d in sorted((d for d in by_day if d <= hi), reverse=True):
        if by_day[d]['valid'] >= goal:
            streak += 1
        else:
            break
    best_d = max(inrange, key=lambda d: inrange[d]['valid']) if inrange else None

    peers = (await db.execute(
        select(D.installer_id, func.sum(D.valid_mi)).where(
            D.tender_no == tender, D.subdivision_code == sub, D.work_date >= lo, D.work_date <= hi)
        .group_by(D.installer_id))).all()
    peer_vals = sorted((int(v or 0) for _, v in peers), reverse=True)
    rank = 1 + sum(1 for v in peer_vals if v > valid)

    m_all = await db.scalar(select(func.count()).select_from(M).where(
        M.installer_id == iid, M.work_date >= lo, M.work_date <= hi)) or 0
    m_ok = await db.scalar(select(func.count()).select_from(M).where(
        M.installer_id == iid, M.work_date >= lo, M.work_date <= hi, M.is_valid == True)) or 0  # noqa: E712
    jobs = [_job(r) for r in (await db.execute(
        select(*COLS).where(M.installer_id == iid, M.work_date >= lo, M.work_date <= hi)
        .order_by(desc(M.installed_at)).limit(60))).all()]

    # bars: a day each for Day (last 30 days), Week and Month; a month each for Quarter and Year
    bars = []
    if kind in ('quarter', 'year'):
        cur = lo.replace(day=1)
        while cur <= hi:
            nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
            bars.append({'label': cur.strftime('%b'), 'valid': sum(v['valid'] for d, v in by_day.items() if cur <= d < nxt)})
            cur = nxt
    else:
        b_lo = last - timedelta(days=29) if kind == 'today' else lo
        for i in range((hi - b_lo).days + 1):
            d = b_lo + timedelta(days=i)
            bars.append({'label': str(d.day), 'date': d.isoformat(), 'valid': by_day.get(d, {}).get('valid', 0)})

    return {**base, 'asOf': last.isoformat(), 'stale': (end - last).days,
            'period': {'kind': kind, 'start': lo.isoformat(), 'end': hi.isoformat()},
            'goal': {'day': goal, 'period': goal * (1 if kind == 'today' else max(span, 1)), 'streak': streak,
                     'periodValid': valid, 'dayValid': by_day[last]['valid']},
            'cards': {'valid': valid, 'total': total, 'activeDays': active,
                      'perDay': round(valid / active, 1) if active else None,
                      'best': {'date': best_d.isoformat(), 'valid': inrange[best_d]['valid']} if best_d else None,
                      'entries': int(m_all), 'accepted': int(m_ok), 'rank': rank, 'of': len(peer_vals),
                      'lifetime': sum(v['valid'] for v in by_day.values())},
            'bars': bars, 'jobs': jobs}
