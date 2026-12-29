// Shared building blocks for the DK dashboard modules (data from Genus_dk, see ../data/dkData.js).
// Plain components on the dkm-* classes in dkm.css, so they follow DK's light and dark themes.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Info } from 'lucide-react';
import SearchSelect from '../../components/ui/Select';
import { DataTable, Column, naturalSort } from '../../components/ui/DataTable';
import PageMeta from '../../components/common/PageMeta';
import { titleCase } from '../../lib/titleCase';
import './dkm.css';

/**
 * A figure that counts up from 0 when it first appears ("12,345", "87.4%", "₹1.98 Cr" all work: the first
 * number in the text is animated, the rest is kept). Anything that is not a number is shown as it is.
 */
export function CountUp({ value, duration = 900 }) {
  const text = value == null ? '' : String(value);
  const m = /^([^\d-]*)(-?[\d,]*\.?\d+)(.*)$/.exec(text);
  const target = m ? Number(m[2].replace(/,/g, '')) : NaN;
  const [shown, setShown] = useState(text);
  const ran = useRef(false);
  useEffect(() => {
    const still = typeof window === 'undefined' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (!m || !Number.isFinite(target) || still || ran.current) { setShown(text); return undefined; }
    ran.current = true;
    const decimals = (m[2].split('.')[1] || '').length;
    const grouped = m[2].includes(',');
    const fmt = (n) => (grouped ? n.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) : n.toFixed(decimals));
    let raf;
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / duration);
      const eased = 1 - (1 - k) ** 3;
      setShown(k >= 1 ? text : `${m[1]}${fmt(target * eased)}${m[3]}`);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  return <>{shown}</>;
}

/** A pointer-following light on KPI cards (CSS uses --mx / --my). */
export const spotlight = (e) => {
  const r = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty('--mx', `${e.clientX - r.left}px`);
  e.currentTarget.style.setProperty('--my', `${e.clientY - r.top}px`);
};

