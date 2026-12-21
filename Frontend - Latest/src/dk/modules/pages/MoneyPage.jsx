import React from 'react';
import { useDkMany } from '../../data/dkData';
import { Page, Loaded, Spinner, Card, Strip, Pill, Spark, Table, num, int, pct, money, day, words } from '../kit';

/** Money: cost, billing and collection per project for one month, from money.json and money-history/<project>.json. */
const PROJECTS = ['aarohan', 'prakash', 'urja'];
const FILES = { money: 'money', ...Object.fromEntries(PROJECTS.map((p) => [`h:${p}`, `money-history/${p}`])) };
const arr = (v) => (Array.isArray(v) ? v : []);
const has = (v) => v != null && v !== '';
const DEFAULT_FIELDS = [
  { key: 'manpower', label: 'Manpower' }, { key: 'material', label: 'Material and Consumables' },
  { key: 'logistics', label: 'Logistics' }, { key: 'overheads', label: 'Overheads' },
  { key: 'metersBilled', label: 'Meters Billed' }, { key: 'amountBilled', label: 'Amount Billed' },
  { key: 'collected', label: 'Amount Collected' }, { key: 'outstanding', label: 'Amount Outstanding at Month End' },
  { key: 'retention', label: 'Retention Held (optional)' },
];
const COST_KEYS = ['manpower', 'material', 'logistics', 'overheads'];
const costOf = (v) => (v ? COST_KEYS.reduce((a, k) => a + (+v[k] || 0), 0) : null);

/** Month-on-month change (a share, 0.06 = +6%) as signed text; higherIsGood picks the colour. */
function Mom({ v, higherIsGood }) {
  if (v == null || Number.isNaN(+v)) return null;
  const good = higherIsGood ? v >= 0 : v <= 0;
  return <span className={v === 0 ? '' : good ? 'dkm-t-good' : 'dkm-t-bad'}>{v > 0 ? '+' : ''}{pct(v, 1, true)}</span>;
}
const momText = (v) => (v == null || Number.isNaN(+v) ? null : `${v > 0 ? '+' : ''}${pct(v, 1, true)} vs last month`);
const momTone = (v, higherIsGood) => (v == null || v === 0 ? 'none' : (higherIsGood ? v > 0 : v < 0) ? 'green' : 'red');

export default function MoneyPage({ module }) {
  const many = useDkMany(FILES);
  // nothing loaded and the backend has no source: show "not connected" instead of an error line
  const state = many.notConnected && !Object.keys(many.data || {}).length ? { ...many, data: null } : many;
  const m = state.data?.money;
  return (
    <Page
      title={module?.label || 'Money'}
      sub={m?.month ? `${day(m.month)} · ${m.closed ? 'Month closed' : 'Month open'}` : 'Cost, billing and collection per project'}
      sample={m?.banner || undefined}
    >
      <Loaded state={state}>
        {(data) => (data.money ? <Body d={data.money} all={data} /> : state.loading ? <Spinner /> : <div className="dk-err">{state.error || 'No money data.'}</div>)}
      </Loaded>
    </Page>
  );
}

