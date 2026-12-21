from datetime import date, timedelta
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.scorecard import gps_achievement
from app.models.kpi_data import (
    MIPlanActual, SATProgress, MeterDevolution, NeverCommRecord, SLAPenalty,
    WfmMdmSync, InvoiceSubmission, InstallerProductivityDaily,
)

GRAINS = ['day', 'week', 'month', 'quarter', 'half', 'year']
RANK = {g: i for i, g in enumerate(GRAINS)}
CIRCLES = ['DAUSA', 'JCC-NORTH', 'JCC-SOUTH']
MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def bucket(d: date, g: str):
    """Return (start_date, key, label) for the calendar bucket containing d."""
    if g == 'day':
        return d, d.isoformat(), f'{d.day:02d} {MONTHS[d.month - 1]}'
    if g == 'week':
        s = d - timedelta(days=d.weekday())
        iso = s.isocalendar()
        return s, f'{iso[0]}-W{iso[1]:02d}', f'W{iso[1]:02d} · {s.day:02d} {MONTHS[s.month - 1]}'
    if g == 'month':
        return date(d.year, d.month, 1), f'{d.year}-{d.month:02d}', f'{MONTHS[d.month - 1]} {d.year}'
    if g == 'quarter':
        q = (d.month - 1) // 3
        return date(d.year, q * 3 + 1, 1), f'{d.year}-Q{q + 1}', f'Q{q + 1} {d.year}'
    if g == 'half':
        h = 0 if d.month <= 6 else 1
        return date(d.year, h * 6 + 1, 1), f'{d.year}-H{h + 1}', f'H{h + 1} {d.year}'
    return date(d.year, 1, 1), str(d.year), str(d.year)


def _div(a, b, mult=1):
    return (a * mult / b) if b else None


# ---- loaders: each returns [(date, {component: value})] -------------------------------------

async def _mi(db, scope):
    q = select(MIPlanActual.month_start, MIPlanActual.plan, MIPlanActual.actual)
    if scope != 'ALL':
        q = q.where(MIPlanActual.circle_code == scope)
    return [(r[0], {'plan': r[1], 'actual': r[2]}) for r in (await db.execute(q)).all()]


async def _sat(db, scope):
    q = select(SATProgress.month_start, SATProgress.plan, SATProgress.actual, SATProgress.cumulative)
    return [(r[0], {'plan': r[1], 'actual': r[2], 'cumulative': r[3]}) for r in (await db.execute(q)).all()]


async def _devolution(db, scope):
    q = select(MeterDevolution.month_start, MeterDevolution.scope, MeterDevolution.devolved,
               MeterDevolution.gap).where(MeterDevolution.meter_type == 'Total')
    return [(r[0], {'plan': r[1], 'actual': r[2], 'gap': r[3]}) for r in (await db.execute(q)).all()]


async def _never_comm(db, scope):
    q = select(NeverCommRecord.month_start, NeverCommRecord.total_cases, NeverCommRecord.cumulative_mi)
    return [(r[0], {'cases': r[1], 'cum_mi': r[2]}) for r in (await db.execute(q)).all()]


async def _sla(db, scope):
    q = select(SLAPenalty.month_start, SLAPenalty.circle_code, func.sum(SLAPenalty.penalty_pct)) \
        .group_by(SLAPenalty.month_start, SLAPenalty.circle_code)
    if scope != 'ALL':
        q = q.where(SLAPenalty.circle_code == scope)
    return [(r[0], {'penalty': float(r[2] or 0)}) for r in (await db.execute(q)).all()]


async def _zero_gap(db, scope):
    q = select(WfmMdmSync.as_on_date, WfmMdmSync.meters_wfm, WfmMdmSync.meters_mdm, WfmMdmSync.gap_wfm_mdm) \
        .where(WfmMdmSync.meter_type == 'All Meters')
    return [(r[0], {'wfm': r[1], 'mdm': r[2], 'gap': r[3]}) for r in (await db.execute(q)).all()]


async def _invoice(db, scope):
    q = select(InvoiceSubmission.month_start, InvoiceSubmission.submitted)
    if scope != 'ALL':
        q = q.where(InvoiceSubmission.circle_code == scope)
    return [(r[0], {'submitted': 1 if r[1] else 0, 'total': 1}) for r in (await db.execute(q)).all()]