/* ---------- formatting ---------- */
const IN = new Intl.NumberFormat('en-IN');
export const num = (v, digits = 0) => (v == null || v === '' || Number.isNaN(+v) ? '–'
  : new Intl.NumberFormat('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(+v));
export const int = (v) => (v == null || Number.isNaN(+v) ? '–' : IN.format(Math.round(+v)));
/** 87.4 -> "87.4%"; a share 0..1 is passed with share=true. */
export const pct = (v, digits = 1, share = false) => (v == null || Number.isNaN(+v) ? '–' : `${num(share ? v * 100 : v, digits)}%`);
/** Rupees the Indian way: ₹1.98 Cr, ₹4.5 L, ₹1,777. */
export function money(v) {
  if (v == null || Number.isNaN(+v)) return '–';
  const n = +v, a = Math.abs(n);
  if (a >= 1e7) return `₹${num(n / 1e7, 2)} Cr`;
  if (a >= 1e5) return `₹${num(n / 1e5, 1)} L`;
  return `₹${int(n)}`;
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/** "2026-12-02" -> "2 Dec 2026"; "2026-11" -> "Nov 2026". */
export function day(s) {
  if (!s) return '–';
  const m = String(s).match(/^(\d{4})-(\d{2})(?:-(\d{2}))?/);
  if (!m) return String(s);
  return m[3] ? `${+m[3]} ${MONTHS[+m[2] - 1]} ${m[1]}` : `${MONTHS[+m[2] - 1]} ${m[1]}`;
}
/** A camelCase / snake_case key as words: "goodPerDay" -> "Good per day". */
export const words = (k) => String(k).replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, (c) => c.toUpperCase()).replace(/\b([A-Z])([a-z])/g, (m, a, b, i) => (i ? a.toLowerCase() + b : m));

/** DK's colour words to one tone: green / amber / red / none. */
export function tone(v) {
  const s = String(v || '').toLowerCase();
  if (/^(green|good|on-track|ok|done|met|leading|hit|best|closed|confirmed|approved)/.test(s)) return 'green';
  if (/^(amber|warn|at-risk|risk|waiting|watch|medium|middle|pending|open)/.test(s)) return 'amber';
  if (/^(red|bad|late|behind|overdue|high|crit|miss|short|lagging|rejected|escalated)/.test(s)) return 'red';
  return 'none';
}
/** A percentage of plan to a tone with DK's default bands (green >= 90, amber >= 75). */
export const toneOfPct = (p, green = 90, amber = 75) => (p == null ? 'none' : p >= green ? 'green' : p >= amber ? 'amber' : 'red');
const TONE_CLASS = { green: 'good', amber: 'warn', red: 'bad', none: '' };

/* ---------- page frame ---------- */
/** The page's title is drawn by the app's top bar; `sub` (its live definition) is handed up to it. Only the
 *  page's own tools (period pickers, filters) are drawn here. `title` is kept for callers and accessibility. */
export function Page({ title, sub, tools, sample, children }) {
  return (
    <div className="dkm-page" aria-label={typeof title === 'string' ? titleCase(title) : undefined}>
      <PageMeta sub={typeof sub === 'string' ? sub : ''} />
      {tools && <header className="dkm-head"><div className="dkm-tools">{tools}</div></header>}
      {/* The "Sample data from Genus_dk" banner is hidden on every page (SampleNote stays available). */}
      {children}
    </div>
  );
}

export function SampleNote({ text }) {
  return (
    <div className="dkm-sample" role="note">
      <Info size={16} aria-hidden="true" style={{ flex: 'none', marginTop: 1, color: 'var(--info)' }} />
      <span><b>Sample data from Genus_dk.</b> {text || 'These figures are read from JSON files exported from Installer Pulse, not from the live database yet.'}</span>
    </div>
  );
}

/** Shows loading / error for a useDk / useDkMany result, else renders children(data). */
/** One loader icon while a page's data comes in. */
export function Spinner() {
  return <div className="dkm-loading" role="status" aria-busy="true" aria-label="Loading"><span className="dkm-spinner" /></div>;
}

export function Loaded({ state, children }) {
  if (state.notConnected && !state.data) {
    return <div className="dkm-card dkm-empty">This page is not connected to data in the system yet, so there is nothing to show.</div>;
  }
  if (state.error && !state.data) {
    return (
      <div className="dk-err">
        {state.error}
        {state.retry && <> <button type="button" className="dkm-retry" onClick={state.retry}>Try again</button></>}
      </div>
    );
  }
  if (state.loading && !state.data) return <Spinner />;
  if (!state.data) return null;
  if (state.loading) {
    // A filter or the period stepper changed: the last answer stays on screen, dimmed, until the new one is in, so
    // the change is visible at once (it used to look as if the filter had done nothing).
    return (
      <div className="dkm-updating" aria-busy="true" style={{ position: 'relative' }}>
        <div style={{ opacity: 0.45, pointerEvents: 'none', transition: 'opacity .15s' }}>{children(state.data)}</div>
        <div style={{ position: 'absolute', top: 24, left: 0, right: 0, display: 'flex', justifyContent: 'center' }}><Spinner /></div>
      </div>
    );
  }
  if (state.data._source === 'sample') {
    return (
      <>
        <div className="dkm-card dkm-empty" style={{ padding: '6px 12px', fontSize: 12, marginBottom: 8 }}>
          Sample data: upload the real figures in Setup › Page data.
        </div>
        {children(state.data)}
      </>
    );
  }
  return children(state.data);
}

/* ---------- controls ---------- */
export function Seg({ options, value, onChange, label }) {
  return (
    <div className="dkm-seg" role="group" aria-label={label}>
      {options.map((o) => {
        const id = typeof o === 'string' ? o : o.id;
        return (
          <button key={id} type="button" aria-pressed={id === value} onClick={() => onChange(id)}>
            {typeof o === 'string' ? o : o.label}
          </button>
        );
      })}
    </div>
  );
}

/** Searchable drop-down (PrimeReact). options: ['a', 'b'] or [{ id, label }]. */
export function Select({ options, value, onChange, label }) {
  const opts = useMemo(() => options.map((o) => (typeof o === 'string' ? { value: o, label: o } : { value: o.id, label: o.label })), [options]);
  return <SearchSelect className="dkm-select" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} options={opts} />;
}

/** The weeks of the month from the Week calendar master (Setup > Week calendar), as a DK answer lists them in `weeks`
 * ([{no, label, start, end, selected, current, future}]). value: 'current' (this week) or a past week's end date. */
export function WeekSelect({ weeks, value, onChange }) {
  const list = (Array.isArray(weeks) ? weeks : []).filter((w) => !w.future);
  if (!list.length) return null;
  const d = (s) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || '');
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' }) : s;
  };
  const idOf = (w) => (w.current ? 'current' : w.end);
  const options = list.map((w) => ({ id: idOf(w), label: `${w.label}: ${d(w.start)} – ${d(w.end)}${w.current ? ' (this week)' : ''}` }));
  const sel = list.find((w) => w.selected);
  const v = options.some((o) => o.id === value) ? value : sel ? idOf(sel) : options[options.length - 1].id;
  return <Select label="Week" options={options} value={v} onChange={onChange} />;
}

