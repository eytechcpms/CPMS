import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, Table, Select, int, pct, day, words, tone, toneOfPct } from '../kit';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const ratio = (a, b) => (a == null || !b ? null : (a / b) * 100);

const STATUS_TONE = { 'on-plan': 'green', 'at-risk': 'amber', short: 'red' };
const statusTone = (s) => STATUS_TONE[s] || tone(s);
const STATUS_LABEL = { 'on-plan': 'On Plan', 'at-risk': 'At Risk', short: 'Short' };
const CONSTRAINTS = ['manpower', 'material', 'sites'];

export default function NextWeekPage({ module }) {
  const state = useDk('forward');
  return (
    <Page title={module?.label || 'Next week'} sub={module?.hint || 'What each area can achieve next week against its plan, and which constraint binds.'}>
      <Loaded state={state}>{(f) => <Forward f={obj(f)} />}</Loaded>
    </Page>
  );
}

function Forward({ f }) {
  const [proj, setProj] = useState('all');
  const [status, setStatus] = useState('all');
  const all = obj(f.all), rules = obj(f.rules), weeks = obj(f.weeks), rep = obj(f.reporting);
  const projects = arr(f.projects).filter(Boolean);
  const areas = projects.flatMap((p) => arr(p.areas).filter(Boolean).map((a) => ({ ...a, projectName: a.projectName || p.name, project: a.project || p.project })));
  const shownAreas = areas
    .filter((a) => proj === 'all' || a.project === proj)
    .filter((a) => status === 'all' || a.status === status)
    .map((a, i) => ({ ...a, id: `${a.project}|${a.state}|${a.circle}|${i}` }));
  // Achievable is compared with the plan of the areas that have readiness figures (all areas in DK's own data).
  const achPct = ratio(all.achievable, all.planGiven ?? all.plan);
  const by = obj(all.byConstraint);
  const mp = obj(all.manpower);
  const NR = 'Not recorded in the system';
  const noReadiness = f.live && all.achievable == null;
  const pacePct = ratio(all.pace, all.plan);

  return (
    <>
      {f.message && <div className="dkm-card"><p className="dkm-note" style={{ margin: 0 }}>{f.message}</p></div>}
      <Strip
        label="Next week"
        items={[
          { label: f.isNext ? 'Next week' : 'Week', value: `${day(f.week)}`, sub: `to ${day(f.weekEnd)} · ${arr(f.days).length || rules.workingDays || '–'} working days` },
          { label: 'Plan', value: int(all.plan), sub: `${int(all.planAreas)} of ${int(all.areas)} areas` },
          f.live ? { label: "Average 4 week pace", value: int(all.pace), sub: `${pct(pacePct, 0)} of plan`, tone: toneOfPct(pacePct, (rules.onPlan ?? 0.9) * 100, (rules.atRisk ?? 0.75) * 100) } : null,
          { label: 'Achievable', value: int(all.achievable), sub: noReadiness ? NR : `${pct(achPct, 0)} of plan${all.areasGiven != null && all.areasGiven < all.areas ? ` · ${int(all.areasGiven)} of ${int(all.areas)} areas` : ''}`, tone: toneOfPct(achPct, (rules.onPlan ?? 0.9) * 100, (rules.atRisk ?? 0.75) * 100) },
          { label: 'Gap', value: int(all.gap), tone: 'red', sub: 'good meters' },
          { label: 'On plan', value: int(all.onPlan), tone: 'green', sub: 'areas' },
          { label: 'At risk', value: int(all.atRisk), tone: 'amber', sub: 'areas' },
          { label: 'Short', value: int(all.short), tone: all.short ? 'red' : 'none', sub: 'areas' },
          { label: 'Readiness reported', value: `${int(all.reported)} / ${int(all.areas)}`, sub: `${int(all.unreported)} not reported` },
        ]}
      />

      <div className="dkm-grid c3">
        <Card title="Constraints" note="what each area can do, all areas">
          <ul className="dkm-list">
            <li><span className="grow"><b>Manpower</b><span>low {int(mp.low)} · high {int(mp.high)} · {int(mp.areas)} areas</span></span><b>{int(mp.expected)}</b></li>
            <li><span className="grow"><b>Material</b><span>{int(all.materialAreas)} areas reported</span></span><b>{int(all.material)}</b></li>
            <li><span className="grow"><b>Sites</b><span>{int(all.sitesAreas)} areas reported</span></span><b>{int(all.sites)}</b></li>
          </ul>
          {noReadiness && <p className="dkm-note">{NR}: manpower, material and site readiness are not entered for any area.</p>}
        </Card>
        <Card title="Binding constraint" note="areas held back by it">
          <ul className="dkm-list">
            {CONSTRAINTS.map((k) => (
              <li key={k}>
                <span className="grow"><b>{words(k)}</b></span>
                <div style={{ flex: '1 1 120px', minWidth: 0 }}><Meter value={by[k] ?? 0} max={all.areas || 1} label={int(by[k])} tone="red" /></div>
              </li>
            ))}
          </ul>
          {noReadiness && <p className="dkm-note">{NR}, so no constraint can be named.</p>}
        </Card>
        <Card title="Weeks and days">
          <dl className="dkm-kv">
            <div><dt>This Week</dt><dd>{day(weeks.current)}</dd></div>
            <div><dt>Next Week</dt><dd>{day(weeks.next)}</dd></div>
            <div><dt>Today</dt><dd>{day(f.today)}</dd></div>
            <div><dt>Data as Of</dt><dd>{day(f.asOf)}</dd></div>
          </dl>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 'var(--s3)' }}>
            {arr(f.days).map((d) => <Pill key={d} tone="info">{day(d)}</Pill>)}
          </div>
          <p className="dkm-note">
            On plan at {pct((rules.onPlan ?? 0.9) * 100, 0)} of plan, at risk from {pct((rules.atRisk ?? 0.75) * 100, 0)}. {f.live ? `Pace from the last ${rules.weeksUsed ?? '–'} weeks with data.` : `Manpower from the last ${rules.weeksUsed ?? '–'} weeks; rostered within ${rules.rosteredWithin ?? '–'} days.`}
          </p>
        </Card>
      </div>

      <Card title="By project and state">
        <Table
          columns={[
            { key: 'name', label: 'Project / state', render: (r) => (r.isState ? <span style={{ paddingLeft: 14, display: 'inline-block' }}>{r.name}</span> : <b>{r.name}</b>) },
            { key: 'areas', label: 'Areas', num: true, render: (r) => int(r.areas) },
            { key: 'plan', label: 'Plan', num: true, render: (r) => int(r.plan) },
            ...(f.live ? [{ key: 'pace', label: "Average 4 week pace", num: true, render: (r) => int(r.pace) }] : []),
            { key: 'achievable', label: 'Achievable', num: true, render: (r) => int(r.achievable) },
            { key: 'gap', label: 'Gap', num: true, render: (r) => <span className="dkm-t-bad">{int(r.gap)}</span> },
            { key: 'p', label: 'Achievable vs plan', sort: (r) => ratio(r.achievable, r.plan), render: (r) => { const p = ratio(r.achievable, r.plan); return <Meter value={p} tone={toneOfPct(p)} />; } },
            { key: 'mix', label: 'On plan / risk / short', render: (r) => <><span className="dkm-t-good">{int(r.onPlan)}</span> / <span className="dkm-t-warn">{int(r.atRisk)}</span> / <span className="dkm-t-bad">{int(r.short)}</span></> },
            { key: 'manpower', label: 'Manpower', num: true, sort: (r) => r.manpower?.expected, render: (r) => int(r.manpower?.expected) },
            { key: 'material', label: 'Material', num: true, render: (r) => int(r.material) },
            { key: 'sites', label: 'Sites', num: true, render: (r) => int(r.sites) },
            { key: 'reported', label: 'Reported', num: true, render: (r) => `${int(r.reported)} / ${int(r.areas)}` },
          ]}
          rows={projects.flatMap((p) => [
            { ...obj(p.rollup), id: p.project, name: p.name || p.project },
            ...arr(p.states).filter(Boolean).map((s) => ({ ...obj(s.rollup), id: `${p.project}|${s.state}`, name: s.state, isState: true })),
          ])}
          empty="No projects."
        />
      </Card>

      <Card
        title="Areas"
        note={`${shownAreas.length} of ${areas.length}`}
        right={(
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            <Select label="Project" value={proj} onChange={setProj} options={[{ id: 'all', label: 'All Projects' }, ...projects.map((p) => ({ id: p.project, label: p.name || p.project }))]} />
            <Select label="Status" value={status} onChange={setStatus} options={[{ id: 'all', label: 'Any Status' }, ...Object.keys(STATUS_LABEL).map((k) => ({ id: k, label: STATUS_LABEL[k] }))]} />
          </span>
        )}
      >
        <Table
          initialSort={{ key: 'gap', dir: 'desc' }}
          columns={[
            { key: 'circle', label: 'Area', render: (a) => <><b>{a.circle || '–'}, {a.state || '–'}</b><span className="sub">{a.projectName}{a.owner ? ` · ${a.owner}` : ''}</span></> },
            { key: 'status', label: 'Status', render: (a) => <Pill tone={statusTone(a.status)}>{STATUS_LABEL[a.status] || words(a.status || '–')}</Pill> },
            { key: 'plan', label: 'Plan', num: true, sort: (a) => a.plan?.meters, render: (a) => <span title={a.plan?.sourceText || ''}>{int(a.plan?.meters)}</span> },
            ...(f.live ? [{ key: 'pace', label: "Average 4 week pace", num: true, sort: (a) => a.pace?.expected, render: (a) => (a.pace ? <>{int(a.pace.expected)}<span className="sub">{a.pace.perDay} a day</span></> : '–') }] : []),
            { key: 'achievable', label: 'Achievable', num: true, render: (a) => int(a.achievable) },
            { key: 'gap', label: 'Gap', num: true, render: (a) => <span className="dkm-t-bad">{int(a.gap)}</span> },
            { key: 'binding', label: 'Binds', render: (a) => (a.binding ? <Pill tone="amber">{words(a.binding)}</Pill> : '–') },
            { key: 'manpower', label: 'Manpower', num: true, sort: (a) => a.manpower?.expected, render: (a) => <>{int(a.manpower?.expected)}<span className="sub">{int(a.manpower?.techs)} techs · {pct((a.manpower?.attendance ?? null) == null ? null : a.manpower.attendance * 100, 0)} att.</span></> },
            { key: 'material', label: 'Material', num: true, render: (a) => int(a.material) },
            { key: 'sites', label: 'Sites', num: true, render: (a) => int(a.sites) },
            { key: 'workingDays', label: 'Days', num: true, render: (a) => int(a.workingDays) },
            { key: 'todo', label: 'To do', render: (a) => a.todo || a.message || '–' },
            { key: 'ready', label: 'Readiness', sort: (a) => (a.readiness?.reported ? 1 : 0), render: (a) => (a.readiness?.reported ? <Pill tone="green">Reported</Pill> : <Pill>Not Reported</Pill>) },
          ]}
          rows={shownAreas}
          empty="No areas match."
        />
        {areas[0]?.plan?.sourceText && <p className="dkm-note">Plan source: {areas[0].plan.sourceText}.</p>}
        <p className="dkm-note">{f.live
          ? "Pace is the area's valid installations per working day over the last 4 weeks with data, times next week's working days. Achievable is the smallest of manpower, material and sites where those are given; '–' means not recorded."
          : 'Manpower is estimated from technicians, attendance and meters per technician-day in recent weeks (low / expected / high). Achievable is the smallest of manpower, material and sites.'}</p>
      </Card>

      <Card title="Readiness reporting" note={rep.complete == null ? `${int(rep.areas)} areas` : `${int(rep.complete)} complete · ${int(rep.partial)} partial · ${int(rep.none)} none of ${int(rep.areas)}`}>
        <Table
          columns={[
            { key: 'circle', label: 'Area', render: (r) => <><b>{r.circle || '–'}, {r.state || '–'}</b><span className="sub">{r.projectName}</span></> },
            ...['material', 'sites', 'crews'].map((k) => ({
              key: k, label: words(k), render: (r) => (r[k] ? <><Pill tone="green">Got</Pill>{r[`${k}ByName`] && <span className="sub">{r[`${k}ByName`]}</span>}</> : <Pill>Missing</Pill>),
            })),
            { key: 'at', label: 'Reported', render: (r) => day(r.at) },
            { key: 'expected', label: 'Expected from', render: (r) => [...new Set(Object.values(obj(r.expected)).flatMap(arr))].join('; ') || '–' },
            { key: 'complete', label: 'Complete', render: (r) => <Pill tone={r.complete ? 'green' : 'amber'}>{r.complete ? 'Yes' : 'No'}</Pill> },
          ]}
          rows={arr(rep.list).filter(Boolean).map((r, i) => ({ ...r, id: `${r.project}|${r.state}|${r.circle}|${i}` }))}
          empty={rep.note || 'No areas to report.'}
        />
      </Card>
    </>
  );
}
