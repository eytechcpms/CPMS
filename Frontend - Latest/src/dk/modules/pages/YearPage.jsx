import React, { useState } from 'react';
import { useDk, useDkMany } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Rag, Meter, Table, Select, num, int, pct, day, words, tone, toneOfPct } from '../kit';

const arr = (v) => (Array.isArray(v) ? v : []);
const nm = (v) => (v == null ? '' : typeof v === 'object' ? v.name || v.username || '' : String(v));
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
/** Share of a against b as a percentage, or null. */
const ratio = (a, b) => (a == null || !b ? null : (a / b) * 100);

/** Checklist status of year-open items to a tone. */
const ITEM_TONE = { done: 'green', ok: 'green', ready: 'green', confirmed: 'green', review: 'amber', todo: 'red', notset: 'red' };
const itemTone = (s) => ITEM_TONE[String(s || '').toLowerCase()] || tone(s);

/** A plan figure that may be a number or an object with a total. */
const figure = (v) => (v == null ? null : typeof v === 'number' ? v : v.total ?? v.target ?? v.meters ?? null);

export default function YearPage({ module }) {
  const [project, setProject] = useState(null);
  const state = useDkMany({ year: 'year', list: 'year-list', open: 'year-open' });
  const options = arr(state.data?.year?.projects).filter((p) => p && p.id).map((p) => ({ id: p.id, label: p.name || p.id }));
  // Open on the person's first project.
  const proj = project && options.some((o) => o.id === project) ? project : options[0]?.id || null;
  const annual = useDk(proj ? `year-annual/${proj}` : null);

  return (
    <Page
      title={module?.label || 'Year'}
      sub={module?.hint || 'The financial year: target, phasing and actual good meters, month by month.'}
      tools={options.length ? <Select label="Project for the annual plan" options={options} value={proj} onChange={setProject} /> : null}
    >
      <Loaded state={state}>
        {(d) => (
          <>
            {d.year?.message && <div className="dkm-card dkm-empty">{d.year.message}</div>}
            <YearBody y={obj(d.year)} />
            <div className="dkm-grid c2">
              <YearList list={obj(d.list)} fallback={arr(d.year?.years)} />
              <YearOpen o={obj(d.open)} />
            </div>
          </>
        )}
      </Loaded>
      {proj && <Loaded state={annual}>{(a) => <Annual a={obj(a)} />}</Loaded>}
    </Page>
  );
}

