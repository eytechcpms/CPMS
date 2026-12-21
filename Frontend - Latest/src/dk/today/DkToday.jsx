// Today, as Genus_dk draws it on /work (public/cc/nudge.js, public/cc/scoreboard.js, ui.js four,
// me.js): "Next for you", the period buttons (Today, WTD, MTD, QTD, YTD), the dark headline with the
// ring, the four figures (Plan, Actual, Current rate, Ask rate), the line under them, the three facts
// (Streak, Best ever, Closed today), To close today, and the markers behind one row.
//
// KEEP THIS IN STEP WITH GENUS_DK. The words, the order and the rules below are DK's; change them
// only when DK changes. The answers have the shape of DK's /api/cc/nudges and /api/cc/scoreboard.
import React, { useEffect, useState } from 'react';
import { ChevronRight, Flame, Trophy } from 'lucide-react';
import { api } from '../../services/api';
import './today.css';
import PeriodStepper from '../PeriodStepper';

// Figures come only from the database: the backend works them out of the real WFM installations of the person's
// own areas (GET /installations/today/scoreboard and /today/nudges, Backend app/management/installations/today.py).
// When that cannot be reached the page says so; it never shows sample figures.
function useLive(path) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    api.req('GET', path)
      .then((data) => live && setState({ data, error: null, loading: false }))
      .catch((e) => live && setState({ data: null, error: e?.message || 'the server did not answer', loading: false }));
    return () => { live = false; };
  }, [path]);
  return state;
}

// ---- formatters (ui.js count / rate, me.js dayWords)
const isNum = (v) => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
const count = (n, d = 0) => (isNum(n) ? Number(n).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) : '');
const rate = (n) => {
  if (!isNum(n)) return '';
  const r = Math.round(Number(n) * 10) / 10;
  return count(r, Number.isInteger(r) ? 0 : 1);
};
const num = (n) => count(n) || '0';
const dec = (n) => rate(n) || '0';
const ymd = (d) => /^(\d{4})-(\d{2})-(\d{2})$/.exec(d || '');
const dayWords = (d, short) => {
  const m = ymd(d);
  if (!m) return String(d || '');
  const opt = short
    ? { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' }
    : { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' };
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString('en-IN', opt);
};
const dateWords = (d) => {
  const m = ymd(d);
  return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }) : String(d || '');
};
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const pastOf = (d) => { const r = (d && d.reading) || {}; return !!(r.picked && r.through && r.latest && r.through < r.latest); };

// DK addresses, read as the pages of this app. One not listed here is shown without a link.
const DK_HREF = [
  [/^\/work/, 'home'],
  [/^\/hindrances/, 'dk_hindrances'],
  [/^\/command/, 'dk_overview'],
  [/^\/centre/, 'dk_centre'],
  [/^\/orgchart|^\/team/, 'dk_team'],
  [/^\/plan/, 'dk_month_plan'],
  [/^\/forward/, 'dk_next_week'],
  [/^\/league/, 'dk_league'],
  [/^\/scorecards/, 'dk_scorecards'],
  [/^\/campaigns|^\/quests/, 'dk_quests'],
  [/^\/queries/, 'dk_questions'],
  [/^\/mine/, 'dk_mine'],
  [/^\/mycard/, 'dk_mycard'],
  [/^\/profile/, 'dk_profile'],
];
const viewOf = (href) => {
  if (typeof href !== 'string' || !/^\/[a-z]/.test(href)) return null;
  const hit = DK_HREF.find(([re]) => re.test(href));
  return hit ? hit[1] : null;
};

// ---- small parts (ui.js pill / status, me.js list / more / facts)
const Sample = () => <span className="pill sample">Sample</span>;
const Status = ({ tone, children }) => <span className={`ui-status ${tone || ''}`}>{children}</span>;

function Rows({ rows, go }) {
  return (
    <div className="me-list">
      {rows.map((r, i) => {
        const view = r.view || viewOf(r.href);
        const inner = (
          <>
            {r.tone && <span className={`me-dot ${r.tone}`} />}
            <span className="me-row-m">
              <span className="me-row-t">{r.title}{r.sample ? <> <Sample /></> : null}</span>
              {r.sub && <span className="me-row-s">{r.sub}</span>}
            </span>
            {r.value != null && r.value !== '' && <span className="me-row-v">{r.value}</span>}
            {view && <ChevronRight className="me-row-c" aria-hidden="true" />}
          </>
        );
        return view
          ? <button key={r.key || i} type="button" className="me-row" title={r.hint} onClick={() => { r.before?.(); go(view); }}>{inner}</button>
          : <div key={r.key || i} className="me-row" title={r.hint}>{inner}</div>;
      })}
    </div>
  );
}