/* ---------- display ---------- */
export function Card({ title, note, right, children, style, tip }) {
  return (
    <section className="dkm-card" style={style} title={tip || (typeof title === 'string' ? figureTip(title) : undefined)}>
      {(title || right) && <h3><span>{typeof title === 'string' ? titleCase(title) : title}{note && <> <small>{note}</small></>}</span>{right}</h3>}
      {children}
    </section>
  );
}

// Hover text for the plan and target figures wherever they are shown (an item's own `hint` wins).
const FIGURE_TIPS = [
  [/^plan\b/i, 'Plan: the installations planned for the period, worked out against the target.'],
  [/target/i, 'Target: the figure your manager set for the period (GEN_001). Achievement is actual over target.'],
  [/^actual\b/i, 'Actual: what was installed from the first day of the period to the day read.'],
  [/current rate/i, 'Current rate: actual divided by the working days counted so far.'],
  [/ask rate/i, 'Ask rate: what is left of the plan or target divided by the working days left.'],
  [/achiev/i, 'Achievement: actual as a percent of the plan or target.'],
];
const figureTip = (l) => FIGURE_TIPS.find(([re]) => re.test(l))?.[1];

/** items: [{ label, value, sub, tone, icon }]. The tone colours the card (see the KPI card rules in ../dk.css). */
export function Strip({ items, label }) {
  const list = items.filter(Boolean);
  // Balanced rows on wide screens: up to 6 in one row, more split evenly (7 -> 4 + 3, 8 -> 4 + 4).
  const cols = list.length <= 6 ? list.length : Math.ceil(list.length / 2);
  return (
    <div className="dkm-strip" aria-label={label} style={{ '--cols': cols }}>
      {list.map((it) => (
        <div key={it.label} className={`dkm-kpi${it.icon ? ' has-ico' : ''}`} data-tone={TONE_CLASS[it.tone] || it.tone || undefined} onPointerMove={spotlight}>
          {it.icon && <span className="ico" aria-hidden="true"><it.icon /></span>}
          <div className="l" title={it.hint || figureTip(String(it.label)) || titleCase(String(it.label))}><span>{titleCase(String(it.label))}</span></div>
          <div className={`v ${TONE_CLASS[it.tone] || ''}`} title={typeof it.value === 'string' || typeof it.value === 'number' ? String(it.value) : undefined}>
            {typeof it.value === 'string' || typeof it.value === 'number' ? <CountUp value={it.value} /> : it.value}
          </div>
          {it.sub && <div className="d" title={typeof it.sub === 'string' ? it.sub : undefined}>{it.sub}</div>}
        </div>
      ))}
    </div>
  );
}

export function Pill({ tone: t, children, title }) {
  return <span className={`dkm-pill ${t || ''}`} title={title}>{children}</span>;
}

/** A RAG word as a coloured pill. */
export const Rag = ({ value, children }) => <Pill tone={tone(value)}>{children || words(value || '–')}</Pill>;

/** Horizontal bar: value of max (default 100), coloured by tone. */
export function Meter({ value, max = 100, tone: t, label }) {
  const w = max > 0 && value != null ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div className="dkm-meter">
      <div className="t"><div className={`f ${t || ''}`} style={{ width: `${w}%` }} /></div>
      <span className="n">{label ?? (value == null ? '–' : pct(value, 0))}</span>
    </div>
  );
}