function YearBody({ y }) {
  const yr = obj(y.year), ytd = obj(y.ytd), ty = obj(y.toYesterday);
  const months = arr(y.months).filter(Boolean);
  const cur = months.find((m) => m.month === y.curMonth) || null;
  const curActual = obj(cur?.actual);
  const yearPct = ratio(yr.actual, yr.target);
  const tyPct = ratio(ty.actual, ty.phasing);
  const curPct = ratio(curActual.good, cur?.phasing);

  return (
    <>
      <Strip
        label="Year at a glance"
        items={[
          { label: 'Financial year', value: y.label || y.fy || '–', sub: `${y.quarter || '–'} · month ${y.monthOfYear ?? '–'} of 12${y.current ? ' · current' : ''}` },
          { label: 'Today', value: day(y.today), sub: `Yesterday ${day(y.yesterday)}` },
          { label: 'Year target', value: int(yr.target), sub: yr.targetKind ? words(yr.targetKind) : 'good meters' },
          { label: 'Actual this year', value: int(yr.actual), sub: `${pct(yearPct)} of target · ${int(yr.installs)} installs`, tone: 'none' },
          { label: 'To yesterday vs phasing', value: pct(tyPct, 0), sub: `${int(ty.actual)} of ${int(ty.phasing)}`, tone: toneOfPct(tyPct) },
          { label: 'Gap for the year', value: int(yr.gap), tone: yr.gap > 0 ? 'red' : 'green', sub: `${yr.remainingMonths ?? '–'} months left` },
          { label: 'Needed per month', value: int(yr.rateNeeded), sub: yr.rateNote || null },
        ]}
      />

      <div className="dkm-grid c2">
        <Card title="Current month" note={cur ? cur.name || day(cur.month) : day(y.curMonth)} right={cur ? <Rag value={cur.state}>{words(cur.state || '–')}</Rag> : null}>
          {cur ? (
            <>
              <dl className="dkm-kv">
                <div><dt>Phasing</dt><dd>{int(cur.phasing)}</dd></div>
                <div><dt>Plan</dt><dd>{int(figure(cur.plan))}</dd></div>
                <div><dt>{y.mode === 'live' ? 'Targets Set by a Manager' : 'Plans Locked'}</dt><dd>{int(cur.planLocked)} of {int(cur.planOf)}</dd></div>
                <div><dt>Good Meters so Far</dt><dd>{int(curActual.good)}</dd></div>
                <div><dt>Installs</dt><dd>{int(curActual.installs)}</dd></div>
                <div><dt>Days with Data</dt><dd>{int(curActual.days)}</dd></div>
              </dl>
              <div style={{ marginTop: 'var(--s3)' }}>
                <div className="dkm-small dkm-muted">Good Meters Against the Month's Phasing</div>
                <Meter value={curPct} tone={toneOfPct(curPct)} />
              </div>
              {ty.phasingNote && <p className="dkm-note">{ty.phasingNote}</p>}
            </>
          ) : <p className="dkm-empty">No figures for {day(y.curMonth)}.</p>}
        </Card>

        <Card title="Progress against the year">
          <Table
            columns={[
              { key: 'label', label: 'Period', render: (r) => <><b>{r.label}</b><span className="sub">{r.sub}</span></> },
              { key: 'phasing', label: 'Phasing', num: true, render: (r) => int(r.phasing) },
              { key: 'actual', label: 'Actual', num: true, render: (r) => int(r.actual) },
              { key: 'installs', label: 'Installs', num: true, render: (r) => int(r.installs) },
              { key: 'gap', label: 'Gap', num: true, render: (r) => <span className={r.gap > 0 ? 'dkm-t-bad' : 'dkm-t-good'}>{int(r.gap)}</span> },
              { key: 'p', label: '% of phasing', num: true, sort: (r) => ratio(r.actual, r.phasing), render: (r) => { const p = ratio(r.actual, r.phasing); return <Pill tone={toneOfPct(p)}>{pct(p, 0)}</Pill>; } },
            ]}
            rows={[
              { id: 'ytd', label: 'Year to Date', sub: `through ${day(ytd.through)} · ${ytd.months ?? '–'} months, ${ytd.monthsWithData ?? 0} with data`, ...ytd },
              { id: 'ty', label: 'To Yesterday', sub: `through ${day(ty.through)}`, ...ty },
              { id: 'year', label: 'Whole Year', sub: `target ${int(yr.target)} · ${yr.monthsWithData ?? 0} months with data`, ...yr },
            ]}
          />
          <p className="dkm-note">Year plan: {yr.plan == null ? 'no approved plan' : int(figure(yr.plan))}. Phasing: {words(y.phasingKind || '–')}.</p>
        </Card>
      </div>

      <Card title="Month by month" note={y.label}>
        <Table
          columns={[
            { key: 'month', label: 'Month', render: (m) => <><b>{m.short || day(m.month)}</b><span className="sub">{m.quarter}</span></> },
            { key: 'state', label: 'State', render: (m) => <>{m.closed ? <Pill tone="green">Closed</Pill> : <Pill tone={m.ended ? 'amber' : 'info'}>{m.ended ? 'Ended, Open' : words(m.state || 'open')}</Pill>}</> },
            { key: 'phasing', label: 'Phasing', num: true, render: (m) => int(m.phasing) },
            { key: 'plan', label: 'Plan', num: true, sort: (m) => figure(m.plan), render: (m) => int(figure(m.plan)) },
            { key: 'planLocked', label: y.mode === 'live' ? 'Set by a manager' : 'Plans locked', num: true, render: (m) => `${int(m.planLocked)} / ${int(m.planOf)}` },
            { key: 'good', label: 'Good meters', num: true, sort: (m) => m.actual?.good, render: (m) => int(m.actual?.good) },
            { key: 'installs', label: 'Installs', num: true, sort: (m) => m.actual?.installs, render: (m) => int(m.actual?.installs) },
            { key: 'days', label: 'Days', num: true, sort: (m) => m.actual?.days, render: (m) => int(m.actual?.days) },
            { key: 'p', label: 'vs phasing', sort: (m) => ratio(m.actual?.good, m.phasing), render: (m) => { const p = ratio(m.actual?.good, m.phasing); return m.actual ? <Meter value={p} tone={toneOfPct(p)} /> : <span className="dkm-muted">No data</span>; } },
          ]}
          rows={months.map((m) => ({ ...m, id: m.month }))}
          empty="No months in this year."
        />
      </Card>

      <div className="dkm-grid c2">
        <Card title="Quarters">
          <Table
            columns={[
              { key: 'q', label: 'Quarter', render: (q) => <><b>{q.q}</b><span className="sub">{arr(q.months).map((m) => day(m)).join(', ')}</span></> },
              { key: 'phasing', label: 'Phasing', num: true, render: (q) => int(q.phasing) },
              { key: 'plan', label: 'Plan', num: true, render: (q) => int(figure(q.plan)) },
              { key: 'actual', label: 'Actual', num: true, render: (q) => int(q.actual) },
              { key: 'installs', label: 'Installs', num: true, render: (q) => int(q.installs) },
              { key: 'p', label: '% of phasing', num: true, sort: (q) => ratio(q.actual, q.phasing), render: (q) => (q.actual == null ? '–' : pct(ratio(q.actual, q.phasing), 0)) },
            ]}
            rows={arr(y.quarters).filter(Boolean).map((q) => ({ ...q, id: q.q }))}
          />
        </Card>

        <Card title="Projects" note="annual target status">
          <Table
            columns={[
              { key: 'name', label: 'Project', render: (p) => <b>{p.name || p.id}</b> },
              { key: 'status', label: 'Status', render: (p) => <Rag value={p.status === 'none' ? '' : p.status}>{p.status === 'none' || !p.status ? 'No Plan' : words(p.status)}</Rag> },
              { key: 'approved', label: 'Approved', num: true, sort: (p) => figure(p.approved), render: (p) => int(figure(p.approved)) },
              { key: 'pending', label: 'Pending', num: true, sort: (p) => figure(p.pending), render: (p) => int(figure(p.pending)) },
              { key: 'derived', label: 'Derived', num: true, sort: (p) => p.derived?.target, render: (p) => <>{int(p.derived?.target)}{p.derived?.reason && <span className="sub">{p.derived.reason}</span>}</> },
              { key: 'kind', label: 'In use', render: (p) => words(p.kind || '–') },
            ]}
            rows={arr(y.projects).filter(Boolean)}
            empty="No projects."
          />
          {arr(y.projects)[0]?.derived?.label && <p className="dkm-note">Derived: {arr(y.projects)[0].derived.label}.</p>}
        </Card>
      </div>

      <div className="dkm-grid c2">
        <Card title="Last year" note={y.last?.label}>
          {y.last?.available ? (
            <dl className="dkm-kv">
              <div><dt>Year to Date</dt><dd>{int(figure(y.last.ytd))}</dd></div>
              <div><dt>To the Same Day</dt><dd>{int(figure(y.last.toSameDay))}</dd></div>
              <div><dt>Target</dt><dd>{int(figure(y.last.target))}</dd></div>
            </dl>
          ) : <p className="dkm-empty">{y.last?.text || 'No data for last year.'}</p>}
          {y.record && <p className="dkm-note">Record: {typeof y.record === 'object' ? (y.record.text || `${int(y.record.good ?? y.record.value)} in ${day(y.record.month)}`) : String(y.record)}</p>}
        </Card>
        <Card title="Notes">
          {arr(y.notes).length ? (
            <ul className="dkm-list">{arr(y.notes).map((n, i) => <li key={i}><span className="grow">{n}</span></li>)}</ul>
          ) : <p className="dkm-empty">No notes.</p>}
        </Card>
      </div>
    </>
  );
}

