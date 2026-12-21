import React, { useMemo, useState } from 'react';
import { FROZEN_MONTH } from '../../frozen';
import { useDk } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Rag, Meter, Table, Seg, Select, int, pct, day, words, toneOfPct } from '../kit';

const ROLE_NAMES = { CPM: 'Chief Project Manager', CI: 'Circle Incharge', DI: 'Division Incharge', SDI: 'Sub-Division Incharge' };
const LEVELS = [
  { id: 'top', label: 'Project and Circles' },
  { id: 'DI', label: '+ Divisions' },
  { id: 'all', label: 'All Seats' },
];

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const ratio = (a, b) => (a == null || !b ? null : (a / b) * 100);

/** "2026-12" for a date. */
const ymOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;

const arr0 = (v) => (Array.isArray(v) ? v : []);

export default function MonthPlanPage({ module }) {
  const [project, setProject] = useState(null);
  const [month, setMonth] = useState(null);
  const meta = useDk('meta');
  const options = arr(meta.data?.projects).filter((p) => p && p.id).map((p) => ({ id: p.id, label: p.name || p.id }));
  const months = arr(meta.data?.months).filter((m) => m && m.id);
  // Open on the person's first project and the current month.
  const proj = project && options.some((o) => o.id === project) ? project : options[0]?.id || null;
  const mon = month || FROZEN_MONTH;
  const plan = useDk(proj ? `plan/${proj}-${mon}` : null);

  return (
    <Page
      title={module?.label || 'Month plan'}
      sub={module?.hint || 'The month plan of a project: its contract requirement split over the seats, and where approval stands.'}
      tools={options.length ? (
        <>
          <Select label="Project" options={options} value={proj} onChange={setProject} />
          {months.length > 0 && <Select label="Month" options={months} value={mon} onChange={setMonth} />}
        </>
      ) : null}
    >
      <Loaded state={meta}>
        {(m) => (options.length ? (
          <Loaded state={plan}>{(p) => (obj(p).live ? <LiveBody p={obj(p)} /> : <PlanBody p={obj(p)} />)}</Loaded>
        ) : <div className="dkm-card dkm-empty">{m?.message || 'No project is in your area, so there is no month plan to show.'}</div>)}
      </Loaded>
    </Page>
  );
}

