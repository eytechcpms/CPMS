import React, { useState, useRef, useLayoutEffect } from 'react';
import { X, FileSpreadsheet } from 'lucide-react';
import { exportXlsx } from '../../../lib/exportTable';
import { PieChart, Pie, Cell, Tooltip, Legend, ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, LabelList } from 'recharts';
import './HindrancesPage.css';
import { useDkMany } from '../../data/dkData';
import { Page, Loaded, Card, Strip, Pill, Meter, Table, Select, Seg, int, day, words, tone } from '../kit';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

const STATUS_TONE = { open: 'amber', 'in-progress': 'info', awaiting: 'amber', resolved: 'green', confirmed: 'green', withdrawn: '' };
const statusTone = (s) => (s in STATUS_TONE ? STATUS_TONE[s] : tone(s));
const ownerName = (o) => {
  if (!o) return null;
  const n = o.name || o.username || null;
  return o.follower ? `${n}, followed by ${o.follower.name || o.follower.username}` : n;
};
/** Age against the category's day target. */
const ageTone = (it) => (it.left == null ? 'none' : it.left < 0 ? 'red' : it.left <= 1 ? 'amber' : 'green');

export default function HindrancesPage({ module }) {
  const many = useDkMany({ list: 'hindrances', summary: 'hindrances-summary', review: 'hindrances-review', areas: 'hindrances-areas' });
  // nothing loaded and the backend has no source: show "not connected" instead of a page of zeros
  const state = many.notConnected && !Object.keys(many.data || {}).length ? { ...many, data: null } : many;
  return (
    <Page title={module?.label || 'Hindrances'} sub={module?.hint || 'What blocks installation in the field, who owns it and how long it has been open.'}>
      <Loaded state={state}>{(d) => <Body d={d} />}</Loaded>
    </Page>
  );
}