async def _productivity(db, scope):
    q = select(InstallerProductivityDaily.work_date, InstallerProductivityDaily.valid_mi,
               InstallerProductivityDaily.installer_days, InstallerProductivityDaily.activity_flag) \
        .where(InstallerProductivityDaily.scope == ('TN95' if scope == 'ALL' else scope))
    return [(r[0], {'valid_mi': r[1], 'installer_days': r[2], 'active_days': 1 if r[3] else 0})
            for r in (await db.execute(q)).all()]


def M(key, label, role='actual', comp=None, fn=None, unit=None, chart='bar'):
    return dict(key=key, label=label, role=role, comp=comp, fn=fn, unit=unit, chart=chart)


# agg: sum | avg | last (per component); polarity: higher | lower (is bigger better?)
METRICS = {
    'mi': dict(
        name='MI Plan vs Actual', gps=('Achievement+', 0), kpi_code='GEN_001', unit='#', native='month', scoped=True, better='higher',
        load=_mi, agg={'plan': 'sum', 'actual': 'sum'},
        measures=[M('plan', 'Plan', 'target', 'plan'), M('actual', 'Actual', 'actual', 'actual'),
                  M('achievement', 'Achievement %', 'other', fn=lambda c: _div(c['actual'], c['plan'], 100), unit='%', chart='line')]),
    'productivity': dict(
        name='MI Productivity (per person)', gps=('Consistency+', 0), kpi_code='GEN_009', unit='#', native='day', scoped=True, better='higher',
        load=_productivity, agg={'valid_mi': 'sum', 'installer_days': 'sum', 'active_days': 'sum'},
        measures=[M('mi_per_person', 'MI per person', 'actual',
                    fn=lambda c: _div(c['valid_mi'] * c['active_days'], c['installer_days'])),
                  M('valid_mi', 'Valid MI', 'other', 'valid_mi'),
                  M('installer_days', 'Installer-days', 'other', 'installer_days')]),
    'sat': dict(
        name='SAT Progress', gps=('Consistency+', 0.6), kpi_code='GEN_002', unit='#', native='month', scoped=False, better='higher',
        load=_sat, agg={'plan': 'sum', 'actual': 'sum', 'cumulative': 'last'},
        measures=[M('plan', 'Plan', 'target', 'plan'), M('actual', 'Actual', 'actual', 'actual'),
                  M('cumulative', 'Cumulative', 'other', 'cumulative', chart='line')]),
    'devolution': dict(
        name='Meter Devolution', gps=('Achievement+', 0), kpi_code='GEN_003', unit='#', native='month', scoped=False, better='higher',
        load=_devolution, agg={'plan': 'last', 'actual': 'last', 'gap': 'last'},
        measures=[M('plan', 'Scope', 'target', 'plan'), M('actual', 'Devolved', 'actual', 'actual'),
                  M('gap', 'Gap', 'other', 'gap', chart='line')]),
    'never_comm': dict(
        name='Never-Communicating Meters', gps=('Limit Loss-', 0.9), kpi_code='GEN_004', unit='%', native='month', scoped=False, better='lower',
        load=_never_comm, agg={'cases': 'last', 'cum_mi': 'last'},
        measures=[M('target', 'Plan (2%)', 'target', fn=lambda c: 2, unit='%', chart='line'),
                  M('percent', 'Never-comm %', 'actual', fn=lambda c: _div(c['cases'], c['cum_mi'], 100), unit='%'),
                  M('cases', 'Cases', 'other', 'cases', unit='#', chart='line')]),
    'sla': dict(
        name='SLA Penalty', gps=('Limit Loss-', 0.9), kpi_code='GEN_005', unit='%', native='month', scoped=True, better='lower',
        load=_sla, agg={'penalty': 'avg'},
        measures=[M('target', 'Plan (3%)', 'target', fn=lambda c: 3, unit='%', chart='line'),
                  M('penalty', 'Penalty %', 'actual', 'penalty', unit='%')]),
    'zero_gap': dict(
        name='Zero Gap WFM vs MDM', gps=('Limit Loss-', 0.9), kpi_code='GEN_008', unit='#', native='day', scoped=False, better='lower',
        load=_zero_gap, agg={'wfm': 'last', 'mdm': 'last', 'gap': 'last'},
        measures=[M('wfm', 'WFM meters', 'other', 'wfm'), M('mdm', 'MDM meters', 'other', 'mdm'),
                  M('gap', 'Gap', 'actual', 'gap', chart='line')]),
    'invoice': dict(
        name='Invoice Submission', gps=('Achievement+', 0), kpi_code=None, unit='%', native='month', scoped=True, better='higher',
        load=_invoice, agg={'submitted': 'sum', 'total': 'sum'},
        measures=[M('submitted', 'Submitted', 'actual', 'submitted', unit='#'), M('total', 'Expected', 'target', 'total', unit='#'),
                  M('rate', 'Submission %', 'other', fn=lambda c: _div(c['submitted'], c['total'], 100), unit='%', chart='line')]),
}