function More({ label, children }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="me-more">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span>{label}</span><ChevronRight aria-hidden="true" />
      </button>
      {open && <div className="me-more-b">{children}</div>}
    </div>
  );
}

// ---- the scoreboard (scoreboard.js)
const R = 34, ROUND = 2 * Math.PI * R;
function Ring({ pct, met, caption }) {
  const shown = pct == null ? 0 : Math.max(0, Math.min(100, Number(pct) || 0));
  return (
    <div className="sb-ring-w">
      <svg viewBox="0 0 80 80" className={`sb-ring${met ? ' met' : ''}`} role="img" aria-label={pct == null ? 'No plan to measure against' : `${Math.round(pct)} percent of the plan`}>
        <circle cx="40" cy="40" r={R} className="sb-ring-b" />
        <circle cx="40" cy="40" r={R} className="sb-ring-a" strokeDasharray={`${((ROUND * shown) / 100).toFixed(1)} ${ROUND.toFixed(1)}`} transform="rotate(-90 40 40)" />
        <text x="40" y="45" textAnchor="middle" className="sb-ring-t">{pct == null ? '' : `${Math.round(pct)}%`}</text>
      </svg>
      {caption && <span className="sb-ring-c">{caption}</span>}
    </div>
  );
}

function Hero({ kicker, sample, value, unit, status, detail, ring, aside }) {
  return (
    <div className={`me-hero sb-hero${aside ? ' has-aside' : ''}`}>
      <div className="sb-hero-main">
        {ring}
        <div className="sb-hero-t">
          <div className="me-hero-k">{kicker}{sample && <Sample />}</div>
          <div className="me-hero-v">{value == null || value === '' ? '0' : String(value)}{unit && <small>{unit}</small>}</div>
          {/* the status line under the number ("15,974 to go for the period plan...") is hidden on Today */}
          {detail && <div className="me-hero-d">{detail}</div>}
        </div>
      </div>
      {aside}
    </div>
  );
}

function heroToday(d, aside) {
  const y = d.day || {}, g = d.game, where = '', past = pastOf(d); // the project name is not shown on Today
  const kicker = `${where ? `${where} · ` : ''}${past ? dayWords(y.date, true) : `Today, ${dayWords(d.date, true)}`}`;
  const r = g && g.ring;
  const ring = r
    ? <Ring pct={r.pct} met={r.met} caption={r.of === 'today' ? `${past ? dayWords(r.date, true) : 'Today'}${r.basis === 'target' ? ' · of target' : r.basis === 'plan' ? ' · of plan' : ''}` : `Latest Day, ${dayWords(r.date, true)}`} />
    : <Ring pct={null} met={false} caption="No Plan Yet" />;
  if (y.reported && y.target != null) {
    return <Hero aside={aside} kicker={kicker} sample={y.sample} ring={ring} value={num(y.done)} unit={`of ${num(y.target)} installed ${past ? 'that day' : 'today'}`}
      status={past ? (y.met ? 'Target met that day.' : `${num(y.remaining)} short that day.`) : y.met ? 'Target met today. Every meter from here is ahead of plan.' : `${num(y.remaining)} to go today.`} />;
  }
  if (y.reported) {
    return <Hero aside={aside} kicker={kicker} sample={y.sample} ring={ring} value={num(y.done)} unit={past ? 'installed that day' : 'installed today'} status={past ? 'No plan was set for that day.' : 'No plan is set for today.'} />;
  }
  const L = y.latest;
  const said = L ? `Latest day reported, ${dayWords(L.d, true)}: ${num(L.done)}${L.plan != null ? ` of ${num(L.plan)}` : ''} installed.${L.plan != null ? (L.met ? ' Target met.' : ` ${num(L.gap)} short.`) : ''}` : null;
  const pick = y.target != null ? [y.target, past ? "was the day's plan" : 'to install today', past ? "The Day's Target" : "Today's Target"]
    : y.needed ? [y.needed, 'a working day', 'Ask Rate This Month']
      : y.planPerDay != null ? [y.planPerDay, 'is the plan for a day', 'The Current Daily Plan'] : null;
  return <Hero aside={aside} kicker={pick ? `${kicker} · ${pick[2]}` : kicker} sample={y.sample && !!(pick || L)} ring={ring}
    value={pick ? dec(pick[0]) : null} unit={pick ? pick[1] : null}
    status={past ? (!y.working ? 'That day is not a working day in the calendar.' : 'Nothing was reported for that day.') : !y.working ? 'Today is not a working day in the calendar.' : 'Nothing has been reported for today yet.'}
    detail={said} />;
}