function Body({ d }) {
  const list = obj(d.list), summary = obj(d.summary), review = obj(d.review), areasF = obj(d.areas);
  const items = arr(list.items).filter(Boolean);
  const counts = { ...obj(list.counts), ...summary };
  const [status, setStatus] = useState('all');
  const [cat, setCat] = useState('all');
  const [ticked, setTicked] = useState([]);          // rows ticked in the Register (for Excel)
  const [ownerF, setOwnerF] = useState('all');     // Register: owner drop-down (replaces the search box)
  const [catView, setCatView] = useState('pie');   // By category and age: pie | table
  const [bandF, setBandF] = useState('all');       // days filter: one age band
  const [ageF, setAgeF] = useState('all');         // ages filter: how long a hindrance has been open (AGE_GROUPS)
  const [sel, setSel] = useState(null);

  const statuses = arr(list.statuses).filter(Boolean);
  const categories = arr(list.categories).filter(Boolean);
  const catOf = Object.fromEntries(categories.map((c) => [c.id, c]));
  const projName = Object.fromEntries(arr(areasF.projects).filter(Boolean).map((p) => [p.id, p.name || p.id]));
  const table = obj(summary.table || list.table);
  const bands = arr(table.bands).filter(Boolean);
  // category rows for the pie and the table: the server's table as it is, or, when an age group is picked, worked out from the items in it
  const ageGroup = AGE_GROUPS.find((g) => g.id === ageF);
  const catRows = (() => {
    const base = arr(table.rows).filter(Boolean);
    if (!ageGroup) return { rows: base, total: table.total };
    const m = new Map();
    items.filter((it) => Number(it.age) >= ageGroup.min && Number(it.age) <= ageGroup.max).forEach((it) => {
      const r = m.get(it.category) || { category: it.category, label: it.categoryLabel || words(it.category || ''), bands: {}, count: 0, meters: 0 };
      const b = (r.bands[it.band] = r.bands[it.band] || { count: 0, meters: 0 });
      b.count += 1; b.meters += Number(it.meters) || 0;
      r.count += 1; r.meters += Number(it.meters) || 0;
      m.set(it.category, r);
    });
    const rows = [...m.values()].sort((a, b) => b.meters - a.meters);
    const tb = {};
    rows.forEach((r) => Object.entries(r.bands).forEach(([k, v]) => { const t = (tb[k] = tb[k] || { count: 0, meters: 0 }); t.count += v.count; t.meters += v.meters; }));
    return { rows, total: { bands: tb, count: rows.reduce((a, r) => a + r.count, 0), meters: rows.reduce((a, r) => a + r.meters, 0) } };
  })();

  // owners for the drop-down: everyone who can own one, plus whoever owns one now; "No owner" for the unowned
  const ownerKey = (o) => o?.username || o?.name || null;
  const ownerOptions = (() => {
    const m = new Map();
    arr(areasF.owners).filter(Boolean).forEach((o) => m.set(ownerKey(o), o.name || o.username));
    items.forEach((it) => { if (it.owner && ownerKey(it.owner) && !m.has(ownerKey(it.owner))) m.set(ownerKey(it.owner), it.owner.name || it.owner.username); });
    return [...m.entries()].sort((a, b) => String(a[1]).localeCompare(String(b[1])));
  })();
  const shown = items.filter((it) => (status === 'all' || it.status === status)
    && (cat === 'all' || it.category === cat)
    && (ownerF === 'all' || (ownerF === '__none' ? !it.owner : ownerKey(it.owner) === ownerF)));
  const selected = sel ? items.find((it) => it.id === sel) : null;

  const byStatus = statuses.map((s) => ({ ...s, n: items.filter((it) => it.status === s.id).length, m: items.filter((it) => it.status === s.id).reduce((a, it) => a + (Number(it.meters) || 0), 0) }));
  const openItems = items.filter((it) => !['resolved', 'confirmed', 'withdrawn'].includes(it.status) && Number.isFinite(Number(it.age)));
  const avgAge = openItems.length ? Math.round(openItems.reduce((a, it) => a + Number(it.age), 0) / openItems.length) : null;
  const maxCatMeters = Math.max(1, ...arr(table.rows).map((r) => Number(r?.meters) || 0));

  return (
    <>
      <Strip
        label="Hindrances"
        items={[
          { label: 'Open', value: int(counts.open), hint: 'Meter installation problems that are still not solved.', tone: counts.open ? 'amber' : 'green' },
          { label: 'Meters blocked', value: int(counts.metersBlocked), hint: 'Meters whose installation is held up by unresolved problems.', tone: counts.metersBlocked ? 'red' : 'none' },
          { label: 'Escalated', value: int(counts.escalated), hint: 'Meter installation problems sent to a higher level for help.', tone: counts.escalated ? 'amber' : 'none' },
          { label: 'Average ageing', value: avgAge == null ? '–' : `${int(avgAge)} d`, hint: 'The meter installation problem that has been open the longest.' },
        ]}
      />

      <div className="dkm-grid w" style={{ gridTemplateColumns: 'minmax(0, 1fr)' }}>
        <Card
          title="By category & age"
          style={{ display: 'flex', flexDirection: 'column' }}
          note={`as of ${day(summary.today || list.today)}`}
          right={(
            <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
              <Select label="Days" value={bandF} onChange={setBandF} options={[{ id: 'all', label: 'All Days' }, ...bands.map((b) => ({ id: b.id, label: b.label || words(b.id) }))]} />
              <Select label="Ages" value={ageF} onChange={setAgeF} options={[{ id: 'all', label: 'Ages' }, ...AGE_GROUPS.map((g) => ({ id: g.id, label: g.label }))]} />
              <Seg label="Show" options={[{ id: 'pie', label: 'Charts' }, { id: 'table', label: 'Table' }]} value={catView} onChange={setCatView} />
            </span>
          )}
        >
          {catView === 'pie' ? (
            <CatCharts rows={catRows.rows} bands={bands} bandF={bandF} total={catRows.total} />
          ) : (
            <Table
              columns={[
                { key: 'label', label: 'Category', render: (r) => <b>{r.label}</b> },
                ...bands.filter((b) => bandF === 'all' || b.id === bandF).map((b) => ({
                  key: `b:${b.id}`, label: b.label || b.id, num: true,
                  sort: (r) => obj(obj(r.bands)[b.id]).count,
                  render: (r) => { const c = obj(obj(r.bands)[b.id]); return c.count ? <>{int(c.count)}</> : <span className="dkm-muted">–</span>; },
                })),
                ...(bandF === 'all' ? [
                  { key: 'count', label: 'Open', num: true, render: (r) => <b>{int(r.count)}</b> },
                  { key: 'meters', label: 'Meters blocked', sort: (r) => r.meters, render: (r) => <Meter value={r.meters || 0} max={r.isTotal ? r.meters || 1 : maxCatMeters} label={int(r.meters)} tone={r.isTotal ? 'red' : 'amber'} /> },
                ] : []),
              ]}
              rows={[
                ...catRows.rows.map((r) => ({ ...r, id: r.category })),
                ...(catRows.total ? [{ ...catRows.total, id: '__total', label: 'Total', isTotal: true }] : []),
              ]}
              empty="No open hindrances."
            />
          )}
        </Card>
      </div>

      {selected && <Detail it={selected} cat={catOf[selected.category]} projName={projName} onClose={() => setSel(null)} />}

      <Card
        title="Register"
        note={`${shown.length} of ${items.length}`}
        right={(
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
            {/* Excel sits here with the filters, not above the table */}
            {shown.length > 0 && (
              <span className="tbl-export" style={{ margin: 0, padding: 0 }}>
                <button type="button" disabled={!ticked.length} title={ticked.length ? `Download ${ticked.length} ticked rows` : 'Tick the rows to download'} aria-label="Download hindrances as Excel"
                  onClick={() => exportXlsx('hindrances_register',
                    ['ID', 'Area', 'Category', 'Title', 'Meters blocked', 'Raised', 'Ageing (Days)', 'Owner', 'Status'],
                    ticked.map((it) => [it.id, it.where || it.area?.circle || '', it.categoryLabel || words(it.category || ''), it.title || '', it.meters, day(it.raisedOn), it.age,
                      it.owner ? ownerName(it.owner) : '', it.statusLabel || words(it.status || '')]), 'Hindrances')}>
                  <FileSpreadsheet size={14} aria-hidden="true" /> Excel{ticked.length ? ` (${ticked.length})` : ''}
                </button>
              </span>
            )}
            <Select label="Status" value={status} onChange={setStatus} options={[{ id: 'all', label: 'Any Status' }, ...statuses.map((s) => ({ id: s.id, label: s.label || words(s.id) }))]} />
            <Select label="Category" value={cat} onChange={setCat} options={[{ id: 'all', label: 'Any Category' }, ...categories.map((c) => ({ id: c.id, label: c.label || words(c.id) }))]} />
            <Select label="Owner" value={ownerF} onChange={setOwnerF}
              options={[{ id: 'all', label: 'Any Owner' }, { id: '__none', label: 'No Owner' }, ...ownerOptions.map(([id, label]) => ({ id, label }))]} />
          </span>
        )}
      >
        <Table
          noExport
          onSelectedChange={setTicked}
          initialSort={{ key: 'age', dir: 'desc' }}
          onRow={(r) => setSel((s) => (s === r.id ? null : r.id))}
          columns={[
            { key: 'id', label: 'ID', render: (it) => <b>{it.id}</b> },
            { key: 'where', label: 'Area', render: (it) => <>{it.where || it.area?.circle || '–'}{it.area?.project && <span className="sub">{projName[it.area.project] || it.area.project}</span>}</> },
            { key: 'categoryLabel', label: 'Category', render: (it) => it.categoryLabel || words(it.category || '–') },
            { key: 'title', label: 'Title', render: (it) => <span style={{ display: 'inline-block', minWidth: 180 }}>{it.title || '–'}</span> },
            { key: 'meters', label: 'Meters blocked', num: true, render: (it) => int(it.meters) },
            { key: 'raisedOn', label: 'Raised', render: (it) => day(it.raisedOn) },
            { key: 'age', label: 'Ageing (Days)', num: true, render: (it) => <Pill tone={ageTone(it)} title={it.left != null ? `${it.age} days open` : ''}>{int(it.age)}</Pill> },
            { key: 'owner', label: 'Owner', sort: (it) => ownerName(it.owner), render: (it) => (it.owner ? <>{ownerName(it.owner)}{it.owner.kind === 'external' && <span className="sub">external</span>}</> : <Pill tone="red">No Owner</Pill>) },
            { key: 'status', label: 'Status', render: (it) => <>
              <Pill tone={statusTone(it.status)}>{it.statusLabel || words(it.status || '–')}</Pill>
              {it.overdue && <> <Pill tone="red">Overdue</Pill></>}
              {it.escalation?.level > 0 && <span className="sub">Escalated: {it.escalation.who || `level ${it.escalation.level}`}</span>}
            </> },
          ]}
          rows={shown}
          empty="No hindrance matches these filters."
        />
        <p className="dkm-note">Select a row to see its details.</p>
      </Card>

      {/* "Review by owner" is removed: the Register has an Owner drop-down instead. */}

      <Areas areasF={areasF} items={items} projName={projName} />
    </>
  );
}