/** The month plan as this system records it: each seat's GEN_001 month target against its valid installations. */
function LiveBody({ p }) {
  const [level, setLevel] = useState('top');
  const S = obj(p.summary), R = obj(p.requirement);
  const seats = arr(p.seats).filter(Boolean);
  const weeks = arr(p.weeks).filter(Boolean);
  const byId = Object.fromEntries(seats.map((s) => [s.id, s]));
  const shown = seats.filter((s) => level === 'all' || s.role === 'CPM' || s.role === 'CI' || !s.parent || (level === 'DI' && s.role === 'DI'));
  const rows = shown.map((s) => ({ ...s, parentLabel: s.parent ? byId[s.parent]?.label || s.parent : null, pctToDate: ratio(s.actual, s.planToDate) }));
  const roleCounts = seats.reduce((m, s) => { m[s.role || '?'] = (m[s.role || '?'] || 0) + 1; return m; }, {});
  const withTarget = seats.filter((s) => s.target != null).length;
  return (
    <>
      <Strip
        label="Month"
        items={[
          { label: 'Month plan', value: int(S.plan), sub: S.planFrom ? `target of ${S.planFrom}` : 'no target set' },
          { label: 'Valid installs', value: int(S.actual), sub: S.asOf ? `to ${day(S.asOf)}` : 'no data in the month yet' },
          { label: 'Plan to date', hint: 'What is Plan to Date? The part of the month plan that should have been delivered by now: the month plan spread over the working days (Monday to Saturday) that have passed so far.', value: int(S.planToDate), sub: `${pct(S.pctToDate, 0)} achieved`, tone: toneOfPct(S.pctToDate) },
          { label: 'Monthly Target Achieved %', value: pct(S.pctOfMonth, 0), tone: 'none' },
          { label: 'Working days', value: int(S.workingDays), sub: `${int(S.workingDaysDone)} with data · ${int(S.workingDaysLeft)} left` },
          { label: 'Rate per day', value: S.perDay == null ? '–' : int(S.perDay), sub: `needed ${S.askPerDay == null ? '–' : int(S.askPerDay)} per day` },
          { label: 'Delivered before the month', value: int(S.deliveredBefore), sub: 'valid installs, all time' },
        ]}
      />
      <div className="dkm-grid c2">
        <Card title={`${p.projectName || p.project || ''} · ${day(p.month)}`} right={<Pill>{withTarget} of {seats.length} seats with a target</Pill>}>
          {p.message && <p className="dkm-empty">{p.message}</p>}
          {R.basis?.text && <p className="dkm-note"><b>Plan:</b> {R.basis.text}</p>}
          {R.reason && <p className="dkm-note">{R.reason}</p>}
          {p.readOnlyNote && <p className="dkm-note">{p.readOnlyNote}</p>}
          {p.scoped && <p className="dkm-note">Your access covers part of this project; only the seats in your area are listed.</p>}
        </Card>
        <Card title="Seats" note={`${int(seats.length)} in your view`}>
          <ul className="dkm-list">
            {Object.entries(roleCounts).map(([role, n]) => {
              const tgt = seats.filter((s) => s.role === role).reduce((a, s) => a + (Number(s.target) || 0), 0);
              return (
                <li key={role}>
                  <span className="grow"><b>{ROLE_NAMES[role] || role}</b><span>{int(n)} seat{n === 1 ? '' : 's'} · targets add up to {int(tgt)}</span></span>
                  <Pill>{role}</Pill>
                </li>
              );
            })}
          </ul>
          {!seats.length && <p className="dkm-empty">No seat of this project is in your area.</p>}
        </Card>
      </div>
      <Card title="Target and installs by seat" right={<Seg label="Seat levels" options={LEVELS} value={level} onChange={setLevel} />}>
        <Table
          columns={[
            { key: 'label', label: 'Seat', render: (s) => <><b>{s.label || s.id}</b>{s.parentLabel && <span className="sub">under {s.parentLabel}</span>}</> },
            { key: 'role', label: 'Role', render: (s) => <Pill>{s.role || '–'}</Pill> },
            { key: 'areas', label: 'Areas', render: (s) => (arr0(s.areaNames).length ? arr0(s.areaNames).join(', ') : (s.area || <span className="dkm-muted">Not set in Location Master</span>)) },
            { key: 'target', label: 'Month target', num: true, render: (s) => (s.target == null ? <span className="dkm-muted">Not set</span> : int(s.target)) },
            { key: 'planToDate', label: 'Plan to date', num: true, render: (s) => int(s.planToDate) },
            { key: 'actual', label: 'Valid installs', num: true, render: (s) => int(s.actual) },
            { key: 'pctToDate', label: 'vs plan to date', render: (s) => (s.pctToDate == null ? <span className="dkm-muted">–</span> : <Meter value={s.pctToDate} max={120} label={pct(s.pctToDate, 0)} tone={toneOfPct(s.pctToDate)} />) },
            { key: 'targetSource', label: 'Target set', render: (s) => (s.targetSource === 'DUMMY' ? <Pill tone="amber">Sample Value</Pill> : s.targetSource ? words(String(s.targetSource).toLowerCase()) : '–') },
          ]}
          rows={rows}
          empty="No seats to show."
        />
      </Card>
      <Card title="Weeks" note={p.weekRule}>
        <Table
          columns={[
            { key: 'label', label: 'Week', render: (w) => <><b>{w.label}</b><span className="sub">{day(w.from)} to {day(w.to)}</span></> },
            { key: 'workingDays', label: 'Working days', num: true, render: (w) => int(w.workingDays) },
            { key: 'plan', label: 'Plan', num: true, render: (w) => int(w.plan) },
            { key: 'actual', label: 'Valid installs', num: true, render: (w) => (w.actual == null ? <span className="dkm-muted">{w.state === 'future' ? 'Not started' : '–'}</span> : int(w.actual)) },
            { key: 'pct', label: 'vs plan', render: (w) => (w.pct == null ? '–' : <Meter value={w.pct} max={120} label={pct(w.pct, 0)} tone={toneOfPct(w.pct)} />) },
          ]}
          rows={weeks.map((w) => ({ ...w, id: w.no }))}
          empty="No weeks."
        />
        <p className="dkm-note">A week's plan is the month plan over its working days (Monday to Saturday). As of {day(p.today)}.</p>
      </Card>
    </>
  );
}