function heroPeriod(d, aside) {
  const s = d.summary, where = ''; // the project name is not shown on Today
  const kicker = `${where ? `${where} · ` : ''}${s.label}`;
  if (s.plan == null && isNum(s.target)) {
    // No uploaded plan (as My KPIs shows it): measured against the target, and said so
    const tGap = s.target - (s.actual || 0);
    return <Hero aside={aside} kicker={kicker} sample={s.sample} ring={<Ring pct={s.targetPct ?? 0} met={tGap <= 0} caption="Of Target" />}
      value={num(s.actual || 0)} unit={`meters installed against target for the period (of ${num(s.target)})`}
      status={`No plan for ${s.label} yet. ` + (tGap > 0 ? `${num(tGap)} to go for the target.` : 'Target met.')}
      detail={`Vs target ${s.targetPct ?? 0}%.`} />;
  }
  if (s.plan == null) {
    return <Hero aside={aside} kicker={kicker} sample={s.sample && s.installs > 0} ring={<Ring pct={null} met={false} caption="No Plan Yet" />} value={num(s.installs)} unit="installed"
      status={s.installs ? 'No plan or target is set for this period, so there is nothing to measure against.' : 'No figures have been reported for this period yet.'} />;
  }
  // As My KPIs: the period plan (not pro-rated) and actual / plan; the plan to date is the pace, said under it.
  const tdGap = isNum(s.planToDate) ? s.planToDate - (s.actual || 0) : null;
  const pace = tdGap == null ? '' : tdGap > 0 ? ` ${num(tdGap)} behind the plan to date (${num(s.planToDate)}).` : ` On the plan to date (${num(s.planToDate)}).`;
  // Month / quarter / year: once the plan is met the ring follows the target (the next goal), as the Required Rate does;
  // Today and week stay on the plan.
  if (['month', 'quarter', 'year'].includes(d.period) && s.gap <= 0 && isNum(s.target) && s.target > 0) {
    const tLeft = s.target - (s.actual || 0);
    return <Hero aside={aside} kicker={kicker} sample={s.sample} ring={<Ring pct={s.targetPct ?? 0} met={tLeft <= 0} caption="Of Target" />}
      value={num(s.actual)} unit={`of ${num(s.target)} meters installed against target for the period`}
      status={`${s.gap < 0 ? `Plan ${num(s.plan)} met, ${num(-s.gap)} ahead.` : `Plan ${num(s.plan)} met.`} ${tLeft > 0 ? `${num(tLeft)} to go for the target.` : 'Target met.'}`}
      detail={`Target ${num(s.target)}; Plan ${num(s.plan)}; Achievement ${s.targetPct ?? 0}% of target`} />;
  }
  return <Hero aside={aside} kicker={kicker} sample={s.sample} ring={<Ring pct={s.pct} met={s.gap <= 0} caption="Of Plan" />}
    value={num(s.actual)} unit={`of ${num(s.plan)} meters installed against planned for the period`}
    status={(s.gap > 0 ? `${num(s.gap)} to go for the period plan.` : s.gap < 0 ? `Plan met, ${num(-s.gap)} ahead.` : 'Plan met.') + pace}
    detail={isNum(s.target) ? `Target ${num(s.target)}; Plan ${num(s.plan)}; Achievement ${s.targetPct ?? 0}% of target` : `Plan ${num(s.plan)}; Achievement ${s.pct ?? 0}% of plan`} />;
}