function YearList({ list, fallback }) {
  const years = arr(list.years).length ? arr(list.years) : fallback;
  return (
    <Card title="Years" note={list.startName ? `start in ${list.startName}` : null}>
      {years.length ? (
        <ul className="dkm-list">
          {years.filter(Boolean).map((yr) => (
            <li key={yr.fy}>
              <span className="grow">
                <b>{yr.label || yr.fy}{yr.current || yr.fy === list.current ? ' (current)' : ''}</b>
                <span>{yr.hasRows ? 'Has feed data' : 'No feed data'} · {int(yr.plans)} plans, {int(yr.approved)} approved</span>
              </span>
              {yr.closed ? <Pill tone="green">Closed</Pill> : yr.opened ? <Pill tone="info">Opened</Pill> : yr.opened == null && yr.closed == null ? <Pill title="Years are not opened or closed in this system">Not Recorded</Pill> : <Pill tone="amber">Not Opened</Pill>}
            </li>
          ))}
        </ul>
      ) : <p className="dkm-empty">No years.</p>}
      {list.note && <p className="dkm-note">{list.note}</p>}
    </Card>
  );
}

function YearOpen({ o }) {
  const items = arr(o.items).filter(Boolean);
  const openIds = new Set(arr(o.open));
  return (
    <Card
      title="Opening the year"
      note={`${o.label || ''}${o.first ? ` · from ${day(o.first)}` : ''}`}
      right={<Pill tone={o.ready ? 'green' : 'amber'}>{o.ready ? 'Ready' : `${openIds.size} open`}</Pill>}
    >
      {items.length ? (
        <ul className="dkm-list">
          {items.map((it) => {
            const det = arr(it.detail);
            return (
              <li key={it.id}>
                <span className="grow">
                  <b>{it.label}</b>
                  <span>{words(it.kind || '')}{openIds.has(it.id) ? ' · blocks opening' : ''}{it.reason ? ` · ${it.reason}` : ''}</span>
                  {det.length > 0 && (det.length <= 6 ? (
                    <span>{det.join('; ')}</span>
                  ) : (
                    <details className="dkm-small" style={{ marginTop: 4 }}>
                      <summary style={{ cursor: 'pointer', color: 'var(--info)' }}>{det.length} items</summary>
                      <div className="dkm-muted" style={{ maxHeight: 200, overflowY: 'auto' }}>{det.join('; ')}</div>
                    </details>
                  ))}
                </span>
                <Pill tone={itemTone(it.status)}>{words(it.status || '–')}</Pill>
              </li>
            );
          })}
        </ul>
      ) : <p className="dkm-empty">No checklist items.</p>}
      {o.message && <p className="dkm-note">{o.message}</p>}
      {o.record && <p className="dkm-note">Opened{o.record.by ? ` by ${nm(o.record.by)}` : ''}{o.record.at ? ` on ${day(o.record.at)}` : ''}.</p>}
    </Card>
  );
}