/** Hindrances by category (pie chart) and by age (column chart), numbers only. */
function CatCharts({ rows, bands, bandF, total }) {
  const [hoveredCategory, setHoveredCategory] = useState(null);
  const [pieHovered, setPieHovered] = useState(false);
  const [legendHoveredCategory, setLegendHoveredCategory] = useState(null);
  const [legendTooltipPosition, setLegendTooltipPosition] = useState(null);
  const pieRef = useRef(null);
  const countIn = (r, id) => Number(obj(obj(r.bands)[id]).count) || 0;
  const cats = rows.map((r) => ({ name: r.label || words(r.category || ''), value: bandF === 'all' ? Number(r.count) || 0 : countIn(r, bandF) })).filter((x) => x.value > 0);
  const categorySum = cats.reduce((sum, category) => sum + category.value, 0) || 1;
  const legendHovered = legendHoveredCategory === null ? null : cats[legendHoveredCategory];
  const ages = bands.filter((b) => bandF === 'all' || b.id === bandF).map((b) => ({ name: b.label || b.id, value: Number(obj(obj(obj(total).bands)[b.id]).count) || 0 }));
  useLayoutEffect(() => {
    const pie = pieRef.current;
    if (legendHoveredCategory === null || !pie) {
      setLegendTooltipPosition(null);
      return;
    }
    let isCurrent = true;
    const updatePosition = () => {
      if (!isCurrent) return;
      const sector = pie.querySelector('.recharts-sector.is-active');
      if (!sector) {
        setLegendTooltipPosition(null);
        return;
      }
      const pieRect = pie.getBoundingClientRect();
      const sectorRect = sector.getBoundingClientRect();
      const tooltipWidth = Math.min(220, Math.max(120, pieRect.width - 16));
      const tooltipHeight = 58;
      const sectorX = sectorRect.left + sectorRect.width / 2 - pieRect.left;
      const sectorY = sectorRect.top + sectorRect.height / 2 - pieRect.top;
      const placeLeft = sectorX > pieRect.width / 2;
      const placeAbove = sectorY > pieRect.height / 2;
      const left = Math.max(8, Math.min(
        placeLeft ? sectorX - tooltipWidth - 8 : sectorX + 8,
        pieRect.width - tooltipWidth - 8,
      ));
      const top = Math.max(8, Math.min(
        placeAbove ? sectorY - tooltipHeight - 8 : sectorY + 8,
        pieRect.height - tooltipHeight - 8,
      ));
      setLegendTooltipPosition({ left, top });
    };
    updatePosition();
    const resizeObserver = new ResizeObserver(updatePosition);
    resizeObserver.observe(pie);
    return () => {
      isCurrent = false;
      resizeObserver.disconnect();
    };
  }, [legendHoveredCategory]);
  if (!cats.length && !ages.some((a) => a.value)) return <p className="dkm-empty">No open hindrances{bandF === 'all' ? '' : ' in this age'}.</p>;
  return (
    <div className="hindrance-charts">
      <section
        className="hindrance-chart-panel hindrance-category-panel"
        onMouseLeave={() => {
          setHoveredCategory(null);
          setPieHovered(false);
          setLegendHoveredCategory(null);
        }}
      >
        <h4 className="hindrance-chart-title">Hindrances by Category</h4>
        {/* the pie at the left, the categories listed at its right: a coloured box and the name in black */}
        <div className="hindrance-category-content">
          <div ref={pieRef} className="hindrance-category-pie">
            <ResponsiveContainer>
              <PieChart margin={{ top: 0, right: 0, bottom: 0, left: 0 }}>
                <Pie
                  data={cats}
                  dataKey="value"
                  nameKey="name"
                  outerRadius="100%"
                  paddingAngle={1}
                  stroke="var(--panel)"
                  strokeWidth={3}
                  onMouseEnter={(_, index) => {
                    setHoveredCategory(index);
                    setPieHovered(true);
                  }}
                  onMouseLeave={() => {
                    setHoveredCategory(null);
                    setPieHovered(false);
                  }}
                >
                  {cats.map((s, i) => (
                    <Cell
                      key={s.name}
                      className={hoveredCategory === i ? 'is-active' : ''}
                      fill={PIE_COLORS[i % PIE_COLORS.length]}
                    />
                  ))}
                </Pie>
                <Tooltip active={pieHovered} content={({ active, payload }) => {
                  const it = active && payload && payload[0];
                  if (!it) return null;
                  return (
                    <div className="hindrance-chart-tooltip">
                      <div className="hindrance-chart-tooltip-title">
                        <span aria-hidden="true" className="hindrance-chart-tooltip-swatch" style={{ background: it.payload.fill || it.color }} />{it.name}
                      </div>
                      <div className="hindrance-chart-tooltip-value">{it.value} open ({Math.round((it.value * 100) / categorySum)}%)</div>
                    </div>
                  );
                }} />
              </PieChart>
            </ResponsiveContainer>
            {legendHovered && legendTooltipPosition && (
              <div
                className="hindrance-chart-tooltip hindrance-category-chart-tooltip"
                role="tooltip"
                style={{ left: `${legendTooltipPosition.left}px`, top: `${legendTooltipPosition.top}px` }}
              >
                <div className="hindrance-chart-tooltip-title">
                  <span aria-hidden="true" className="hindrance-chart-tooltip-swatch" style={{ background: PIE_COLORS[legendHoveredCategory % PIE_COLORS.length] }} />
                  {legendHovered.name}
                </div>
                <div className="hindrance-chart-tooltip-value">{legendHovered.value} open ({Math.round((legendHovered.value * 100) / categorySum)}%)</div>
              </div>
            )}
          </div>
          <ul className="hindrance-category-legend">
            {cats.map((s, i) => (
              <li
                key={s.name}
                className={`hindrance-category-item${hoveredCategory === i ? ' is-active' : ''}`}
                onMouseEnter={() => {
                  setHoveredCategory(i);
                  setPieHovered(false);
                  setLegendHoveredCategory(i);
                }}
                onMouseLeave={() => {
                  setHoveredCategory(null);
                  setPieHovered(false);
                  setLegendHoveredCategory(null);
                }}
              >
                <span aria-hidden="true" className="hindrance-category-swatch" style={{ background: PIE_COLORS[i % PIE_COLORS.length] }} />
                <span className="hindrance-category-label">{s.name}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <section className="hindrance-chart-panel hindrance-age-panel">
        <h4 className="hindrance-chart-title">Hindrances by Age</h4>
        <div className="hindrance-age-plot">
          <ResponsiveContainer>
            <BarChart data={ages} margin={{ top: 20, right: 8, bottom: 8, left: 0 }}>
              <CartesianGrid vertical={false} strokeDasharray="3 3" />
              <XAxis dataKey="name" interval={0} tick={{ fontSize: 12 }} />
              <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
              <Tooltip formatter={(v) => [v, 'Open']} />
              <Bar dataKey="value" fill="#f26522" radius={[4, 4, 0, 0]} maxBarSize={44}><LabelList dataKey="value" position="top" style={{ fontSize: 12 }} /></Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
}

const PIE_COLORS = ['#2563eb', '#f97316', '#16a34a', '#9333ea', '#dc2626', '#0891b2', '#ca8a04', '#db2777', '#0f766e', '#4f46e5', '#65a30d', '#be123c', '#0284c7', '#a16207'];

/** Open hindrances as a pie: by category (slice = a category) or by age (slice = an age band), for all days or one band. */
function CatPie({ rows, bandF }) {
  const countIn = (r, id) => Number(obj(obj(r.bands)[id]).count) || 0;
  // slices are always the categories; the age (Days) filter only narrows what is counted
  const slices = rows.map((r) => ({ name: r.label || words(r.category || ''), value: bandF === 'all' ? Number(r.count) || 0 : countIn(r, bandF) }));
  const data = slices.filter((s) => s.value > 0);
  const total = data.reduce((a, s) => a + s.value, 0);
  if (!total) return <p className="dkm-empty">No open hindrances{bandF === 'all' ? '' : ' in this age'}.</p>;
  // the names go left and right of the pie, each with its colour, count and share, with room between them
  const half = Math.ceil(data.length / 2);
  const left = data.slice(0, half), right = data.slice(half);
  const legend = (list, offset) => (
    <ul style={{ listStyle: 'none', margin: 0, padding: 0, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 20 }}>
      {list.map((s, i) => (
        <li key={s.name} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 14, lineHeight: 1.4 }}>
          <span aria-hidden="true" style={{ width: 12, height: 12, borderRadius: 4, flex: '0 0 12px', marginTop: 3, background: PIE_COLORS[(i + offset) % PIE_COLORS.length] }} />
          <span style={{ flex: 1, minWidth: 0 }}>{s.name}</span>
          <b style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>{s.value} <small style={{ fontWeight: 500, opacity: 0.7 }}>({Math.round((s.value * 100) / total)}%)</small></b>
        </li>
      ))}
    </ul>
  );
  return (
    <FitDesign width={DESIGN_W} minHeight={DESIGN_MIN_H}>
      {(h) => {
        // the pie grows with the room the card has (the card is as tall as its neighbour), within limits
        const pie = Math.max(340, Math.min(h - 8, 460));
        return (
    <div style={{ display: 'grid', gridTemplateColumns: `minmax(0, 1fr) ${pie}px minmax(0, 1fr)`, alignItems: 'center', gap: 24, height: h, width: DESIGN_W }}>
      {legend(left, 0)}
      <div style={{ width: pie, height: pie }}>
        <ResponsiveContainer>
          <PieChart margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius={80} outerRadius={155} paddingAngle={2} label={false}>
              {data.map((s, i) => <Cell key={s.name} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
            </Pie>
            <Tooltip formatter={(v, n) => [`${v} open (${Math.round((v * 100) / total)}%)`, n]} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      {legend(right, half)}
    </div>
        );
      }}
    </FitDesign>
  );
}

/** How long a hindrance has been open, in days (the Ages filter). */
const AGE_GROUPS = [
  { id: 'm1', label: 'Up to 1 month', min: 0, max: 30 },
  { id: 'm3', label: '1 to 3 months', min: 31, max: 90 },
  { id: 'm6', label: '3 to 6 months', min: 91, max: 180 },
  { id: 'y1', label: '6 months to 1 year', min: 181, max: 365 },
  { id: 'y1p', label: 'Over 1 year', min: 366, max: Infinity },
];

const DESIGN_W = 880;
const DESIGN_MIN_H = 360;

/** Lays its children out at one fixed design width and scales the whole block to the space available,
 *  so the chart and its labels fill the whole card and look the same at any window size or browser zoom. */
function FitDesign({ width, minHeight, children }) {
  const wrap = useRef(null);
  const [fit, setFit] = useState({ s: 1, avail: 0 });
  useLayoutEffect(() => {
    const measure = () => {
      if (!wrap.current) return;
      const s = wrap.current.clientWidth / width, avail = wrap.current.clientHeight;
      setFit((f) => (Math.abs(f.s - s) < 0.001 && Math.abs(f.avail - avail) < 1 ? f : { s, avail }));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, [width]);
  // the block is as tall as the card leaves room for (never less than minHeight), in design pixels
  const h = Math.max(minHeight, fit.avail / fit.s);
  return (
    <div ref={wrap} style={{ position: 'relative', flex: '1 1 auto', width: '100%', minHeight: minHeight * fit.s, overflow: 'hidden' }}>
      <div style={{ position: 'absolute', top: 0, left: 0, width, transform: `scale(${fit.s})`, transformOrigin: 'top left' }}>{children(h)}</div>
    </div>
  );
}

function Detail({ it, cat, projName, onClose }) {
  const a = obj(it.area), esc = obj(it.escalation);
  const row = (k, v) => (v == null || v === '' ? null : <div key={k}><dt>{k}</dt><dd>{v}</dd></div>);
  return (
    <Card
      title={`${it.id}: ${it.title || ''}`}
      right={(
        <button type="button" className="dkm-select" onClick={onClose} aria-label="Close details" style={{ display: 'inline-flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
          <X size={14} aria-hidden="true" /> Close
        </button>
      )}
      style={{ borderLeft: '3px solid var(--accent)' }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 'var(--s3)' }}>
        <Pill tone={statusTone(it.status)}>{it.statusLabel || words(it.status || '–')}</Pill>
        <Pill tone={ageTone(it)}>{int(it.age)} of {int(it.target)} days{it.left != null ? ` (${it.left < 0 ? `${-it.left} over` : `${it.left} left`})` : ''}</Pill>
        {it.overdue && <Pill tone="red">Overdue</Pill>}
        {it.noOwner && <Pill tone="red">No Owner</Pill>}
        {esc.level > 0 && <Pill tone="amber">Escalated to {esc.who || `level ${esc.level}`}</Pill>}
        {it.awaiting && <Pill tone="amber">Waiting for Confirmation</Pill>}
        {it.reopened > 0 && <Pill>Reopened {it.reopened}x</Pill>}
        {it.sample && <Pill tone="info">Sample</Pill>}
      </div>
      {it.description && <p className="dkm-small" style={{ marginTop: 0 }}>{it.description}</p>}
      {it.next && <p className="dkm-small"><b>Next:</b> {it.next}</p>}
      <dl className="dkm-kv">
        {row('Category', `${it.categoryLabel || words(it.category || '')}${cat ? ` (target ${cat.days} days)` : ''}`)}
        {row('Project', projName[a.project] || a.project)}
        {row('State', a.state)}
        {row('Circle', a.circle)}
        {row('Zone', a.zone)}
        {row('Sub-Division', a.subdivision)}
        {row('Meters Blocked', int(it.meters))}
        {row('Age Band', it.band)}
        {row('Raised', `${day(it.raisedOn)}${it.raisedBy ? ` by ${it.raisedBy.name || it.raisedBy.username}` : ''}`)}
        {row('Owner', ownerName(it.owner) || 'Nobody')}
        {row('Due', it.due ? day(it.due) : null)}
        {row('Escalation', esc.level != null ? `Level ${esc.level}${esc.who ? `: ${esc.who}` : ''}${arr(esc.people).length ? ` (${arr(esc.people).map((p) => (typeof p === 'object' ? p?.name || p?.username : p)).join(', ')})` : ''}` : null)}
        {row('Can Own It', arr(it.owners).map((o) => o?.name || o?.username).filter(Boolean).join(', ') || null)}
        {row('Confirmers', arr(it.confirmers).map((o) => (typeof o === 'object' ? o?.name || o?.username : o)).join(', ') || null)}
        {row('Resolved By', it.resolvedBy ? (typeof it.resolvedBy === 'object' ? it.resolvedBy.name || it.resolvedBy.username || null : String(it.resolvedBy)) : null)}
        {row('Confirmed', it.confirmedOn ? `${day(it.confirmedOn)}${it.confirmedBy ? ` by ${typeof it.confirmedBy === 'object' ? it.confirmedBy.name || it.confirmedBy.username || '' : it.confirmedBy}` : ''}${it.confirmNote ? `: ${it.confirmNote}` : ''}` : null)}
        {row('Closed', it.closedOn ? `${day(it.closedOn)}${it.closedNote ? `: ${it.closedNote}` : ''}` : null)}
        {row('Meters Released', it.released != null ? int(typeof it.released === 'object' ? it.released.meters : it.released) : null)}
        {row('History Entries', int(it.historyCount))}
      </dl>
    </Card>
  );
}

function Review({ review, onPick }) {
  const groups = arr(review.groups).filter(Boolean);
  const t = obj(review.totals);
  return (
    <Card title="Review by owner" note={review.who ? `for ${review.who}, ${day(review.today)}` : day(review.today)}>
      <dl className="dkm-kv" style={{ marginBottom: 'var(--s3)' }}>
        <div><dt>Open</dt><dd>{int(t.open)}</dd></div>
        <div><dt>Meters Blocked</dt><dd>{int(t.metersBlocked)}</dd></div>
        <div><dt>Overdue</dt><dd className={t.overdue ? 'dkm-t-bad' : ''}>{int(t.overdue)}</dd></div>
        <div><dt>Escalated</dt><dd className={t.escalated ? 'dkm-t-warn' : ''}>{int(t.escalated)}</dd></div>
        <div><dt>Unowned</dt><dd className={t.unowned ? 'dkm-t-bad' : ''}>{int(t.unowned)}</dd></div>
        <div><dt>Awaiting Confirmation</dt><dd>{int(t.awaiting)}</dd></div>
        <div><dt>Oldest</dt><dd>{t.oldestDays == null ? '–' : `${int(t.oldestDays)} days`}</dd></div>
      </dl>
      {groups.length ? (
        <div className="dkm-grid c2">
          {groups.map((g) => (
            <div key={g.key || 'none'} style={{ border: '1px solid var(--line)', borderRadius: 'var(--r-card)', padding: 'var(--s3)', minWidth: 0 }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'baseline', justifyContent: 'space-between' }}>
                <b style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{g.label || ownerName(g.owner) || 'No Owner'}</b>
                <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                  <Pill>{int(arr(g.items).length)} items</Pill>
                  <Pill tone="red">{int(g.meters)} m</Pill>
                  {g.escalated > 0 && <Pill tone="amber">{int(g.escalated)} escalated</Pill>}
                  {g.overdue > 0 && <Pill tone="red">{int(g.overdue)} overdue</Pill>}
                </span>
              </div>
              {!g.owner && <p className="dkm-note" style={{ marginTop: 4 }}>Nobody owns these yet.</p>}
              <ul className="dkm-list">
                {arr(g.items).filter(Boolean).map((it) => (
                  <li key={it.id} style={{ cursor: 'pointer' }} onClick={() => onPick(it.id)}>
                    <span className="grow">
                      <b>{it.title || it.id}</b>
                      <span>{it.id} · {it.where || '–'} · {int(it.meters)} meters</span>
                    </span>
                    <Pill tone={ageTone(it)}>{int(it.age)}/{int(it.target)} d</Pill>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ) : <p className="dkm-empty">Nothing to review.</p>}
    </Card>
  );
}

function Areas({ areasF, items, projName }) {
  const rows = arr(areasF.areas).filter(Boolean).map((a, i) => {
    const here = items.filter((it) => it.area?.project === a.project && it.area?.state === a.state && it.area?.zone === a.zone);
    return { ...a, id: `${a.project}|${a.state}|${a.zone}|${i}`, open: here.length, meters: here.reduce((s, it) => s + (Number(it.meters) || 0), 0) };
  });
  // the owners (CIs) of each project, from the hindrances they own
  const ownersOf = (project) => [...new Set(items.filter((it) => it.area?.project === project && it.owner).map((it) => ownerName(it.owner)))].sort();
  return (
    <Card title="Areas & Owners" note={`${rows.length} zones`}>
      <Table
        initialSort={{ key: 'meters', dir: 'desc' }}
        columns={[
          { key: 'zone', label: 'Zone', render: (a) => <><b>{a.zone || '–'}</b><span className="sub">{a.circle}, {a.state}</span></> },
          { key: 'project', label: 'Project & Owners', render: (a) => <>{projName[a.project] || a.project || '–'}<span className="sub">{ownersOf(a.project).join(', ') || 'No owner'}</span></> },
          { key: 'subdivisions', label: 'Sub-divisions', render: (a) => arr(a.subdivisions).join(', ') || '–' },
          { key: 'open', label: 'Hindrances', num: true, render: (a) => (a.open ? <Pill tone="amber">{int(a.open)}</Pill> : <span className="dkm-muted">0</span>) },
          { key: 'meters', label: 'Meters blocked', num: true, render: (a) => int(a.meters) },
        ]}
        rows={rows}
        empty="No areas."
      />
    </Card>
  );
}