function Body({ d, all }) {
  const t = d?.total || {};
  const tm = t.measures || {};
  const tp = t.previous || {};
  const mom = t.mom || {};
  const projects = arr(d?.projects);
  const fields = arr(d?.fields).length ? d.fields : DEFAULT_FIELDS;
  const trend = arr(d?.trend);
  const isMoneyField = (k) => k !== 'metersBilled';
  const queues = [
    ['Awaiting Approval', d?.awaiting, d?.awaitingTotal],
    ['Sent Back', d?.sentBack, d?.sentBackTotal],
    ['Waiting on Me', d?.waitingMine, d?.waitingMineTotal],
  ];

  const projectCols = [
    { key: 'name', label: 'Project', render: (p) => <span><b>{p.name || p.id}</b>{(p.sample || p.source === 'sample') && <> <Pill tone="info">Sample</Pill></>}</span> },
    ...fields.map((f) => ({
      key: `v:${f.key}`, label: f.label?.replace(' (optional)', '') || words(f.key), num: true,
      sort: (p) => p.values?.[f.key],
      render: (p) => (isMoneyField(f.key) ? money(p.values?.[f.key]) : int(p.values?.[f.key])),
    })),
    { key: 'totalCost', label: 'Total cost', num: true, sort: (p) => p.measures?.totalCost, render: (p) => money(p.measures?.totalCost ?? costOf(p.values)) },
    { key: 'installs', label: 'Installs', num: true, sort: (p) => p.measures?.installs ?? p.installs, render: (p) => <span>{int(p.measures?.installs ?? p.installs)}{p.installsEstimated && <span className="dkm-muted dkm-small"> est.</span>}</span> },
    { key: 'goodMeters', label: 'Good meters', num: true, sort: (p) => p.measures?.goodMeters ?? p.goodMeters, render: (p) => int(p.measures?.goodMeters ?? p.goodMeters) },
    { key: 'cpi', label: 'Cost / install', num: true, sort: (p) => p.measures?.costPerInstallation, render: (p) => money(p.measures?.costPerInstallation) },
    { key: 'cpg', label: 'Cost / good meter', num: true, sort: (p) => p.measures?.costPerGoodMeter, render: (p) => money(p.measures?.costPerGoodMeter) },
    { key: 'cpgMom', label: 'MoM', num: true, sort: (p) => p.mom?.costPerGoodMeter, render: (p) => <Mom v={p.mom?.costPerGoodMeter} /> },
    { key: 'billingLag', label: 'Billed / good meters', num: true, sort: (p) => p.measures?.billingLag, render: (p) => pct(p.measures?.billingLag, 1, true) },
    { key: 'billedMom', label: 'Billed MoM', num: true, sort: (p) => p.mom?.billed, render: (p) => <Mom v={p.mom?.billed} higherIsGood /> },
    { key: 'share', label: 'Collection share', num: true, sort: (p) => p.measures?.collectionShare, render: (p) => pct(p.measures?.collectionShare, 1, true) },
    { key: 'collectedMom', label: 'Collected MoM', num: true, sort: (p) => p.mom?.collected, render: (p) => <Mom v={p.mom?.collected} higherIsGood /> },
    { key: 'days', label: 'Outstanding days', num: true, sort: (p) => p.measures?.outstandingDays, render: (p) => num(p.measures?.outstandingDays, 1) },
    {
      key: 'approved', label: 'Status', sort: (p) => p.approvedBy || p.pending?.status || '',
      render: (p) => (p.approvedBy ? <Pill tone="green" title={day(p.approvedAt)}>Approved by {p.approvedBy}</Pill>
        : p.pending ? <Pill tone="amber">{words(p.pending.status || 'Pending')}</Pill>
          : <Pill>{p.source === 'sample' ? 'Sample' : 'Not Approved'}</Pill>),
    },
    { key: 'message', label: 'Note', render: (p) => [p.reportedAfterClose ? 'Reported after close' : null, p.message].filter(Boolean).join(' · ') },
  ];

  const sparkCards = [
    { key: 'costPerGoodMeter', label: 'Cost per Good Meter', fmt: money, color: 'var(--warn-ink)' },
    { key: 'billed', label: 'Billed', fmt: money, color: 'var(--accent)' },
    { key: 'collected', label: 'Collected', fmt: money, color: 'var(--good)' },
    { key: 'outstanding', label: 'Outstanding', fmt: money, color: 'var(--bad)' },
  ];

  return (
    <div className="dkm-grid">
      {d?.message && <p className="dkm-note" style={{ marginTop: 0 }}>{d.message}</p>}
      <Strip label="Money totals" items={[
        { label: 'Cost per good meter', value: money(tm.costPerGoodMeter), sub: momText(mom.costPerGoodMeter), tone: momTone(mom.costPerGoodMeter, false) },
        { label: 'Billed', value: money(tm.billed ?? t.values?.amountBilled), sub: momText(mom.billed), tone: momTone(mom.billed, true) },
        { label: 'Collected', value: money(tm.collected ?? t.values?.collected), sub: momText(mom.collected), tone: momTone(mom.collected, true) },
        { label: 'Outstanding', value: money(tm.outstanding ?? t.values?.outstanding), sub: tm.outstandingDays != null ? `${num(tm.outstandingDays, 1)} days of billing` : null },
        { label: 'Collection share', value: pct(tm.collectionShare, 1, true), sub: tp.collectionShare != null ? `last month ${pct(tp.collectionShare, 1, true)}` : null },
        { label: 'Total cost', value: money(tm.totalCost), sub: tp.totalCost != null ? `last month ${money(tp.totalCost)}` : null },
        { label: 'Cost per install', value: money(tm.costPerInstallation), sub: tp.costPerInstallation != null ? `last month ${money(tp.costPerInstallation)}` : null },
        { label: 'Installs', value: int(tm.installs), sub: `${int(tm.goodMeters)} good meters` },
        { label: 'Billed / good meters', value: pct(tm.billingLag, 1, true), sub: `${int(tm.metersBilled ?? t.values?.metersBilled)} meters billed` },
        { label: 'Projects reported', value: `${int(t.projects)} of ${int(t.of ?? projects.length)}` },
      ]} />

      <Card title="Projects" note={`${projects.length} projects · ${day(d?.month)}`}>
        <Table rows={projects} columns={projectCols} empty="No project has reported figures for this month." />
      </Card>

      <div className="dkm-grid c2">
        <Card title="Cost build-up" note="all projects">
          <Table rows={fields.map((f) => ({ id: f.key, label: f.label, now: t.values?.[f.key], money: isMoneyField(f.key), req: f.req }))} columns={[
            { key: 'label', label: 'Field', render: (r) => <span>{r.label}{r.req === false && <span className="dkm-muted dkm-small"> optional</span>}</span> },
            { key: 'now', label: day(d?.month), num: true, render: (r) => (r.money ? money(r.now) : int(r.now)) },
          ]} />
        </Card>
        <Card title="This month and last" note="all projects">
          <Table rows={Object.keys({ ...tm, ...tp }).map((k) => ({ id: k, k, now: tm[k], prev: tp[k] }))} columns={[
            { key: 'k', label: 'Measure', render: (r) => words(r.k) },
            { key: 'now', label: 'This month', num: true, render: (r) => fmtMeasure(r.k, r.now) },
            { key: 'prev', label: 'Last month', num: true, render: (r) => fmtMeasure(r.k, r.prev) },
          ]} />
        </Card>
      </div>

      <Card title="Trend" note={trend.length ? `${day(trend[0]?.month)} to ${day(trend[trend.length - 1]?.month)}` : null}>
        {trend.length > 1 && (
          <div className="dkm-grid c2" style={{ marginBottom: 'var(--s3)' }}>
            {sparkCards.map((s) => {
              const last = trend[trend.length - 1]?.[s.key];
              return (
                <div key={s.key} style={{ minWidth: 0 }}>
                  <div className="dkm-small dkm-muted">{s.label} <b style={{ color: 'var(--ink)' }}>{s.fmt(last)}</b></div>
                  <Spark values={trend.map((r) => r[s.key])} color={s.color} height={48} label={`${s.label} trend`} />
                </div>
              );
            })}
          </div>
        )}
        <Table rows={trend.map((r) => ({ ...r, id: r.month }))} initialSort={{ key: 'month', dir: 'desc' }} empty="No trend yet." columns={[
          { key: 'month', label: 'Month', render: (r) => <span>{day(r.month)}{r.sample && <> <Pill tone="info">Sample</Pill></>}</span> },
          { key: 'projects', label: 'Projects', num: true, render: (r) => int(r.projects) },
          { key: 'costPerGoodMeter', label: 'Cost / good meter', num: true, render: (r) => money(r.costPerGoodMeter) },
          { key: 'billed', label: 'Billed', num: true, render: (r) => money(r.billed) },
          { key: 'collected', label: 'Collected', num: true, render: (r) => money(r.collected) },
          { key: 'outstanding', label: 'Outstanding', num: true, render: (r) => money(r.outstanding) },
          { key: 'share', label: 'Collected / billed', num: true, sort: (r) => (r.billed ? r.collected / r.billed : null), render: (r) => (r.billed ? pct(r.collected / r.billed, 1, true) : '–') },
        ]} />
      </Card>

      <Card title="Versions per project" note={`figures reported for ${day(d?.month)}`}>
        <div className="dkm-grid c3">
          {(projects.length ? projects.map((p) => p.id) : PROJECTS).map((id) => {
            const h = all[`h:${id}`];
            const p = projects.find((x) => x.id === id);
            const versions = h?.current ? [...arr(h.history), h.current] : [];
            return (
              <div key={id} style={{ minWidth: 0 }}>
                <h4 style={{ margin: '0 0 var(--s2)', overflowWrap: 'anywhere' }}>{h?.name || p?.name || id}</h4>
                {!h ? <p className="dkm-empty">No history file for this project.</p>
                  : !versions.length ? <p className="dkm-empty">{h.message || 'Nothing has been reported for this project and month yet.'}</p>
                    : (
                      <Table rows={versions.map((e, i) => ({ ...e, id: i }))} columns={[
                        { key: 'status', label: 'Status', render: (e) => <span>{words(e.status || '–')}{e.reportedAfterClose && <span className="dkm-muted dkm-small"> after close</span>}</span> },
                        { key: 'cost', label: 'Cost', num: true, sort: (e) => costOf(e.values), render: (e) => money(costOf(e.values)) },
                        { key: 'billed', label: 'Billed', num: true, sort: (e) => e.values?.amountBilled, render: (e) => money(e.values?.amountBilled) },
                        { key: 'collected', label: 'Collected', num: true, sort: (e) => e.values?.collected, render: (e) => money(e.values?.collected) },
                        { key: 'outstanding', label: 'Outstanding', num: true, sort: (e) => e.values?.outstanding, render: (e) => money(e.values?.outstanding) },
                        { key: 'by', label: 'By', render: (e) => [e.submittedBy && `${e.submittedBy} ${day(e.submittedAt)}`, e.decidedBy && `decided by ${e.decidedBy} ${day(e.decidedAt)}`].filter(Boolean).join(' · ') || '–' },
                        { key: 'notes', label: 'Notes', render: (e) => [e.changeReason, e.reason].filter(Boolean).join(' · ') },
                      ]} />
                    )}
              </div>
            );
          })}
        </div>
      </Card>

      {queues.some(([, list, n]) => arr(list).length || n) && (
        <Card title="Approval queues">
          <dl className="dkm-kv">
            {queues.map(([label, list, n]) => <div key={label}><dt>{label}</dt><dd>{int(n ?? arr(list).length)}</dd></div>)}
          </dl>
          {queues.filter(([, list]) => arr(list).length).map(([label, list]) => (
            <div key={label} style={{ marginTop: 'var(--s3)' }}>
              <h4 style={{ margin: '0 0 var(--s2)' }}>{label}</h4>
              <Table rows={list.map((x, i) => ({ id: i, ...x }))} columns={[
                { key: 'project', label: 'Project', render: (x) => x.name || x.project || x.projectId || '–' },
                { key: 'month', label: 'Month', render: (x) => day(x.month) },
                { key: 'status', label: 'Status', render: (x) => words(x.status || '–') },
                { key: 'submittedBy', label: 'By', render: (x) => x.submittedBy || x.by || '–' },
                { key: 'reason', label: 'Notes', render: (x) => x.reason || x.changeReason || '' },
              ]} />
            </div>
          ))}
        </Card>
      )}

      {arr(d?.months).length > 0 && <p className="dkm-note">Months with figures: {d.months.map(day).join(' · ')}</p>}
    </div>
  );
}

function fmtMeasure(k, v) {
  if (v == null) return '–';
  if (/billingLag|collectionShare/.test(k)) return pct(v, 1, true);
  if (/outstandingDays/.test(k)) return num(v, 1);
  if (/installs|goodMeters|metersBilled/.test(k)) return int(v);
  return money(v);
}
