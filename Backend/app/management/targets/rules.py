"""What "Target" and "Plan" mean for each KPI on the My KPIs / Team targets pages.

  plan    None       no plan for this KPI: no text box
          'upload'   the plan comes from an uploaded file (read only for the person)
  target  None       no target for this KPI
          'manager'  given by the reporting manager (or the project MI target upload for a CPM)
          'const'    one fixed value for everybody (the KPI Library "Plan constant" when an admin has set one,
                     else the default below)

GEN_001  plan = SDI installation plan (roll-up of the person's areas)    target = project MI target / manager
GEN_002  plan = SAT plan (TARGETS upload, project level)                  no target, rated on the lower / upper limits
GEN_003  plan = MI (ESC) of the devolution sheet, actual = devolved       no target (Actual / Plan)
GEN_004  no plan, target = 2 %          GEN_004A  limits only            GEN_004B  nothing
GEN_005 006 006A 006B 007 007A 009 009A  nothing (information only)
GEN_010  no plan, target >= 2 %         GEN_011   no plan, target 5 %
Any other KPI keeps the normal manager target and own plan.
"""
from collections import defaultdict
from datetime import date

from sqlalchemy import select

from app.models.kpi_library import KpiVersion
from app.models.meter_sources import DevolutionArea, ProjectPlan
from app.models.meter_installation import InstallAreaOwner

NONE = {'plan': None, 'target': None}
RULES: dict[str, dict] = {
    'GEN_001': {'plan': 'upload', 'target': 'manager'},
    'GEN_002': {'plan': 'upload', 'target': None, 'limits': True},
    'GEN_003': {'plan': 'upload', 'target': None},
    'GEN_004': {'plan': None, 'target': 'const', 'const': 2.0, 'label': '≤ 2 %'},
    'GEN_004A': {'plan': None, 'target': None, 'limits': True},
    'GEN_004B': NONE,
    'GEN_010': {'plan': None, 'target': 'const', 'const': 2.0, 'label': '≥ 2 %', 'dir': 'HIGHER'},
    'GEN_011': {'plan': None, 'target': 'const', 'const': 5.0, 'label': '5 %'},
    **{c: NONE for c in ('GEN_005', 'GEN_006', 'GEN_006A', 'GEN_006B', 'GEN_007', 'GEN_007A', 'GEN_009', 'GEN_009A',
                         'GEN_013', 'GEN_014', 'GEN_014A', 'GEN_014B')},
}
# every KPI of the project scorecard report (My KPIs > Scorecard): shown to everybody, assigned or not
# Only the main KPIs are shown to people: MI Achievement, SAT, Devolution, Never-comm, Installer productivity, Non-comm,
# Meter installations blocked by hindrances, Open hindrance ageing. Sub-KPIs (GEN_004A, GEN_014A ...) are never listed.
REPORT_CODES = ('GEN_001', 'GEN_002', 'GEN_003', 'GEN_004', 'GEN_009', 'GEN_010', 'GEN_013', 'GEN_014')
SDI_NOTE = 'From the installation plan upload'


def _covers(level: str, owner_tender: str, owner_area: str, tender: str, circle: str, division: str, subdiv: str) -> bool:
    if owner_tender != tender:
        return False
    return {'PROJECT': True, 'CIRCLE': circle == owner_area, 'DIVISION': division == owner_area,
            'SUBDIVISION': subdiv == owner_area}.get(level, False)


async def _versions(db, codes) -> dict[str, KpiVersion]:
    vs = (await db.scalars(select(KpiVersion).where(KpiVersion.kpi_code.in_(list(codes)),
                                                    KpiVersion.status == 'PUBLISHED'))).all()
    return {v.kpi_code: v for v in vs}