function PlanBody({ p }) {
  const [level, setLevel] = useState('top');
  const R = obj(p.requirement);
  const seats = arr(p.seats).filter(Boolean);
  const versions = arr(p.versions).filter(Boolean);
  const floor = p.floor ?? 0.9;
  const byId = useMemo(() => Object.fromEntries(seats.map((s) => [s.id, s])), [seats]);
  // The version whose figures are shown: the one waiting, else the one sent back, else the latest.
  const V = versions.find((x) => x.v === p.pending) || (p.sentBack && typeof p.sentBack === 'object' ? p.sentBack : null) || versions[versions.length - 1] || null;
  const vRows = obj(V?.rows);
  const vReasons = obj(V?.reasons);
  const cpm = seats.find((s) => s.role === 'CPM');
  const totalOf = (rows) => (cpm ? rows[cpm.id] ?? null : seats.filter((s) => s.role === 'CI').reduce((a, s) => a + (Number(rows[s.id]) || 0), 0));
  const label = (id) => byId[id]?.label || id || '–';

  const roleCounts = seats.reduce((m, s) => { m[s.role || '?'] = (m[s.role || '?'] || 0) + 1; return m; }, {});
  const shown = seats.filter((s) => level === 'all' || s.role === 'CPM' || s.role === 'CI' || (level === 'DI' && s.role === 'DI'));
  const plannedTotal = V ? totalOf(vRows) : null;

  const rows = shown.map((s) => {
    const planned = V && s.id in vRows ? vRows[s.id] : null;
    const ofShare = ratio(planned, s.share);
    return {
      ...s,
      parentLabel: s.parent ? label(s.parent) : null,
      ofRequired: ratio(s.share, R.required),
      planned,
      ofShare,
      underFloor: ofShare != null && ofShare < floor * 100,
      reason: vReasons[s.id] || '',
      target: p.targets && typeof p.targets === 'object' ? obj(p.targets.rows)[s.id] ?? null : null,
    };
  });
  const showTargets = rows.some((r) => r.target != null);

  let statusTone = 'none', statusText = 'No plan waiting for approval';
  if (p.locked) { statusTone = 'green'; statusText = `Locked: version ${p.locked.v ?? '–'}`; }
  else if (p.pending) { statusTone = 'amber'; statusText = `Version ${p.pending} waiting for approval`; }
  else if (p.sentBack) { statusTone = 'red'; statusText = 'Sent Back'; }
  else if (versions.length) { statusText = `${versions.length} version${versions.length > 1 ? 's' : ''}, none waiting`; }

  return (
    <>
      <Strip
        label="Requirement"
        items={[
          { label: 'Project requirement', value: R.known ? int(R.required) : '–', sub: `good meters, ${day(p.month)}` },
          { label: 'Planned total', value: int(plannedTotal), sub: V ? `version ${V.v ?? '–'} · ${pct(ratio(plannedTotal, R.required), 0)} of requirement` : 'no version yet', tone: V ? toneOfPct(ratio(plannedTotal, R.required)) : 'none' },
          { label: 'Contract scope', value: int(R.scope), sub: `end ${day(R.end)}` },
          { label: 'Delivered before the month', value: int(R.done), sub: `${pct(ratio(R.done, R.scope), 0)} of scope` },
          { label: 'Left on the contract', value: int(R.left) },
          { label: 'Working days', value: int(R.workingDaysInMonth), sub: `in the month · ${int(R.remainingWorkingDays)} to the end date` },
          { label: 'Floor', value: pct(floor * 100, 0), sub: 'of share without a reason' },
        ]}
      />

      <div className="dkm-grid c2">
        <Card title={`${p.projectName || p.project || ''} · ${day(p.month)}`} right={<Pill tone={statusTone}>{statusText}</Pill>}>
          {!R.known && <p className="dkm-empty">{R.reason || 'No contract requirement for this project.'}</p>}
          {p.locked && (
            <p className="dkm-small" style={{ margin: '0 0 var(--s2)' }}>
              Approved{p.locked.approvedName || p.locked.approvedBy ? ` by ${p.locked.approvedName || p.locked.approvedBy}` : ''}{p.locked.approvedAt ? ` on ${day(p.locked.approvedAt)}` : ''}.
              {p.locked.late && <> <Pill tone="red">Late</Pill> Approved on or after the 1st of the month.</>}
            </p>
          )}
          {p.targets && <p className="dkm-note">The figures of version {p.targets.v ?? '–'} are now the month targets of {p.targets.seats === 1 ? 'this seat' : `these ${int(p.targets.seats)} seats`}.</p>}
          {p.locked && p.pending && <p className="dkm-note">Revision {p.pending} is waiting for approval; the locked version does not change.</p>}
          {V?.missing > 0 && <p className="dkm-note">{V.missing} circle{V.missing > 1 ? 's have' : ' has'} no planned figure yet.</p>}
          {p.sentBack && typeof p.sentBack === 'object' && (
            <p className="dkm-small"><b>Sent back by {p.sentBack.returnedName || p.sentBack.returnedBy || '–'}{p.sentBack.returnedAt ? ` on ${day(p.sentBack.returnedAt)}` : ''}:</b> {p.sentBack.returnNote || ''}</p>
          )}
          {p.scoped && <p className="dkm-note">Your access covers part of this project; only the seats in your area are listed.</p>}
          {p.readOnlyNote && <p className="dkm-note">{p.readOnlyNote}</p>}
          {R.basis?.text && <p className="dkm-note"><b>How the shares were worked out:</b> {R.basis.text}{R.frozen ? ' The shares were fixed when the plan was submitted.' : ' Shares are fixed when the plan is submitted.'}</p>}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 'var(--s3)' }}>
            {Object.entries(obj(p.can)).map(([k, v]) => <Pill key={k} tone={v ? 'info' : undefined} title={v ? 'Allowed for this viewer' : 'Not allowed for this viewer'}>{words(k)}: {v ? 'yes' : 'no'}</Pill>)}
          </div>
        </Card>

        <Card title="Seats" note={`${int(seats.length)} in the plan`}>
          <ul className="dkm-list">
            {Object.entries(roleCounts).map(([role, n]) => {
              const share = seats.filter((s) => s.role === role).reduce((a, s) => a + (Number(s.share) || 0), 0);
              return (
                <li key={role}>
                  <span className="grow"><b>{ROLE_NAMES[role] || role}</b><span>{int(n)} seat{n === 1 ? '' : 's'} · contract share {int(share)}</span></span>
                  <Pill>{role}</Pill>
                </li>
              );
            })}
          </ul>
          {!seats.length && <p className="dkm-empty">No seat of this project is in your area.</p>}
        </Card>
      </div>

      <Card title="Contract share and plan by seat" right={<Seg label="Seat levels" options={LEVELS} value={level} onChange={setLevel} />}>
        <Table
          columns={[
            { key: 'label', label: 'Seat', render: (s) => <><b>{s.label || s.id}</b>{s.parentLabel && <span className="sub">under {s.parentLabel}</span>}</> },
            { key: 'role', label: 'Role', render: (s) => <Pill>{s.role || '–'}</Pill> },
            { key: 'share', label: 'Contract share', num: true, render: (s) => int(s.share) },
            { key: 'ofRequired', label: '% of project', num: true, render: (s) => pct(s.ofRequired) },
            { key: 'planned', label: 'Planned', num: true, render: (s) => int(s.planned) },
            ...(showTargets ? [{ key: 'target', label: 'Locked target', num: true, render: (s) => int(s.target) }] : []),
            { key: 'ofShare', label: 'Planned vs share', render: (s) => (s.planned == null ? <span className="dkm-muted">Not planned</span> : <Meter value={s.ofShare} max={120} label={pct(s.ofShare, 0)} tone={s.underFloor ? 'red' : 'green'} />) },
            { key: 'reason', label: `Reason (under ${pct(floor * 100, 0)})`, render: (s) => (s.reason || (s.underFloor ? <span className="dkm-t-bad">Needed</span> : '–')) },
          ]}
          rows={rows}
          empty="No seats to show."
        />
        {!V && <p className="dkm-note">No version of this plan has been submitted yet, so only the contract share of each seat is known.</p>}
      </Card>

      <div className="dkm-grid c2">
        <Card title="Versions" note={versions.length ? `${versions.length}` : null}>
          <Table
            columns={[
              { key: 'v', label: 'Version', num: true },
              { key: 'status', label: 'Status', render: (v) => <Rag value={v.status === 'submitted' ? 'pending' : v.status}>{v.status === 'returned' ? 'Sent Back' : v.status === 'approved' ? `Approved${v.late ? ' late' : ''}${p.locked?.v === v.v ? ', locked' : ''}` : 'Waiting for Approval'}</Rag> },
              { key: 'total', label: 'Total', num: true, sort: (v) => totalOf(obj(v.rows)), render: (v) => int(totalOf(obj(v.rows))) },
              { key: 'submittedAt', label: 'Submitted', render: (v) => <>{day(v.submittedAt)}<span className="sub">{v.submittedName || v.submittedBy || ''}</span></> },
              { key: 'decided', label: 'Approved / sent back', sort: (v) => v.approvedAt || v.returnedAt, render: (v) => <>{day(v.approvedAt || v.returnedAt)}<span className="sub">{v.approvedName || v.approvedBy || v.returnedName || v.returnedBy || ''}</span></> },
              { key: 'note', label: 'Note', render: (v) => v.note || v.returnNote || v.reason || '–' },
            ]}
            rows={versions.map((v, i) => ({ ...v, id: v.v ?? i }))}
            empty="No version submitted yet."
          />
        </Card>
        <Card title="Sent back" note={arr(p.returned).length ? `${arr(p.returned).length}` : null}>
          {arr(p.returned).length ? (
            <ul className="dkm-list">
              {arr(p.returned).filter(Boolean).map((r, i) => (
                <li key={r.v ?? i}>
                  <span className="grow">
                    <b>Version {r.v ?? '–'}{r.returnedName || r.returnedBy ? `, by ${r.returnedName || r.returnedBy}` : ''}</b>
                    <span>{day(r.returnedAt)}{r.returnNote ? ` · ${r.returnNote}` : ''}</span>
                  </span>
                  <Pill tone="red">Sent Back</Pill>
                </li>
              ))}
            </ul>
          ) : <p className="dkm-empty">Nothing sent back for this month.</p>}
          <p className="dkm-note">As of {day(p.today)}.</p>
        </Card>
      </div>
    </>
  );
}