function Annual({ a }) {
  const derived = obj(a.derived), contract = obj(a.contract), entry = a.entry ? obj(a.entry) : null;
  const dPh = obj(derived.phasing);
  const ePh = obj(entry?.phasing || entry?.approved?.phasing);
  const months = arr(a.months).filter(Boolean);
  const hasEntry = Object.keys(ePh).length > 0;
  const act = a.actual && typeof a.actual === 'object' ? a.actual : null; // valid installs per month (live data)
  const rows = months.map((m) => ({ ...m, id: m.month, derived: dPh[m.month] ?? null, entered: ePh[m.month] ?? null, done: act ? act[m.month] ?? null : null }));
  const dTotal = rows.reduce((s, r) => s + (Number(r.derived) || 0), 0);
  let run = 0;
  rows.forEach((r) => { run += Number(r.derived) || 0; r.cum = run; });

  return (
    <Card title={`Annual plan, ${a.projectName || a.project || ''}`} note={a.label}>
      <div className="dkm-grid c2">
        <div>
          {entry ? (
            <p className="dkm-small" style={{ margin: 0 }}>
              Status: <Rag value={entry.status}>{words(entry.status || '–')}</Rag>
              {entry.approved && <> In force: version {entry.approved.v}, {int(entry.approved.target)} good meters{entry.approved.by ? `, approved by ${nm(entry.approved.by)}` : ''}{entry.approved.at ? ` on ${day(entry.approved.at)}` : ''}.</>}
              {entry.status === 'submitted' && <> Waiting: {int(entry.target)}{entry.submittedBy ? ` from ${nm(entry.submittedBy)}` : ''}{entry.reason ? `, because: ${entry.reason}` : ''}.</>}
            </p>
          ) : <p className="dkm-small dkm-muted" style={{ margin: 0 }}>No annual plan entered for this project and year.</p>}
          {a.staleEntry?.note && <p className="dkm-note">{a.staleEntry.note}</p>}
          {a.message && <p className="dkm-note">{a.message}</p>}
          <p className="dkm-note">
            {act ? (derived.known ? <>The month targets for the year add up to <b>{int(derived.target)}</b> valid installations ({derived.label}).</> : derived.reason || 'No month target for this project.')
              : derived.known ? <>The contract share for the year comes to <b>{int(derived.target)}</b> good meters ({derived.label || 'derived'}).</> : derived.reason || 'No contract share could be worked out.'}
          </p>
          {a.closedYear && <p className="dkm-note">This year is closed. Nothing in its annual plan can change.</p>}
        </div>
        <div>
          {contract.known ? (
            <dl className="dkm-kv">
              <div><dt>Contract Scope</dt><dd>{int(contract.scope)}</dd></div>
              <div><dt>Done Before the Year</dt><dd>{int(contract.doneBefore)}</dd></div>
              <div><dt>Left at the Start</dt><dd>{int(contract.left)}</dd></div>
              <div><dt>Contract End</dt><dd>{day(contract.end)}</dd></div>
              <div><dt>Fair Share This Year</dt><dd>{int(contract.fair)}</dd></div>
              <div><dt>Finish</dt><dd>{contract.finish ? day(contract.finish) : '–'}</dd></div>
            </dl>
          ) : <p className="dkm-empty">{contract.reason || 'No contract figures for this project.'}</p>}
        </div>
      </div>
      {arr(contract.messages).length > 0 && (
        <ul className="dkm-list" style={{ marginTop: 'var(--s2)' }}>
          {arr(contract.messages).map((m, i) => <li key={i}><Pill tone="amber">Check</Pill><span className="grow">{m}</span></li>)}
        </ul>
      )}
      <div style={{ marginTop: 'var(--s3)' }}>
        <Table
          columns={[
            { key: 'month', label: 'Month', render: (m) => <><b>{m.name || day(m.month)}</b><span className="sub">{m.quarter}</span></> },
            { key: 'derived', label: act ? 'Month target' : 'Derived phasing', num: true, render: (m) => int(m.derived) },
            ...(act ? [
              { key: 'done', label: 'Valid installs', num: true, render: (m) => int(m.done) },
              { key: 'vs', label: 'vs target', sort: (m) => ratio(m.done, m.derived), render: (m) => (m.done == null ? <span className="dkm-muted">No data</span> : <Meter value={ratio(m.done, m.derived)} tone={toneOfPct(ratio(m.done, m.derived))} />) },
            ] : []),
            ...(hasEntry ? [{ key: 'entered', label: 'Entered', num: true, render: (m) => int(m.entered) }] : []),
            { key: 'share', label: 'Share of year', num: true, sort: (m) => m.derived, render: (m) => pct(ratio(m.derived, dTotal)) },
            { key: 'cum', label: 'Cumulative', num: true, render: (m) => int(m.cum) },
            { key: 'closed', label: 'Month', render: (m) => (m.closed ? <Pill tone="green">Closed</Pill> : <Pill>Open</Pill>) },
          ]}
          rows={rows}
          empty="No months in this plan."
        />
        <p className="dkm-note">Months add up to {int(dTotal)}{derived.target != null && Math.round(dTotal) !== Math.round(derived.target) ? ` (target ${num(derived.target)})` : ''}.</p>
      </div>
    </Card>
  );
}