async def apply(db, people: list, month: date, rows_by_emp: dict[str, list[dict]]) -> None:
    """Rewrite target / plan / achievement of each person's rows, in place, by the rules above."""
    wanted = {r['kpi_code'] for rows in rows_by_emp.values() for r in rows} & set(RULES)
    if not wanted:
        return
    ids = list(rows_by_emp)
    versions = await _versions(db, wanted)
    owners = defaultdict(list)
    if wanted & {'GEN_002', 'GEN_003'}:
        for o in (await db.scalars(select(InstallAreaOwner).where(InstallAreaOwner.employee_id.in_(ids)))).all():
            owners[o.employee_id].append(o)
    sat = {}
    if 'GEN_002' in wanted:
        sat = {p.tender_no: p.sat_plan for p in (await db.scalars(select(ProjectPlan).where(ProjectPlan.month_start == month))).all()}
    areas = []
    if 'GEN_003' in wanted and owners:
        tenders = {o.tender_no for os_ in owners.values() for o in os_}
        areas = (await db.execute(select(DevolutionArea.tender_no, DevolutionArea.circle_code, DevolutionArea.division_code,
                                         DevolutionArea.subdivision_code, DevolutionArea.mi, DevolutionArea.devolution)
                                  .where(DevolutionArea.tender_no.in_(tenders)))).all()

    for eid, rows in rows_by_emp.items():
        mine = owners.get(eid, [])
        for r in rows:
            rule = RULES.get(r['kpi_code'])
            if not rule:
                continue
            code, v = r['kpi_code'], versions.get(r['kpi_code'])
            r['no_plan'] = rule['plan'] is None
            r['plan_locked'] = rule['plan'] == 'upload'
            r['no_target'] = rule['target'] is None
            if v is not None and rule.get('limits'):
                r['limits'] = {'lower': float(v.lower_limit) if v.lower_limit is not None else None,
                               'upper': float(v.upper_limit) if v.upper_limit is not None else None}
            # ---- target
            if rule['target'] is None:
                r['target'], r['achievement'], r['set_by'], r['set_source'] = None, None, None, None
            elif rule['target'] == 'const':
                const = float(v.plan_constant) if v is not None and v.plan_mode == 'CONSTANT' and v.plan_constant is not None else rule['const']
                r['target'], r['set_by'], r['set_source'], r['target_label'] = const, None, 'CONSTANT', rule.get('label')
                r['target_note'] = 'Fixed value (KPI Library)'
                lower = (rule.get('dir') or (v.direction if v is not None else 'HIGHER')) == 'LOWER'
                r['achievement'] = _pct(r, const, lower=lower)
            elif code == 'GEN_001' and (r.get('remarks') or '').startswith(SDI_NOTE):
                r['sdi_plan'] = r['target']   # the SDI roll-up is a PLAN, not a manager's target
                r['target'], r['achievement'], r['set_by'], r['set_source'] = None, None, None, None
            # ---- plan
            if rule['plan'] is None:
                r['plan'], r['plan_achievement'] = None, None
                continue
            if code == 'GEN_001':
                r['plan'] = r['plan'] if r.get('plan_source') == 'UPLOAD' else r.get('sdi_plan')
            elif code == 'GEN_002':
                tn = {o.tender_no for o in mine if o.level == 'PROJECT'}
                r['plan'] = float(sum(sat.get(t, 0) for t in tn)) if tn and any(sat.get(t) for t in tn) else None
            elif code == 'GEN_003':
                hit = [a for a in areas if any(_covers(o.level, o.tender_no, o.area_code, a[0], a[1], a[2], a[3]) for o in mine)]
                r['plan'] = float(sum(a[4] or 0 for a in hit)) if hit else None
                r['actual'] = float(sum(a[5] or 0 for a in hit)) if hit else None
                r['actual_note'] = None if hit else 'No devolution data for your areas'
            r['plan_achievement'] = _pct(r, r['plan'], plan=True)


def _pct(r: dict, base, plan: bool = False, lower: bool = False):   # actual as % of the base (target or plan); lower-is-better KPIs read base / actual
    a = r.get('actual')
    if base in (None, 0) or a is None:
        return None
    if lower:
        return 100.0 if a <= base else round(base / a * 100, 1)
    return round(a / base * 100, 1)