// ui.js fourItems: Plan, Actual, Current rate, Ask rate, in that order, under those words.
function fourItems(p, o) {
  const r = o.rates || p, of = o.rates && o.ratesNote ? `, ${o.ratesNote}` : '', unit = 'a working day';
  const hasPlan = isNum(p.plan), actual = hasPlan ? p.actual : p.installs;
  const gap = !hasPlan ? 'No plan to measure against' : !isNum(p.gap) ? '' : p.gap > 0 ? `${count(p.gap)} behind plan` : p.gap < 0 ? `${count(-p.gap)} ahead of plan` : 'On plan';
  const cur = r.current && isNum(r.current.perDay) ? r.current : null, ask = r.required && isNum(r.required.perDay) ? r.required : null;
  const days = (n) => `${count(n)} working ${Number(n) === 1 ? 'day' : 'days'}`;
  return [
    { key: 'plan', label: 'Plan', value: hasPlan ? count(p.plan) : 'No plan', detail: hasPlan ? o.planNote || 'To date' : '' },
    { key: 'actual', label: 'Actual', value: isNum(actual) ? count(actual) : '0', detail: gap },
    { key: 'current', label: 'Current Rate', value: cur ? rate(cur.perDay) : '0', detail: cur ? cap(`${unit}, over ${days(cur.days)}${of}`) : 'Nothing installed yet' },
    { key: 'ask', label: 'Ask Rate', value: ask ? rate(ask.perDay) : '0', detail: ask ? cap(`${unit}, ${days(ask.daysLeft)} left${of}`) : hasPlan ? `The period has ended${of}` : 'No plan to reach' },
  ];
}