/** A small line of values (oldest first). */
export function Spark({ values, height = 56, color = 'var(--accent)', label }) {
  const v = (values || []).map(Number).filter((x) => !Number.isNaN(x));
  if (v.length < 2) return null;
  const min = Math.min(...v), max = Math.max(...v), span = max - min || 1;
  const pts = v.map((x, i) => `${(i / (v.length - 1)) * 100},${height - 4 - ((x - min) / span) * (height - 8)}`).join(' ');
  return (
    <svg className="dkm-spark" viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" role="img" aria-label={label || 'Trend'} style={{ height }}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}

/**
 * Sortable table.
 * columns: [{ key, label, num?: bool, render?: (row) => node, sort?: (row) => value, width? }]
 * rows: objects. pageSize: rows per page, 10 by default (every DK list pages 10 at a time); 0 = no paging.
 */
export function Table({ columns, rows, onRow, pageSize, empty = 'Nothing to show.', initialSort, noExport, onSelectedChange }) {
  const size = pageSize ?? PAGE_SIZE;
  if (!rows?.length) return <p className="dkm-empty">{empty}</p>;
  return (
    <div className="dkm-tbl-wrap">
      <DataTable
        value={rows}
        pageSize={size}
        noExport={noExport}
        onSelectedChange={onSelectedChange}
        className="dkm-prime"
        tableClassName="dkm-tbl"
        emptyMessage={empty}
        {...(initialSort ? { sortField: initialSort.key, sortOrder: initialSort.dir === 'asc' ? 1 : -1 } : {})}
        rowClassName={() => (onRow ? 'click' : '')}
        onRowClick={onRow ? (e) => onRow(e.data) : undefined}
      >
        {columns.map((c) => (
          <Column
            key={c.key}
            field={c.key}
            header={typeof c.label === 'string' ? titleCase(c.label) : c.label}
            sortable
            sortFunction={(e) => naturalSort({ data: e.data, field: c.sort || c.key, order: e.order })}
            exportValue={(r) => (c.text ? c.text(r) : c.sort ? c.sort(r) : r[c.key])}
            alignHeader={c.num ? 'right' : 'left'}
            headerClassName={c.num ? 'num' : ''}
            bodyClassName={c.num ? 'num' : ''}
            headerStyle={c.width ? { width: c.width } : undefined}
            body={(r) => (c.render ? c.render(r) : fmtCell(r[c.key]))}
          />
        ))}
      </DataTable>
    </div>
  );
}

export const PAGE_SIZE = 10;

/** Rows a..b of n, with first / previous / page numbers / next / last. */
export function Pager({ page, pages, total, size = PAGE_SIZE, onPage, label = 'rows', sizes, onSize }) {
  const from = page * size + 1, to = Math.min(total, (page + 1) * size);
  // page numbers around the current one: 1 … 4 5 [6] 7 8 … 20
  const nums = [];
  for (let p = 0; p < pages; p++) {
    if (p === 0 || p === pages - 1 || Math.abs(p - page) <= 1) nums.push(p);
    else if (nums[nums.length - 1] !== '…') nums.push('…');
  }
  return (
    <nav className="dkm-pager" aria-label="Pages">
      <div className="dkm-pager-left">
        <span className="dkm-pager-info">{int(from)}–{int(to)} of {int(total)} {label}</span>
        {sizes && onSize && (
          <label className="dkm-pager-size">Rows per page
            <select value={size} onChange={(e) => onSize(Number(e.target.value))} aria-label="Rows per page">
              {sizes.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
        )}
      </div>
      <div className="dkm-pager-btns">
        <button type="button" onClick={() => onPage(page - 1)} disabled={page === 0} aria-label="Previous page"><ChevronLeft size={15} /></button>
        {nums.map((p, i) => (p === '…'
          ? <span key={`g${i}`} className="gap">…</span>
          : <button key={p} type="button" aria-current={p === page ? 'page' : undefined} onClick={() => onPage(p)}>{p + 1}</button>))}
        <button type="button" onClick={() => onPage(page + 1)} disabled={page >= pages - 1} aria-label="Next page"><ChevronRight size={15} /></button>
      </div>
    </nav>
  );
}

/** Pages any list: const { items, pager } = usePaged(list); render items, then {pager}. */
export function usePaged(list, firstSize = PAGE_SIZE, label, sizes) {
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(firstSize); // `sizes` (e.g. [10, 25, 50]) adds a Rows per page dropdown
  const all = list || [];
  const pages = Math.max(1, Math.ceil(all.length / size));
  useEffect(() => { setPage(0); }, [all.length, size]);
  const at = Math.min(page, pages - 1);
  return {
    items: all.slice(at * size, at * size + size),
    pager: pages > 1 || (sizes && all.length > 0) ? <Pager page={at} pages={pages} total={all.length} size={size} onPage={setPage} label={label} sizes={sizes} onSize={setSize} /> : null,
  };
}

export function fmtCell(v) {
  if (v == null || v === '') return '–';
  if (typeof v === 'number') return num(v, 1);
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (Array.isArray(v)) return v.every((x) => typeof x !== 'object') ? v.join(', ') : `${v.length} items`;
  if (typeof v === 'object') return v.label || v.name || v.text || JSON.stringify(v).slice(0, 60);
  if (/^\d{4}-\d{2}(-\d{2})?$/.test(v)) return day(v);
  return String(v);
}

/* ---------- generic renderer for any DK data file ---------- */
const HIDE = new Set(['rev', 'mode', 'sample', 'demo', 'me', 'can', 'canAct', 'limits', 'rules', 'href', 'links', 'countsOnly', 'user', 'scoped', 'columns', 'reasonMin', 'minReason', 'features', 'viewer', 'personas', 'kinds', 'constants', 'sampleNote', 'note']);
const isScalar = (v) => v == null || typeof v !== 'object';

/**
 * Lays out any DK JSON answer: its numbers and words as a key/value block, each list of records as a
 * sortable table, each nested object as its own card. Good enough for pages that have no own layout yet.
 */
export function Auto({ data, depth = 0, title }) {
  if (data == null) return null;
  if (Array.isArray(data)) {
    if (!data.length) return <p className="dkm-empty">Nothing yet.</p>;
    if (data.every(isScalar)) return <p>{data.join(', ')}</p>;
    const keys = [...new Set(data.slice(0, 20).flatMap((r) => Object.keys(r || {})))]
      .filter((k) => !HIDE.has(k) && data.some((r) => isScalar(r?.[k]) || (Array.isArray(r?.[k]) && r[k].every(isScalar)))).slice(0, 9);
    return <Table columns={keys.map((k) => ({ key: k, label: words(k), num: data.every((r) => r?.[k] == null || typeof r[k] === 'number') }))} rows={data} />;
  }
  if (typeof data !== 'object') return <p>{fmtCell(data)}</p>;
  const entries = Object.entries(data).filter(([k, v]) => !HIDE.has(k) && v !== null && v !== '' && !(Array.isArray(v) && !v.length));
  const scalars = entries.filter(([, v]) => isScalar(v) || (Array.isArray(v) && v.every(isScalar)));
  const nested = entries.filter(([, v]) => !(isScalar(v) || (Array.isArray(v) && v.every(isScalar))));
  const body = (
    <>
      {scalars.length > 0 && (
        <dl className="dkm-kv">
          {scalars.map(([k, v]) => <div key={k}><dt>{words(k)}</dt><dd>{fmtCell(v)}</dd></div>)}
        </dl>
      )}
      {nested.map(([k, v]) => (depth >= 2
        ? <p key={k} className="dkm-note">{words(k)}: {Array.isArray(v) ? `${v.length} items` : 'details'}</p>
        : <Auto key={k} data={v} depth={depth + 1} title={`${words(k)}${Array.isArray(v) ? ` (${v.length})` : ''}`} />))}
    </>
  );
  if (depth === 0) return <div className="dkm-grid">{title ? <Card title={title}>{body}</Card> : body}</div>;
  return <Card title={title}>{body}</Card>;
}

/** KPI weightage (kpi_person_weight) as shares of 100 %: one row per weighted KPI with a meter, and the total. */
export function WeightList({ rows, empty = 'No KPI weightage is set.' }) {
  const list = Array.isArray(rows) ? rows.filter(Boolean) : [];
  if (!list.length) return <p className="dkm-empty">{empty}</p>;
  const total = Math.round(list.reduce((a, r) => a + (+r.weight || 0), 0) * 10) / 10;
  return (
    <Table rows={list} pageSize={50} initialSort={{ key: 'weight', dir: 'desc' }} columns={[
      { key: 'name', label: 'KPI', sort: (r) => r.name, render: (r) => <span style={{ display: 'inline-block', minWidth: 160 }}><b>{r.name || r.id}</b><span className="sub">{r.id}</span></span> },
      { key: 'weight', label: `Weightage (total ${num(total, 1)}%)`, sort: (r) => +r.weight || 0, render: (r) => (
        <span style={{ display: 'inline-block', minWidth: 140 }}><Meter value={+r.weight || 0} max={100} tone="info" label={`${num(r.weight, 1)}%`} /></span>
      ) },
    ]} />
  );
}