def _period_achievement(m, point):
    """GPS % Ach (0-100) for a chart point; None when the KPI has no plan for the period."""
    plan_m = next((x for x in m['measures'] if x['role'] == 'target'), None)
    act_m = next((x for x in m['measures'] if x['role'] == 'actual'), None)
    if not plan_m or not act_m:
        return None
    frac = gps_achievement(m['gps'][0], None, m['gps'][1], 1, point.get(plan_m['key']), point.get(act_m['key']))
    return None if frac is None else round(frac * 100, 1)


def _aggregate(rows, aggs):
    rows = sorted(rows, key=lambda r: r[0])
    out = {}
    for name, how in aggs.items():
        vals = [r[1][name] for r in rows if r[1].get(name) is not None]
        if not vals:
            out[name] = None
        elif how == 'sum':
            out[name] = sum(vals)
        elif how == 'avg':
            out[name] = sum(vals) / len(vals)
        else:
            out[name] = vals[-1]
    return out


def catalog():
    return [dict(
        key=k, name=m['name'], kpi_code=m['kpi_code'], unit=m['unit'], native_granularity=m['native'],
        circle_scoped=m['scoped'], better=m['better'],
        measures=[dict(key=x['key'], label=x['label'], role=x['role'], unit=x['unit'] or m['unit'], chart=x['chart'])
                  for x in m['measures']],
    ) for k, m in METRICS.items()]


async def series(db: AsyncSession, metric: str, scope: str, granularity: str,
                 start: date | None = None, end: date | None = None):
    m = METRICS[metric]
    note = None
    eff = granularity
    if RANK[granularity] < RANK[m['native']]:
        eff = m['native']
        note = f"Source data for {m['name']} is recorded {m['native']}ly; showing {m['native']}ly values."
    if scope != 'ALL' and not m['scoped']:
        note = f"{m['name']} is tracked at project level only; circle filter not applicable."
        scope = 'ALL'

    rows = [r for r in await m['load'](db, scope)
            if (not start or r[0] >= start) and (not end or r[0] <= end)]
    groups: dict[str, dict] = {}
    for d, comps in rows:
        s, key, label = bucket(d, eff)
        g = groups.setdefault(key, dict(start=s, label=label, rows=[]))
        g['rows'].append((d, comps))

    points = []
    for key, g in sorted(groups.items(), key=lambda kv: kv[1]['start']):
        c = _aggregate(g['rows'], m['agg'])
        point = dict(period=key, label=g['label'], start=g['start'].isoformat())
        for x in m['measures']:
            try:
                v = c[x['comp']] if x['comp'] else x['fn'](c)
            except TypeError:
                v = None
            point[x['key']] = round(float(v), 4) if v is not None else None
        point['ach_pct'] = _period_achievement(m, point)
        points.append(point)

    return dict(
        metric=metric, name=m['name'], kpi_code=m['kpi_code'], unit=m['unit'], better=m['better'],
        scope=scope, requested_granularity=granularity, granularity=eff, note=note,
        measures=[dict(key=x['key'], label=x['label'], role=x['role'], unit=x['unit'] or m['unit'], chart=x['chart'])
                  for x in m['measures']],
        points=points,
    )
