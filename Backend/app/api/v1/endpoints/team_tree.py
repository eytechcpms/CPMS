"""Team tree (My team): the reporting line as a tree that loads one level at a time.

  GET /team-tree/root                 the signed-in person (admin / leadership: the people at the top of the line)
  GET /team-tree/{emp_id}/children    that person's direct reports: person and location details only
  GET /team-tree/{emp_id}/kpis        that person's KPI scores for a month (?month=YYYY-MM)

Visibility follows the KPI Access Master: a person sees themself and their team (direct or whole subtree);
admin and leadership see everyone.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.entities import Employee
from app.models.meter_installation import InstallAreaOwner
from app.services import scorecard as sc
from app.services.access_control import Principal, current_principal
from app.services.kpi_access import KpiAccess

router = APIRouter(prefix='/team-tree', tags=['Team tree'])
LEVEL_LABEL = {'PROJECT': 'Project', 'CIRCLE': 'Circle', 'DIVISION': 'Division', 'SUBDIVISION': 'Sub-division'}


async def _ctx(db: AsyncSession, p: Principal):
    acc = await KpiAccess(db).load()
    full = KpiAccess.is_full(p.roles, p.permissions)
    return acc, full


def _check(acc: KpiAccess, full: bool, p: Principal, emp_id: str) -> Employee:
    e = acc.emps.get(emp_id)
    if not e or not e.is_active:
        raise HTTPException(404, 'Person not found')
    if not full and not acc.can_view_person(p.employee, emp_id):
        raise HTTPException(403, 'This person is not in your team.')
    return e


def _visible(acc: KpiAccess, full: bool, p: Principal) -> set[str] | None:
    """Ids the viewer may open (None = everyone)."""
    return None if full else set(acc.team_of(p.employee)) | {p.employee.id}


def _default_month(ms: list[dict]) -> str | None:
    """Latest month up to this one (future months carry targets only), else the latest there is."""
    from datetime import date
    now = date.today().strftime('%Y-%m')
    upto = [m['month'] for m in ms if m['month'] <= now]
    return upto[-1] if upto else (ms[-1]['month'] if ms else None)


async def _nodes(db: AsyncSession, acc: KpiAccess, emps: list[Employee], visible: set[str] | None = None) -> list[dict]:
    ids = [e.id for e in emps]
    areas: dict[str, list[dict]] = {i: [] for i in ids}
    if ids:
        for a in (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id.in_(ids)))).all():
            areas[a.employee_id].append({'level': LEVEL_LABEL.get(a.level, a.level), 'code': a.area_code,
                                         'name': a.area_name or a.area_code, 'project': f'TN-{a.tender_no}' if a.tender_no else None})
    order = {'EH': 0, 'CPM': 1, 'CI': 2, 'DI': 3, 'SDI': 4}
    out = []
    for e in sorted(emps, key=lambda x: (order.get(x.designation_code or '', 9), (x.full_name or '').lower())):
        kids = [c for c in acc.children.get(e.id, []) if visible is None or c in visible]
        out.append({
            'id': e.id, 'employee_code': e.employee_code, 'name': e.full_name, 'designation': e.designation_code or '',
            'role_title': e.title, 'project': e.project, 'location': e.location, 'department': e.department,
            'email': e.email if e.email and not e.email.endswith('@genus.local') else None, 'phone': e.contact_no,
            'manager': e.reporting_manager_name, 'areas': areas.get(e.id, []),
            'reports': len(kids),
            'team_size': len([x for x in acc.subtree(e.id) if visible is None or x in visible]) if kids else 0,
        })
    return out


@router.get('/root')
async def root(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    acc, full = await _ctx(db, p)
    if full:
        # top of the line: active people whose manager is missing or inactive (the admin account itself is left out)
        tops = [e for e in acc.emps.values() if e.is_active and e.designation_code
                and (not e.manager_id or not getattr(acc.emps.get(e.manager_id), 'is_active', False))]
        if tops:
            return {'nodes': await _nodes(db, acc, tops), 'full': True}
    return {'nodes': await _nodes(db, acc, [p.employee], _visible(acc, full, p)), 'full': full,
            'scope': acc.team_scope(p.employee)[0]}


@router.get('/{emp_id}/children')
async def children(emp_id: str, db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    acc, full = await _ctx(db, p)
    _check(acc, full, p, emp_id)
    vis = _visible(acc, full, p)
    kids = [acc.emps[i] for i in acc.children.get(emp_id, []) if i in acc.emps and (vis is None or i in vis)]
    return {'nodes': await _nodes(db, acc, kids, vis)}


@router.get('/months')
async def months(db: AsyncSession = Depends(get_db), p: Principal = Depends(current_principal)):
    ms = await sc.available_months(db)
    return {'months': ms, 'default': _default_month(ms)}


@router.get('/{emp_id}/kpis')
async def kpis(emp_id: str, month: str | None = None, db: AsyncSession = Depends(get_db),
               p: Principal = Depends(current_principal)):
    from datetime import date
    acc, full = await _ctx(db, p)
    e = _check(acc, full, p, emp_id)
    ms = await sc.available_months(db)
    chosen = month if month in {m['month'] for m in ms} else _default_month(ms)
    if not chosen:
        return {'month': None, 'month_label': None, 'score': None, 'band': 'no_data', 'band_label': 'No scored KPIs', 'kpis': []}
    y, mo = map(int, chosen.split('-'))
    allowed = acc.codes_for(e)
    rows = [k for k in (await sc._employee_scores(db, [e.id], date(y, mo, 1)))[e.id] if k['kpi_code'] in allowed]
    prev = date(y - 1, 12, 1) if mo == 1 else date(y, mo - 1, 1)
    old = [k for k in (await sc._employee_scores(db, [e.id], prev))[e.id] if k['kpi_code'] in allowed]
    s, ps = sc._score(rows), sc._score(old)
    key, label = sc.band(s)
    return {'employee_id': e.id, 'name': e.full_name, 'month': chosen, 'month_label': sc.month_label(date(y, mo, 1)),
            'score': s, 'previous_score': ps, 'delta': round(s - ps, 1) if s is not None and ps is not None else None,
            'band': key, 'band_label': label, 'scored_kpis': sc.scored_count(rows)[0], 'counted_kpis': sc.scored_count(rows)[1],
            'kpis': sorted(rows, key=lambda k: k['kpi_code'])}