// Plan and achievement cards as at the selected day, whatever tab is chosen: month plan, achieved till date,
// plan till date, today / week / quarter / financial-year plan and the AOP (the year's approved annual target).
function Snapshot({ d }) {
  const n = d.snapshot;
  if (!n) return null;
  const v = (x) => (isNum(x) ? count(x) : '—');
  const items = [
    { key: 'mplan', label: 'Overall Plan for the Month', value: v(n.monthPlan), detail: n.monthLabel },
    { key: 'achieved', label: 'Achieved Till Date', value: v(n.achieved), detail: n.achievedFrom && n.achievedTo ? `${dayWords(n.achievedFrom, true)} to ${dayWords(n.achievedTo, true)}` : '' },
    { key: 'ptd', label: 'Plan Till Date', value: v(n.planToDate), detail: isNum(n.planToDate) ? `${n.pctToDate ?? 0}% achieved` : 'No plan uploaded' },
    { key: 'dplan', label: 'Today Plan', value: v(n.dayPlan), detail: n.asOf ? dayWords(n.asOf, true) : '' },
    { key: 'wplan', label: 'Week Plan', value: v(n.weekPlan), detail: n.weekLabel },
    { key: 'qplan', label: 'Quarter Plan', value: v(n.quarterPlan), detail: n.quarterLabel },
    { key: 'yplan', label: 'Year Plan', value: v(n.yearPlan), detail: n.yearLabel },
    { key: 'aop', label: 'AOP Target', value: v(n.aop), detail: isNum(n.aop) ? `Annual target, ${n.yearLabel}` : 'No annual target set' },
  ];
  return (
    <div className="ui-four" role="group" aria-label="Plan and achievement summary">
      {items.map((f) => (
        <div key={f.key} className="ui-four-i" data-figure={f.key === 'achieved' ? 'actual' : f.key === 'aop' ? 'ask' : f.key === 'ptd' ? 'current' : 'plan'}>
          <span className="ui-four-l">{f.label}</span>
          <span className="ui-four-v">{f.value}</span>
          {f.detail && <span className="ui-four-d">{f.detail}</span>}
        </div>
      ))}
    </div>
  );
}
// The one row of cards on Today: Plan, Actual, Target, Current rate, Ask rate. The Target follows the filter: Day,
// WTD and MTD show the month's target, QTD the quarter's (three months added up), YTD the financial year's (twelve).
function Cards({ d }) {
  const s = d.summary, n = d.snapshot || {}, y = d.day || {};
  const today = d.period === 'today', monthBase = d.period === 'today' || d.period === 'week';
  const base = [...fourItems(today && s.plan == null && y.planPerDay != null ? { ...s, plan: y.planPerDay, actual: null, gap: null } : s, { planNote: today ? 'Today' : 'For the period' }).slice(0, 2)];
  if (today && !isNum(s.plan) && !isNum(y.planPerDay)) base[0] = { ...base[0], value: '—', detail: 'No plan uploaded' };
  const q = d.period === 'quarter', yr = d.period === 'year';
  const tgt = q ? n.quarterTarget : yr ? n.yearTarget : n.monthTarget;
  const done = q ? n.quarterAchieved : yr ? n.yearAchieved : n.achieved;
  const scope = q ? n.quarterLabel : yr ? n.yearLabel : n.monthLabel;
  const left = isNum(tgt) ? Math.max(tgt - (done || 0), 0) : null;
  const target = { key: 'target', label: 'Target', value: isNum(tgt) ? count(tgt) : 'No target',
    detail: isNum(tgt) ? `${scope}${q ? ' (3 months)' : yr ? ' (12 months)' : ''} · ${tgt ? Math.round(((done || 0) / tgt) * 1000) / 10 : 0}% achieved${left ? `, ${count(left)} left` : ', met'}` : 'No GEN_001 target set' };
  const r = monthBase ? { current: y.rates?.current, required: y.rates?.required } : s;
  const cur = r.current && isNum(r.current.perDay) ? r.current : null, ask = r.required && isNum(r.required.perDay) ? r.required : null;
  const days = (k) => `${count(k)} working ${Number(k) === 1 ? 'day' : 'days'}`;
  const of = monthBase ? ', this month' : '';
  void base; void target; // Plan, Actual and Target boxes are hidden on Today; only the two rates show
  const items = [
    { key: 'current', label: 'Current MI Rate', hint: 'Average meter installations completed per day so far in the selected period.', value: cur ? rate(cur.perDay) : '0', detail: cur ? cap(`a working day, over ${days(cur.days)}${of}`) : 'Nothing installed yet' },
    { key: 'ask', label: 'Required MI Rate', hint: 'Meter installations still needed to meet the target, divided by the days left in the selected period.', value: ask ? (ask.met ? 'Met' : rate(ask.perDay)) : '0', detail: ask ? cap(`a working day, ${days(ask.daysLeft)} left${of}`) : 'The period has ended' }];
  return (
    <div className="ui-four ui-five" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }} role="group" aria-label={`Current and required MI rate, ${s.label}`}>
      {items.map((f, i) => (
        <div key={f.key} className="ui-four-i" title={f.hint} data-figure={f.key === 'target' ? 'ask' : f.key}>
          <span className="ui-four-l">{f.label}{s.sample && i === 0 && <Sample />}</span>
          <span className="ui-four-v">{f.value}</span>
          {f.detail && <span className="ui-four-d">{f.detail}</span>}
        </div>
      ))}
    </div>
  );
}
function Four({ d }) {
  const s = d.summary, y = d.day || {}, today = d.period === 'today', past = pastOf(d);
  const waiting = today && s.plan == null && !y.reported && y.planPerDay != null;
  const p = waiting ? { ...s, plan: y.planPerDay, actual: null, gap: null } : s;
  const span = s.from && s.to ? (s.from === s.to ? dayWords(s.from, true) : `${dayWords(s.from, true)} to ${dayWords(s.to, true)}`) : '';
  const whole = s.from && s.end ? `${dayWords(s.from, true)} to ${dayWords(s.end, true)}` : span;
  const items = fourItems(p, today ? { planNote: waiting ? 'The plan for a day' : past ? 'That day' : 'Today' } : { planNote: whole ? `For the period: ${whole}` : 'For the period' }).slice(0, 2);
  if (!today) {
    // Plan = the period plan as My KPIs shows it (uploaded plan only); the plan to date (the pace) is secondary
    if (!isNum(s.plan)) items[0] = { ...items[0], value: '—', detail: `No plan for ${s.label} yet` };
    if (!isNum(s.plan) && isNum(s.target)) items[1].detail = `${s.targetPct ?? 0}% of target`;
    if (isNum(s.planToDate)) items[0].detail = [items[0].detail, `Plan to date ${count(s.planToDate)} (${s.pctToDate ?? 0}% done)`].join(' · ');
    if (isNum(s.plan)) items[1].detail = [`${s.pct ?? 0}% of plan`, s.gap > 0 ? `${count(s.gap)} to go` : s.gap < 0 ? `${count(-s.gap)} ahead of plan` : 'Plan met'].join(' · ');
    items.push({ key: 'target', label: 'Target', value: isNum(s.target) ? count(s.target) : 'No target',
      detail: isNum(s.target) ? `Vs target ${s.targetPct ?? 0}%` : 'No GEN_001 target for the period' });
  }
  if (today) {
    // the selected day: its own plan (uploaded plan over the month's working days) and its target, as My KPIs splits them
    if (!isNum(p.plan)) items[0] = { ...items[0], value: '—', detail: `No plan uploaded for ${new Date(`${y.date || s.from}T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })}` };
    items.push({ key: 'target', label: 'Target', value: isNum(y.targetPerDay) ? count(y.targetPerDay) : 'No target',
      detail: isNum(y.targetPerDay) ? `For the day${isNum(s.targetPct) ? ` · ${s.targetPct}% done` : ''}` : 'No GEN_001 target for the month' });
  }
  if (span && !waiting) items[1].detail = [items[1].detail, `Counted ${span}`].filter(Boolean).join(' · ');
  if (waiting) items[1].detail = past ? 'Nothing reported for that day' : 'Nothing reported for today yet';
  return (
    <div className={`ui-four${items.length === 2 ? ' ui-two' : items.length === 3 ? ' ui-three' : ''}`} role="group" aria-label={`Plan and actual${d.area?.name ? ` for ${d.area.name}` : ''}, ${s.label}`}>
      {items.map((f, i) => (
        <div key={f.key} className="ui-four-i" data-figure={f.key}>
          <span className="ui-four-l">{f.label}{s.sample && i === 0 && <Sample />}</span>
          <span className="ui-four-v">{f.value}</span>
          {f.detail && <span className="ui-four-d">{f.detail}</span>}
        </div>
      ))}
    </div>
  );
}

// Current rate and ask rate sit right under the filters in every period, each with the dates it is worked out over.
// Today and week show the month's rates; month, quarter and year show their own.
function Rates({ d }) {
  // Today and week read the MONTH's rates (the base level); month, quarter and year read their own period's
  const monthBase = d.period === 'today' || d.period === 'week';
  const s = { ...d.summary, ...(monthBase ? { current: d.day?.rates?.current, required: d.day?.rates?.required } : {}) };
  const cur = s.current && isNum(s.current.perDay) ? s.current : null, ask = s.required && isNum(s.required.perDay) ? s.required : null;
  const hasPlan = isNum(s.plan);
  const range = (a, b) => (a && b ? (a === b ? dayWords(a, true) : `${dayWords(a, true)} to ${dayWords(b, true)}`) : '');
  const days = (n) => `${count(n)} working ${Number(n) === 1 ? 'day' : 'days'}`;
  // The rates are those of the month (Today, WTD, MTD), the quarter (QTD) or the year (YTD)
  const unitName = d.period === 'quarter' ? 'Quarter' : d.period === 'year' ? 'Year' : 'Month';
  const items = [
    { key: 'current', label: `Current Rate for ${unitName}`, value: cur ? rate(cur.perDay) : '0',
      detail: cur ? cap(`a working day, over ${days(cur.days)}${monthBase ? ', this month' : ''}`) : 'Nothing installed yet',
      span: cur ? `Counted ${range(cur.from, cur.to)}` : '' },
    // basis: the plan; the target when there is no plan or the plan is already met; "met" = nothing more is needed
    { key: 'ask', label: `Required Rate for ${unitName}`,
      value: ask ? (ask.met ? (ask.basis === 'target' ? 'Target met' : 'Plan met') : rate(ask.perDay)) : '0',
      detail: ask ? (ask.met
        ? cap(`${ask.basis === 'target' ? 'target' : 'plan'} ${count(ask.periodPlan)} reached${ask.basis === 'plan' && ask.targetMet ? ', target reached too' : ''}; ${days(ask.daysLeft)} left${monthBase ? ' this month' : ''}`)
        : cap(`a working day, ${days(ask.daysLeft)} left${monthBase ? ' this month' : ''}, ${ask.basis === 'target'
          ? `to reach the target${ask.reason === 'plan-met' ? ' (plan met)' : ' (no plan yet)'}` : 'to reach the plan'} of ${count(ask.periodPlan)}`))
        : hasPlan || monthBase ? 'The period has ended' : 'No plan or target to reach',
      span: ask ? `${ask.met ? 'Days left' : 'Needed'} ${range(ask.from, ask.to)}` : '' },
  ];
  return (
    <div className="ui-four ui-two" role="group" aria-label={`Current rate and required rate, ${s.label}`}>
      {items.map((f) => (
        <div key={f.key} className="ui-four-i" data-figure={f.key}>
          <span className="ui-four-l">{f.label}</span>
          <span className="ui-four-v">{f.value}</span>
          {f.detail && <span className="ui-four-d">{f.detail}</span>}
          {f.span && <span className="ui-four-d">{f.span}</span>}
        </div>
      ))}
    </div>
  );
}

function underFour(d) {
  const s = d.summary;
  const good = s.good == null ? '' : `Good meters: ${num(s.good)}.`;
  const range = s.from && s.to && s.from !== s.to ? `${dayWords(s.from, true)} to ${dayWords(s.to, true)}.` : '';
  const upTo = d.asOf ? `Figures up to ${dayWords(d.asOf)}.` : '';
  const from = d.planFrom === 'targets' ? 'The plan is your GEN_001 plan as My KPIs shows it (the uploaded installation plan, else your target).' : d.planFrom === 'rollup' ? 'The plan is the sum of the plans of the people under you.' : d.planFrom === 'data' ? 'The plan is the one carried in the daily figures.' : '';
  const told = pastOf(d) ? "What must be closed today is today's." : '';
  return [good, range, upTo, from, told, 'Counts only.'].filter(Boolean).join(' ');
}

// The colour and icon of each fact card (styles in today.css).
const FACT_LOOK = { Streak: ['accent', Flame], 'Best Ever': ['warn', Trophy] };

const holderOf = (rec) => (rec.own ? 'yours' : rec.name ? [rec.name, rec.holder === 'Vacant' ? 'vacant' : rec.holder ? `held by ${rec.holder}` : ''].filter(Boolean).join(', ') : 'another seat');

function Facts({ d }) {
  const g = d.game, out = [];
  if (g) {
    const n = g.streak?.days || 0, p = g.streak?.paused || 0, held = p ? `, ${num(p)} paused by a hindrance` : '';
    out.push({ label: 'Streak', title: 'Plan achieved for consecutive days', hint: 'Number of days in a row when MI target was met.', value: num(n), detail: n ? `working ${n === 1 ? 'day' : 'days'} on target${held}` : "Meet the day's plan to start one" });
    const be = g.bestEver || {}, self = be.self && be.self.day, across = be.across && be.across.day;
    const acrossSaid = across ? `Best ever across: ${num(across.value)}, ${holderOf(across)}.` : '';
    out.push({ label: 'Best Ever', title: 'Best Ever Achievement', hint: 'Highest meter installation achieved on', value: self ? num(self.value) : null, detail: self ? [`(met on ${dateWords(self.date).replace(/ /g, '-')})`, acrossSaid].filter(Boolean).join(' ') : acrossSaid || 'Appears with the first figures' });
  }
  return (
    <div className="me-facts">
      {out.map((f) => {
        const [tone, Icon] = FACT_LOOK[f.label] || [];
        return (
        <div key={f.label} className="me-fact" data-tone={tone} title={f.hint}>
          <span className="me-fact-l">{Icon && <Icon aria-hidden="true" />}{f.title || f.label}</span>
          <span className="me-fact-v">{f.value == null ? '0' : f.value}</span>
          {f.detail && <span className="me-fact-d">{f.detail}</span>}
        </div>
        );
      })}
    </div>
  );
}

// Plain wording for the lines of To Close Today, with a hover that says what each one is
const CLOSE_TITLE = { tasks: 'Tasks due today', checkins: 'Check-ins' };
const CLOSE_HINT = { checkins: 'Schedule meetings to discuss performance, progress and other work-related matters.' };
function Closing({ d, go, after }) {
  const c = d.toClose || { items: [] };
  const [open, setOpen] = useState(true);
  return (
    <section className="sb-close" aria-label="To Close Today">
      <div className="me-h">
        <h2><button type="button" className="sb-fold" aria-expanded={open} onClick={() => setOpen(!open)}>To Close Today <ChevronRight aria-hidden="true" /></button></h2>
      </div>
      {open && (!c.total ? (
        <div className="ui-empty">Lines appear here when a task, an action, a hindrance, a question or the daily closing update is due from you today. Nothing is due now.</div>
      ) : (
        <>
          <span className={`me-bar${c.allClosed ? ' good' : ''}`}><i style={{ width: `${Math.max(0, Math.min(100, (c.closed / c.total) * 100))}%` }} /></span>
          <Rows go={go} rows={(c.items || []).map((i) => ({
            key: i.id, title: CLOSE_TITLE[i.id] || i.label, hint: CLOSE_HINT[i.id], sub: i.text, sample: i.sample, href: i.href, view: i.view,
            // open the Action Tracker on exactly what this line counts: my tasks, due today or overdue, not closed
            before: i.id === 'tasks' ? () => { try { sessionStorage.setItem('cpms.actionPreset', JSON.stringify({ scope: 'accountable', due: 'today' })); } catch { /* ignore */ } } : undefined,
            tone: i.state === 'closed' ? 'good' : i.overdue ? 'bad' : 'warn',
            value: i.id === 'checkin' ? (i.open ? 'Not Yet' : 'Given') : i.open ? num(i.open) : 'Closed',
          }))} />
        </>
      ))}
      {after}
    </section>
  );
}

const PERIODS = [
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Week', title: 'Week to date' },
  { id: 'month', label: 'MTD', title: 'Month to date' },
  { id: 'quarter', label: 'QTD', title: 'Quarter to date' },
  { id: 'year', label: 'YTD', title: 'Year to date' },
];

const todayIso = () => {
  const n = new Date();
  return new Date(n.getTime() - n.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

// The filters at the top of the page: the period, and the day the figures are read up to (blank = latest).
// The period stepper (../PeriodStepper.jsx) picks the week, month, quarter or year: weeks from the Week calendar
// master; a past period is read to its last day. Start / End dates stay under "Custom range".
function Filters({ period, setPeriod, from, setFrom, on, setOn, d }) {
  return (
    <div className="sb-top sb-filters" role="group" aria-label="Scoreboard filters">
      <div className="me-seg" role="group" aria-label="Period">
        {PERIODS.map((p) => (
          <button key={p.id} type="button" aria-pressed={p.id === period} title={p.title} onClick={() => { setPeriod(p.id); setFrom(''); setOn(''); }}>
            {p.id === 'today' && pastOf(d) ? 'Day' : p.label}
          </button>
        ))}
      </div>
      {/* the period stepper is primary: ‹ December 2026 ›, ‹ Week 2 ›, ‹ Q3 FY 2026-27 ›, ‹ FY 2026-27 › */}
      <PeriodStepper kind={period} value={from ? '' : on} onChange={(v) => { setFrom(''); setOn(v); }} />
    </div>
  );
}

// The API reads one day ("on"): End Date is sent as it. Start Date is sent as "from" for APIs that take a range;
// the scoreboard period (day, week, month, quarter, year) still starts where the calendar starts it.
function Board({ go, period, from, on, onData, cardsExtra, closeExtra }) {
  const { data: d, error, loading } = useLive(`/installations/today/scoreboard?period=${period}${on ? `&on=${on}` : ''}${from ? `&from=${from}` : ''}`);
  useEffect(() => { onData(d); }, [d, onData]);
  const has = d && d.basis !== 'none' && d.summary;
  const marks = ((d?.game?.markers) || []).filter((m) => m.earned);
  return (
    <section className="sb" aria-label="Scoreboard">
      <div className="sb-body" aria-live="polite">
        {error && <div className="ui-empty"><b>The Scoreboard Did Not Load</b>{error}</div>}
        {!d && loading && <div className="ui-empty">Loading the scoreboard…</div>}
        {d && (
          <>
            {has && (period === 'today' ? heroToday(d, null) : heroPeriod(d, null))}
            {has && <Cards d={d} />}
            {/* the note under the figures (good meters, plan source) is hidden on Today */}
            {/* "All closed for the day" and the other marker pills are hidden on Today */}
            {false && has && marks.length > 0 && (
              <div className="sb-marks" aria-label="Markers earned">{marks.map((m) => <span key={m.id} className="pill green">{m.label}</span>)}</div>
            )}
            {d.message && !has && <div className="ui-empty"><b>No Figures to Show</b>{d.message}</div>}
            <Facts d={d} />
            {cardsExtra}
            <Closing d={d} go={go} after={closeExtra} />
            {has && (
              <More label="Markers and How They Are Earned">
                <Rows go={go} rows={(d.game?.markers || []).map((m) => ({ key: m.id, title: m.label, sub: m.earned ? 'Earned. It is worked out afresh each day.' : m.hint, tone: m.earned ? 'good' : null, value: m.earned ? 'Earned' : 'Not Yet' }))} />
              </More>
            )}
          </>
        )}
      </div>
    </section>
  );
}

/** DK's Today: the filters on top, then the scoreboard with "Next for You" inside its blue panel.
 * `onNavigate(view)` opens a page of this app. */
export default function DkToday({ onNavigate, cardsExtra, closeExtra }) {
  const go = (view) => onNavigate && onNavigate(view);
  const [period, setPeriod] = useState('month'); // lands on MTD; the user's choice is kept while the page is open
  const [from, setFrom] = useState(''); // Start Date
  const [on, setOn] = useState(''); // End Date; '' = the newest figures
  const [d, setD] = useState(null);
  // tell the rest of the Today page which date the figures are up to (the "Due this week" tile follows it)
  useEffect(() => {
    window.dispatchEvent(new CustomEvent('dk-period', { detail: { asOf: d?.asOf || '', period: d?.period || period } }));
  }, [d?.asOf, d?.period, period]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="dk-today">
      <Filters period={period} setPeriod={setPeriod} from={from} setFrom={setFrom} on={on} setOn={setOn} d={d} />
      <Board go={go} period={period} from={from} on={on} onData={setD} cardsExtra={cardsExtra} closeExtra={closeExtra} />
    </div>
  );
}
