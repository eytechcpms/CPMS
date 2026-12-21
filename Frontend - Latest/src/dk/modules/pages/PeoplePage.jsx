import React, { useState } from 'react';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, Table, Select, int, pct, day, words, toneOfPct } from '../kit';
import './team.css';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const ROLE_NAMES = { EH: 'State Head', CPM: 'Chief Project Manager', CI: 'Circle Incharge', DI: 'Division Incharge', SDI: 'Sub-Division Incharge' };
const roleName = (r) => ROLE_NAMES[r] || words(r || '–');
const projectName = (p) => p.projectName || (p.project ? `Project ${String(p.project).charAt(0).toUpperCase()}${String(p.project).slice(1)}` : '');
const isOff = (p) => p.type === 'off-role';
/** The deepest area a person covers, then the rest above it. */
function areaOf(p) {
  const parts = [p.state, p.circle, p.division, p.subdivision].filter(Boolean);
  if (!parts.length) return { main: p.project ? 'Whole Project' : 'All Projects', sub: null };
  return { main: parts[parts.length - 1], sub: parts.slice(0, -1).join(' › ') || null };
}

const PIE_COLORS = ['#0d2a44', '#f26522', '#0d9488', '#7c3aed', '#d97706', '#0284c7', '#dc2626', '#65a30d', '#db2777', '#64748b'];

