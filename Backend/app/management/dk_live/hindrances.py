"""Hindrances page, from the WC Consumer Exception Form uploads (table wc_exception_group).

Each reason a consumer visit could not be completed (Exception Remark: consumer denial, premises locked, meter at
height ...) is a hindrance category; a register item is one reason in one circle of one project, with the number of
consumers blocked. The owner is the CI of that circle (install_area_owner, level CIRCLE); a circle with no CI stays unowned. Only the person's own areas count (project for a CPM, circle for a CI ...). Until the first file is
uploaded the stored sample answers are served, as before.

  hindrances           the register, counts, category x age table, categories and statuses
  hindrances-summary   the counts and the table
  hindrances-review    the same items grouped by owner (none is assigned from an upload: "No owner")
  hindrances-areas     projects and circles
"""
import re
import zlib
from collections import defaultdict
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.management.dk_live import route, store
from app.models.entities import Employee
from app.models.meter_installation import InstallAreaOwner
from app.models.meter_sources import WcExceptionGroup as W

TARGET_DAYS = 3   # draft day target for every reason until an administrator sets targets
BANDS = [('0-3', '0 to 3 days', 0, 3), ('4-7', '4 to 7 days', 4, 7), ('8-14', '8 to 14 days', 8, 14), ('15+', '15 days and over', 15, 10 ** 6)]
STATUSES = [('open', 'Open'), ('in-progress', 'In progress'), ('resolved', 'Resolved'), ('withdrawn', 'Withdrawn'),
            ('awaiting', 'Resolved, waiting for confirmation'), ('confirmed', 'Resolved and confirmed')]
NOCAN = {k: False for k in ('take', 'assign', 'due', 'progress', 'note', 'resolve', 'withdraw', 'confirm', 'reopen')}


