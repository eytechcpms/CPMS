import React, { useMemo, useState } from 'react';
import { Trophy, Scale, AlertTriangle, Users, Network, CheckCircle2, Info, Calculator } from 'lucide-react';
import { startMonth } from '../../frozen';
import { useDk, clearDk } from '../../data/dkData';
import { api } from '../../../services/api';
import { Page, Loaded, Card, Pill, Seg, Select, Pager, num, int, day, words } from '../kit';
import './league.css';

/**
 * League (DK /league): the seats of one level ranked on Meter Installation only (GEN_001).
 *   MI Achievement = actual MI / planned MI x 100, classed Leading / Steady / Lagging by limits an admin sets here.
 * From league/<role>/<month>: league (summary, standing, top performers, config), cohorts[].rows[] (one row per seat).
 * Settings are saved with PUT /dk-data/league-config (admin only).
 */
const AREA = { EH: 'Project', CPM: 'Project', CI: 'Circle', DI: 'Division', SDI: 'Sub-division' };
const CLS = { leading: { label: 'Leading', tone: 'green' }, steady: { label: 'Steady', tone: 'info' }, lagging: { label: 'Lagging', tone: 'red' } };
const ICON_COLOR = { leading: '#16a34a', steady: '#2563eb', lagging: '#dc2626' };
const GOLD = { color: '#d97706', fill: '#fbbf24' };
const ICON = {
  leading: (p) => <Trophy {...p} color={ICON_COLOR.leading} fill="#bbf7d0" />,
  steady: (p) => <Scale {...p} color={ICON_COLOR.steady} />,
  lagging: (p) => <AlertTriangle {...p} color={ICON_COLOR.lagging} fill="#fecaca" />,
};
function ClsTag({ k }) {
  const I = ICON[k];
  return <span className={`lg-tag ${k}`}><I size={14} />{CLS[k].label}</span>;
}
const arr = (v) => (Array.isArray(v) ? v : []);
const f1 = (v) => (v == null ? '–' : `${num(v, 1)}%`);
const initials = (n) => String(n || '?').split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