/** A plain SVG pie: one slice per project, sized by head count, with a legend. */
function Pie({ data }) {
  const total = data.reduce((a, r) => a + r.n, 0) || 1;
  const R = 50;
  let start = -Math.PI / 2;
  const slices = data.map((r, i) => {
    const frac = r.n / total;
    const end = start + frac * 2 * Math.PI;
    const pt = (a) => `${60 + R * Math.cos(a)} ${60 + R * Math.sin(a)}`;
    const d = frac >= 0.9999 ? null : `M60 60 L${pt(start)} A${R} ${R} 0 ${frac > 0.5 ? 1 : 0} 1 ${pt(end)} Z`;
    start = end;
    return { ...r, d, color: PIE_COLORS[i % PIE_COLORS.length], frac };
  });
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 16 }}>
      <svg viewBox="0 0 120 120" width="160" height="160" role="img" aria-label="People by project">
        {slices.map((s) => (s.d
          ? <path key={s.name} d={s.d} fill={s.color} stroke="#fff" strokeWidth="1"><title>{`${s.name}: ${int(s.n)} people`}</title></path>
          : <circle key={s.name} cx="60" cy="60" r={R} fill={s.color}><title>{`${s.name}: ${int(s.n)} people`}</title></circle>))}
      </svg>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, flex: 1, minWidth: 160 }}>
        {slices.map((s) => (
          <li key={s.name} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, padding: '2px 0' }}>
            <i style={{ width: 10, height: 10, borderRadius: 2, background: s.color, flexShrink: 0 }} />
            <b style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{s.name}</b>
            <span style={{ marginLeft: 'auto', whiteSpace: 'nowrap' }}>{int(s.n)} ({pct(s.frac * 100, 0)}){s.off ? ` · ${int(s.off)} off-role` : ''}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function PeoplePage({ module }) {
  const state = useDk('people');
  return (
    <Page title={module?.label || 'People'} sub={module?.hint || 'Seat holders and the employee master'}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const people = arr(d.people).filter(Boolean);
  const s = obj(d.summary);
  const total = s.total ?? people.length;
  const current = s.current ?? people.filter((p) => p.current !== false && !p.to).length;
  const typeKnown = d.typeKnown !== false; // on-role / off-role is not always recorded
  const onRole = s.onRole ?? people.filter((p) => !isOff(p)).length;
  const offRole = s.offRole ?? people.filter(isOff).length;
  const roles = arr(d.roles).length ? arr(d.roles) : [...new Set(people.map((p) => p.role).filter(Boolean))];
  const byRole = roles.map((r) => {
    const here = people.filter((p) => p.role === r);
    return { id: r, n: obj(s.byRole)[r] ?? here.length, off: here.filter(isOff).length };
  });
  const projects = [...new Set(people.map(projectName).filter(Boolean))].sort();
  const byProject = projects.map((name) => {
    const here = people.filter((p) => projectName(p) === name);
    return { name, n: here.length, off: here.filter(isOff).length };
  });
  const noProject = people.filter((p) => !projectName(p)).length;
  const maxRole = Math.max(1, ...byRole.map((r) => r.n));

  if (!people.length) {
    return <Card><p className="dkm-empty">{d.message || 'No employees are in the master yet. Once the employee list is uploaded, seat holders appear here.'}</p></Card>;
  }

  return (
    <>
      {d.message && <p className="dkm-note" style={{ marginTop: 0 }}>{d.message}</p>}
      <Strip
        label="People"
        items={[
          { label: 'People in the master', value: int(total) },
          { label: 'Holding a seat now', value: int(current), sub: total ? `${pct((current / total) * 100, 0)} of the master` : null, tone: current < total ? 'amber' : 'green' },
          { label: 'On-role', value: typeKnown ? int(onRole) : 'Not recorded', sub: typeKnown && total ? `${pct((onRole / total) * 100, 0)}` : null },
          { label: 'Off-role', value: typeKnown ? int(offRole) : 'Not recorded', sub: typeKnown && total ? `${pct((offRole / total) * 100, 0)}` : null },
          { label: 'Projects', value: int(projects.length) },
        ]}
      />

      <div className="dkm-grid c2">
        <Card title="By role" note="top of the hierarchy first">
          <ul className="dkt-bars">
            {byRole.map((r) => (
              <li key={r.id}>
                <div className="top"><b>{roleName(r.id)}</b><span>{int(r.n)}{r.off ? ` · ${int(r.off)} off-role` : ''}</span></div>
                <Meter value={r.n} max={maxRole} tone="" label={int(r.n)} />
              </li>
            ))}
          </ul>
        </Card>
        <Card title="By project" note={noProject ? `${int(noProject)} ${noProject === 1 ? 'person covers' : 'people cover'} all projects` : null}>
          {byProject.length ? (
            <Pie data={byProject} />
          ) : <p className="dkm-empty">Nobody is tied to a project.</p>}
          {typeKnown && (
            <>
              <div className="dkt-split" aria-label={`${int(onRole)} on-role, ${int(offRole)} off-role`} role="img">
                <i className="on" style={{ width: `${total ? (onRole / total) * 100 : 0}%` }} />
                <i className="off" style={{ width: `${total ? (offRole / total) * 100 : 0}%` }} />
              </div>
              <div className="dkt-legend"><span><i className="on" />On-Role {int(onRole)}</span><span><i className="off" />Off-Role {int(offRole)}</span></div>
            </>
          )}
        </Card>
      </div>

      <Directory people={people} roles={roles} projects={projects} types={arr(d.types)} month={d.month} />
    </>
  );
}

function Directory({ people, roles, projects, types, month }) {
  const [q, setQ] = useState('');
  const [role, setRole] = useState('all');
  const [project, setProject] = useState('all');
  const [st, setSt] = useState('all');
  const [type, setType] = useState('all');
  const states = [...new Set(people.map((p) => p.state).filter(Boolean))].sort();
  const typeList = types.length ? types : [...new Set(people.map((p) => p.type).filter(Boolean))];

  const needle = q.trim().toLowerCase();
  const shown = people.filter((p) => (role === 'all' || p.role === role)
    && (project === 'all' || (project === '__none' ? !projectName(p) : projectName(p) === project))
    && (st === 'all' || p.state === st)
    && (type === 'all' || p.type === type)
    && (!needle || [p.name, p.managerName, roleName(p.role), projectName(p), p.state, p.circle, p.division, p.subdivision].some((x) => String(x || '').toLowerCase().includes(needle))));
  const filtered = role !== 'all' || project !== 'all' || st !== 'all' || type !== 'all' || needle;

  return (
    <Card title="Employee master" note={`${int(shown.length)} of ${int(people.length)}`}>
      <div className="dkt-bar" style={{ marginBottom: 'var(--s3)' }}>
        <input className="dkt-search" type="search" placeholder="Search name, manager or area" aria-label="Search people" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select label="Role" value={role} onChange={setRole} options={[{ id: 'all', label: 'Any Role' }, ...roles.map((r) => ({ id: r, label: roleName(r) }))]} />
        <Select label="Project" value={project} onChange={setProject} options={[{ id: 'all', label: 'Any Project' }, ...projects.map((p) => ({ id: p, label: p })), { id: '__none', label: 'All Projects (No Single Project)' }]} />
        <Select label="State" value={st} onChange={setSt} options={[{ id: 'all', label: 'Any State' }, ...states.map((s) => ({ id: s, label: s }))]} />
        {typeList.length > 1 && <Select label="Employment type" value={type} onChange={setType} options={[{ id: 'all', label: 'On- and Off-Role' }, ...typeList.map((t) => ({ id: t, label: words(t) }))]} />}
        {filtered && (
          <button type="button" className="dkm-more" style={{ marginTop: 0 }} onClick={() => { setQ(''); setRole('all'); setProject('all'); setSt('all'); setType('all'); }}>Clear Filters</button>
        )}
      </div>
      <Table
        rowKey={(p) => p.empId}
        columns={[
          { key: 'name', label: 'Name', render: (p) => <><b>{p.name || '–'}</b></> },
          { key: 'role', label: 'Role', sort: (p) => roles.indexOf(p.role), render: (p) => <span style={{ whiteSpace: 'nowrap' }}>{roleName(p.role)}</span> },
          { key: 'type', label: 'Type', render: (p) => (p.type ? <Pill tone={isOff(p) ? 'amber' : 'info'}>{words(p.type)}</Pill> : <span className="dkm-muted">Not recorded</span>) },
          { key: 'project', label: 'Project', sort: projectName, render: (p) => projectName(p) || <span className="dkm-muted">All projects</span> },
          { key: 'area', label: 'Area', sort: (p) => [p.state, p.circle, p.division, p.subdivision].filter(Boolean).join(' '), render: (p) => { const a = areaOf(p); return <><b>{a.main}</b>{a.sub && <span className="sub">{a.sub}</span>}</>; } },
          { key: 'managerName', label: 'Reports to', render: (p) => p.managerName || <span className="dkm-muted">Nobody (top)</span> },
          { key: 'reports', label: 'Team', num: true, render: (p) => (p.reports ? int(p.reports) : <span className="dkm-muted">–</span>) },
          ...(month ? [{
            key: 'pct', label: `Installs ${day(month)}`, num: true, sort: (p) => (p.pct ?? -1),
            render: (p) => (p.plan == null && p.actual == null ? <span className="dkm-muted">–</span> : (
              <span style={{ display: 'inline-block', minWidth: 130 }}>
                {int(p.actual)} of {p.plan == null ? 'no plan' : int(p.plan)}
                {p.pct != null && <Meter value={p.pct} tone={toneOfPct(p.pct)} label={pct(p.pct, 1)} />}
              </span>
            )),
          }] : []),
          { key: 'from', label: 'In seat', render: (p) => (!p.from ? <span className="dkm-muted">Not recorded</span> : <>{p.to ? `${day(p.from)} to ${day(p.to)}` : `since ${day(p.from)}`}{p.current === false && <span className="sub">no longer in the seat</span>}</>) },
        ]}
        rows={shown}
        empty="Nobody matches these filters."
      />
    </Card>
  );
}