def _slug(s: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-') or 'other'


def _band(age: int) -> str:
    return next(b for b, _, lo, hi in BANDS if lo <= age <= hi)


async def _built(ctx):
    """(items, areas, categories) from the table for the person's areas, or None when nothing was ever uploaded."""
    try:
        any_row = await ctx.db.scalar(select(W.id).limit(1))
    except (ProgrammingError, DBAPIError):   # table not created yet: no hindrance file was uploaded
        await ctx.db.rollback()
        return None
    if any_row is None:
        return None
    cond = ctx.area_filter(W)
    q = select(W.tender_no, W.discom, W.circle_code, W.circle_name, W.reason, W.etype, func.sum(W.meters),
               func.min(W.first_on), func.max(W.last_on)).group_by(W.tender_no, W.discom, W.circle_code, W.circle_name, W.reason, W.etype)
    if cond is not None:
        q = q.where(cond)
    merged: dict[tuple, dict] = {}
    for t, dis, cc, cn, reason, et, m, first, last in (await ctx.db.execute(q)).all():
        g = merged.setdefault((t, cc, reason), {'tender': t, 'discom': dis or '', 'cc': cc, 'circle': cn or cc or '–', 'reason': reason,
                                                'meters': 0, 'survey': 0, 'inst': 0, 'first': None, 'last': None})
        g['meters'] += int(m or 0)
        g['survey' if et == 'Survey' else 'inst'] += int(m or 0)
        if first:
            g['first'] = first if g['first'] is None or first < g['first'] else g['first']
        if last:
            g['last'] = last if g['last'] is None or last > g['last'] else g['last']
    tenders = {g['tender'] for g in merged.values()}
    cis: dict[tuple, dict] = {}
    if tenders:
        rows = (await ctx.db.execute(
            select(InstallAreaOwner.tender_no, InstallAreaOwner.area_code, Employee.employee_code, Employee.full_name)
            .join(Employee, Employee.id == InstallAreaOwner.employee_id)
            .where(InstallAreaOwner.level == 'CIRCLE', InstallAreaOwner.tender_no.in_(tenders), Employee.designation_code == 'CI',
                   Employee.is_active == True).order_by(Employee.full_name))).all()  # noqa: E712
        for t, ac, code, name in rows:
            cis.setdefault((t, ac), {'kind': 'user', 'username': code, 'name': name})
    today = ctx.today
    items = []
    for g in sorted(merged.values(), key=lambda x: -x['meters']):
        owner = cis.get((g['tender'], g['cc']))
        raised = g['first'] or today
        age = max((today - raised).days, 0)
        cat = _slug(g['reason'])
        items.append({
            'id': f"WC{g['tender']}-{(g['cc'] or '')[:4] or _slug(g['circle'])[:4]}-{zlib.crc32(cat.encode()) % 1000:03d}", 'category': cat, 'categoryLabel': g['reason'],
            'title': f"{g['meters']:,} consumers blocked",
            'description': (f"{g['meters']:,} consumers recorded as \"{g['reason']}\" in {g['circle']} (TN-{g['tender']}): "
                            f"{g['survey']:,} at survey and {g['inst']:,} at installation. From the WC Consumer Exception Form."),
            'area': {'project': g['tender'], 'state': g['discom'], 'circle': g['circle'], 'zone': g['circle'], 'subdivision': ''},
            'where': f"{g['circle']}, {g['discom']}".strip(', '), 'meters': g['meters'],
            'raisedBy': {'username': 'wc-form', 'name': 'WC Consumer Exception Form'},
            'raisedAt': raised.isoformat(), 'raisedOn': raised.isoformat(), 'owner': owner, 'status': 'open', 'statusLabel': 'Open',
            'due': None, 'active': True, 'awaiting': False, 'confirmers': [], 'resolvedBy': None, 'confirmedBy': None,
            'confirmedOn': None, 'confirmNote': '', 'releasedCounted': None,
            'next': (f"{owner['name']} (CI) owns it. The owner resolves it when the block is gone." if owner else 'Nobody owns it yet: no CI is set for this circle.'),
            'age': age, 'target': TARGET_DAYS, 'left': TARGET_DAYS - age, 'band': _band(age),
            'escalation': {'level': 0, 'who': None, 'people': []}, 'overdue': False, 'noOwner': owner is None, 'closedOn': None,
            'closedNote': '', 'released': None, 'reopened': 0, 'historyCount': 0, 'can': NOCAN, 'owners': [owner] if owner else [],
        })
    aq = select(W.tender_no, W.discom, W.circle_name, W.division_name).distinct()
    if cond is not None:
        aq = aq.where(cond)
    by = defaultdict(lambda: {'subs': set()})
    for t, dis, cn, dn in (await ctx.db.execute(aq)).all():
        a = by[(t, dis or '', cn or '–')]
        if dn:
            a['subs'].add(dn)
    areas = [{'project': t, 'state': dis, 'circle': cn, 'zone': cn, 'subdivisions': sorted(a['subs'])} for (t, dis, cn), a in sorted(by.items())]
    return items, areas, list(cis.values())


def _tables(items, today: date, me=None):
    cats: dict[str, dict] = {}
    for it in items:
        c = cats.setdefault(it['category'], {'category': it['category'], 'label': it['categoryLabel'], 'bands': {b: {'count': 0, 'meters': 0} for b, *_ in BANDS}, 'count': 0, 'meters': 0})
        c['bands'][it['band']]['count'] += 1
        c['bands'][it['band']]['meters'] += it['meters']
        c['count'] += 1
        c['meters'] += it['meters']
    # "Consumer awareness" is always a category, even before any hindrance is raised under it
    cats.setdefault('consumer-awareness', {'category': 'consumer-awareness', 'label': 'Consumer awareness',
                                           'bands': {b: {'count': 0, 'meters': 0} for b, *_ in BANDS}, 'count': 0, 'meters': 0})
    rows = sorted(cats.values(), key=lambda r: -r['meters'])
    total = {'bands': {b: {'count': sum(r['bands'][b]['count'] for r in rows), 'meters': sum(r['bands'][b]['meters'] for r in rows)} for b, *_ in BANDS},
             'count': sum(r['count'] for r in rows), 'meters': sum(r['meters'] for r in rows)}
    table = {'bands': [{'id': b, 'label': lbl} for b, lbl, *_ in BANDS], 'rows': rows, 'total': total}
    counts = {'shown': len(items), 'mine': sum(1 for i in items if i['owner'] and i['owner']['username'] == me), 'open': len(items), 'metersBlocked': total['meters'], 'awaiting': 0, 'overdue': 0,
              'escalated': 0, 'unowned': sum(1 for i in items if i['noOwner']), 'oldestDays': max((it['age'] for it in items), default=None)}
    categories = [{'id': r['category'], 'label': r['label'], 'days': TARGET_DAYS, 'draft': True, 'overridden': False} for r in rows]
    return table, counts, categories


async def _answer(ctx, name: str):
    built = await _built(ctx)
    if built is None:   # no file uploaded yet: the stored sample, if any
        data, source = await store.stored_with_source(ctx, name)
        if data is None:
            raise HTTPException(404, 'NOT_CONNECTED: This page is not connected to data in the system yet.')
        return {**data, '_source': 'uploaded' if source == 'UPLOAD' else 'sample'} if isinstance(data, dict) else data
    items, areas, owners = built
    today = ctx.today
    table, counts, categories = _tables(items, today, ctx.emp.employee_code)
    if name == 'hindrances':
        return {'items': items, 'counts': counts, 'table': table, 'categories': categories, 'draft': True, 'today': today.isoformat(),
                'statuses': [{'id': i, 'label': l} for i, l in STATUSES], '_source': 'uploaded'}
    if name == 'hindrances-summary':
        return {**counts, 'today': today.isoformat(), 'table': table, '_source': 'uploaded'}
    if name == 'hindrances-review':
        by: dict[str, list] = defaultdict(list)
        for it in items:
            by[it['owner']['username'] if it['owner'] else ''].append(it)
        groups = []
        for key, its in sorted(by.items(), key=lambda kv: (kv[0] == '', -sum(i['meters'] for i in kv[1]))):
            o = its[0]['owner']
            groups.append({'key': f'user:{key}' if key else '', 'owner': o, 'label': o['name'] if o else 'No owner', 'items': its[:40],
                           'meters': sum(i['meters'] for i in its), 'escalated': 0, 'overdue': 0})
        return {'today': today.isoformat(), 'who': ctx.emp.full_name, '_source': 'uploaded',
                'totals': {'open': counts['open'], 'metersBlocked': counts['metersBlocked'], 'overdue': 0, 'escalated': 0,
                           'unowned': counts['unowned'], 'awaiting': 0, 'oldestDays': counts['oldestDays']},
                'groups': groups}
    projects = sorted({a['project'] for a in areas}, key=lambda t: (0, int(t)) if t.isdigit() else (1, t))
    return {'areas': areas, 'projects': [{'id': t, 'name': f'TN-{t}'} for t in projects], 'owners': owners, '_source': 'uploaded'}


@route(r'(?P<name>hindrances|hindrances-summary|hindrances-review|hindrances-areas)')
async def hindrance_page(ctx, name: str):
    return await _answer(ctx, name)