const csvCell = (x) => `"${String(x ?? '').replace(/"/g, '""')}"`;
const monthOptions = () => {
  const t = new Date(), out = [];
  for (let i = 0; i < 12; i += 1) {
    const d = new Date(t.getFullYear(), t.getMonth() - i, 1);
    out.push({ id: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) });
  }
  return out;
};
function download(name, rows) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([`\ufeff${rows.map((r) => r.map(csvCell).join(',')).join('\r\n')}\r\n`], { type: 'text/csv' }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function LeaguePage({ module }) {
  const months = useMemo(monthOptions, []);
  const [month, setMonth] = useState(startMonth(months));
  const [role, setRole] = useState('CI');
  const state = useDk(`league/${role}/${month}`);
  const d = state.data;
  const roles = arr(d?.roles).length ? d.roles : [{ id: 'CI', label: 'CI' }];
  const [hier, setHier] = useState('all');
  const hiers = useMemo(() => arr(d?.cohorts).map((c) => ({ id: c.id, label: c.name })), [d]);
  return (
    <Page title={module?.label || 'League'} sub={d?.month ? `${day(d.month)}${d.status ? ` · ${words(d.status)}` : ''}${d.asOf ? ` · data to ${day(d.asOf)}` : ''}` : ''}
      >
      {/* the filters of the page on one row: Level, Period and Hierarchy */}
      <div className="lg-levels">
        <span>Level</span>
        <Seg label="Level" options={roles.map((r) => ({ id: r.id, label: AREA[r.id] || r.label }))} value={role} onChange={(r) => { setRole(r); setHier('all'); }} />
        <span className="lg-sep" />
        <Select label="Period" options={months} value={month} onChange={(m) => { setMonth(m); setHier('all'); }} />
        <span className="lg-sep" />
        <Network size={16} aria-hidden="true" />
        <Select label="Hierarchy" options={[{ id: 'all', label: 'All projects / areas' }, ...hiers]} value={hier} onChange={setHier} />
      </div>
      <Loaded state={state}>{(data) => <Body d={data} role={role} hier={hier} retry={state.retry} key={`${role}${month}`} />}</Loaded>
    </Page>
  );
}

function Body({ d, role, hier = 'all', retry }) {
  const L = d.league || {};
  const cfg = L.config || { leading_min: 105, steady_min: 95, top_n: 3, page_size: 10 };
  const rows = useMemo(() => arr(d.cohorts).filter((c) => hier === 'all' || c.id === hier).flatMap((c) => arr(c.rows)), [d, hier]);
  const [q, setQ] = useState('');
  const [cls, setCls] = useState('all');
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(cfg.page_size || 10);
  const ranked = useMemo(() => [...rows].sort((a, b) => (a.score == null) - (b.score == null) || (b.score ?? 0) - (a.score ?? 0)), [rows]);
  const shown = ranked.filter((r) => (cls === 'all' || r.cls === cls)
    && (!q.trim() || `${r.name} ${r.empId} ${r.area} ${r.where} ${r.cohort}`.toLowerCase().includes(q.trim().toLowerCase())));
  const pages = Math.max(1, Math.ceil(shown.length / size));
  const cur = Math.min(page, pages - 1);
  const slice = shown.slice(cur * size, cur * size + size);
  const rankOf = (r) => (r.score == null ? null : ranked.findIndex((x) => x.id === r.id) + 1);
  // counts and shares follow the Hierarchy filter (worked out from the rows shown by it)
  const scoredN = ranked.filter((r) => r.score != null).length;
  const counts = Object.fromEntries(['leading', 'steady', 'lagging'].map((k) => [k, ranked.filter((r) => r.cls === k).length]));
  const shares = Object.fromEntries(Object.entries(counts).map(([k, n]) => [k, scoredN ? Math.round((n * 100) / scoredN) : 0]));
  const topList = ranked.filter((r) => r.score != null).slice(0, cfg.top_n || 3).map((r) => ({ id: r.id, name: r.name, score: r.score, area: r.area }));
  const st = L.standing;
  const levelWord = AREA[role] || role;
  if (!rows.length) return <Card title="League"><p className="dkm-empty">{d.message || d.reason || 'No seat of this level is in your scope this month.'}</p></Card>;
  return (
    <div className="lg">
      <div className="lg-top">
        <div className="lg-stand">
          <div className="lg-cup" aria-hidden="true"><Trophy size={40} {...GOLD} /></div>
          <div className="lg-stand-b">
            <b>My Standing <small>({levelWord} level)</small></b>
            {st ? (
              <div className="lg-stand-row">
                <div><div className="lg-big">{st.rank} <span>/ {st.of}</span></div><div className="lg-mini">among {d.title || role}s</div></div>
                <div className={`lg-box ${st.cls || ''}`}><b>{f1(st.score)}</b><small>MI Achievement</small>{st.cls && <em>{CLS[st.cls].label}</em>}</div>
              </div>
            ) : <div className="lg-mini">You are not a {d.title || role} seat in this league.</div>}
          </div>
        </div>
        <div className="lg-leaders">
          <div className="lg-leaders-t"><Trophy size={46} {...GOLD} /><b>Leading<br />Performers</b></div>
          <div className="lg-lead-row">
            {topList.length ? topList.map((t) => (
              <div key={t.id} className="lg-lead">
                <span className="lg-av">{initials(t.name)}</span>
                <div><b>{t.name}</b><em className={`lg-pct ${t.score >= cfg.leading_min ? 'g' : t.score >= cfg.steady_min ? 'b' : 'r'}`}>{f1(t.score)}</em></div>
              </div>
            )) : <p className="dkm-note" style={{ margin: 0 }}>No seat has a plan and installations this month.</p>}
          </div>
        </div>
      </div>

      <div className="lg-counts">
        <button type="button" className={`lg-cnt all${cls === 'all' ? ' on' : ''}`} onClick={() => { setCls('all'); setPage(0); }}>
          <Users size={40} color="#2563eb" fill="#bfdbfe" /><div><b>{int(rows.length)}</b><span>{levelWord === 'Project' ? 'Seats' : `${d.title || role}s`}</span></div>
        </button>
        {['leading', 'steady', 'lagging'].map((k) => { const I = ICON[k]; return (
          <button key={k} type="button" className={`lg-cnt ${k}${cls === k ? ' on' : ''}`} onClick={() => { setCls(cls === k ? 'all' : k); setPage(0); }}>
            <I size={40} />
            <div>
              <b>{CLS[k].label}</b>
              <strong>{shares[k] ?? 0}% <small>({int(counts[k] ?? 0)})</small></strong>
              <span>MI Achievement {k === 'leading' ? `≥ ${num(cfg.leading_min, 0)}%` : k === 'steady' ? `${num(cfg.steady_min, 0)}% – ${num(cfg.leading_min - 0.01, 2)}%` : `< ${num(cfg.steady_min, 0)}%`}</span>
            </div>
          </button>); })}
      </div>
      <div className="lg-main">
        <Card title="Employee MI Performance" note={`${int(shown.length)} of ${int(rows.length)} ${d.title || role} seats`}
          right={<span className="lg-tools">
            <input type="search" className="lg-search" value={q} placeholder="Search name / ID / area…" aria-label="Search" onChange={(e) => { setQ(e.target.value); setPage(0); }} />
            <button type="button" className="lg-dl" onClick={() => download(`league-${role}-${d.month}.csv`, [
              ['Rank', 'Name', 'Employee ID', 'Area', 'Project', 'Planned MI', 'Actual MI', 'MI Achievement %', 'Classification'],
              ...ranked.map((r) => [rankOf(r) ?? '', r.name, r.empId || '', r.area, r.where, r.plan ?? '', r.actual ?? '', r.score ?? '', r.cls ? CLS[r.cls].label : ''])])}>Export</button>
          </span>}>
          <div className="lg-scroll">
            <table className="lg-t" data-no-export="1">
              <thead><tr><th>#</th><th>Employee</th><th>Hierarchy ({levelWord})</th><th className="num">Planned (MI)</th><th className="num">Actual (MI)</th><th className="num">MI Achievement</th><th>Classification</th></tr></thead>
              <tbody>
                {slice.map((r) => (
                  <tr key={r.id} className={r.own ? 'me' : ''}>
                    <td><b>{rankOf(r) ?? '–'}</b></td>
                    <td><b>{r.name || 'Vacant'}</b>{r.own && <> <Pill tone="info">You</Pill></>}<small>{r.empId}</small></td>
                    <td>{r.area}<small>{r.where}</small></td>
                    <td className="num">{r.plan == null ? '–' : int(r.plan)}</td>
                    <td className="num">{r.actual == null ? '–' : int(r.actual)}</td>
                    <td className={`num lg-ach ${r.cls || ''}`}>{f1(r.score)}</td>
                    <td>{r.cls ? <ClsTag k={r.cls} /> : <small>No plan</small>}</td>
                  </tr>
                ))}
                {!slice.length && <tr><td colSpan="7" className="dkm-empty">No seat matches.</td></tr>}
              </tbody>
            </table>
          </div>
          <Pager page={cur} pages={pages} total={shown.length} size={size} onPage={setPage} label="seats" sizes={[5, 10, 20, 50]} onSize={(n) => { setSize(n); setPage(0); }} />
        </Card>

        <div className="lg-side">
          <Card title={<span className="lg-ct"><Info size={18} color="#2563eb" /> Classification Logic</span>}>
            <p className="dkm-note" style={{ marginTop: 0 }}>Seats are automatically classified based on MI Achievement (%):</p>
            {['leading', 'steady', 'lagging'].map((k) => { const I = ICON[k]; return (
              <div key={k} className={`lg-rule ${k}`}><CheckCircle2 className="lg-chk" size={20} /><I size={30} /><div><b>{CLS[k].label}</b>
                <span>MI Achievement {k === 'leading' ? `≥ ${num(cfg.leading_min, 0)}%` : k === 'steady' ? `${num(cfg.steady_min, 0)}% – ${num(cfg.leading_min - 0.01, 2)}%` : `< ${num(cfg.steady_min, 0)}%`}</span></div></div>); })}
            <div className="lg-formula"><b><Calculator size={18} color="#2563eb" /> MI Achievement (%)</b><div className="lg-frac"><em>=</em><span className="lg-fr"><i>Actual MI</i><i>Planned MI</i></span><em>× 100</em></div></div>
            <p className="dkm-note">Planned MI is the month's installation plan for the seat's area; actual MI is the valid WFM installations to date.</p>
            {L.canEdit && <Settings cfg={cfg} onSaved={() => { clearDk(); retry(); }} />}
          </Card>
        </div>
      </div>

      <details className="lg-how">
        <summary>How the league works (workflow)</summary>
        <ol className="lg-flow">
          <li><b>1 · Data ingestion</b> Planned MI (the monthly plan) and actual MI (valid WFM installations) come from the system.</li>
          <li><b>2 · MI calculation</b> MI Achievement = actual ÷ planned × 100, per employee seat and month, up to today for the running month.</li>
          <li><b>3 · Classification</b> Leading, Steady or Lagging by the limits above, which an admin can change.</li>
          <li><b>4 · Dashboard</b> Standing, leading performers, class counts, the employee table with search, filters and export, and the hierarchy of each seat.</li>
          <li><b>5 · Review and action</b> Managers review lagging seats, log remarks, set action plans (Action Tracker) and track progress in the next monthly cycle.</li>
        </ol>
        <p className="dkm-note">Each person sees their own level and those below it. {d.reason}</p>
      </details>
    </div>
  );
}

/** Admin only: the class limits and the counts of the league. */
function Settings({ cfg, onSaved }) {
  const [v, setV] = useState({ leading_min: cfg.leading_min, steady_min: cfg.steady_min, top_n: cfg.top_n, page_size: cfg.page_size });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const set = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }));
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      await api.req('PUT', '/dk-data/league-config', {
        leading_min: Number(v.leading_min), steady_min: Number(v.steady_min), top_n: Number(v.top_n), page_size: Number(v.page_size) });
      setMsg({ ok: true, text: 'Saved.' });
      onSaved();
    } catch (e) { setMsg({ ok: false, text: e.message || 'Could not save.' }); } finally { setBusy(false); }
  };
  return (
    <div className="lg-admin">
      <h4>League settings (admin)</h4>
      <label>Leading from (%)<input type="number" step="0.01" value={v.leading_min} onChange={set('leading_min')} /></label>
      <label>Steady from (%)<input type="number" step="0.01" value={v.steady_min} onChange={set('steady_min')} /></label>
      <label>Leading performers shown<input type="number" min="1" max="20" value={v.top_n} onChange={set('top_n')} /></label>
      <label>Rows per page<input type="number" min="5" max="100" value={v.page_size} onChange={set('page_size')} /></label>
      <p className="dkm-note">Lagging is everything below Steady. Steady from must be lower than Leading from.</p>
      <button type="button" className="lg-dl" disabled={busy} onClick={save}>{busy ? 'Saving…' : 'Save settings'}</button>
      {msg && <p className={`dkm-note ${msg.ok ? '' : 'lg-err'}`}>{msg.text}</p>}
    </div>
  );
}



