import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CalendarDays, Settings2, History, Info, Pencil, RotateCcw, Save, Plus, Trash2, ChevronLeft, ChevronRight, Wand2,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts, fmtDate, fmtDateTime } from '../kpilib/common';
import Select from '../ui/Select';
import { DataTable, Column } from '../ui/DataTable';

/**
 * Week Calendar (Setup): how the company splits every month into reporting weeks.
 * A company rule builds each month's weeks; an administrator can set any month's weeks by hand.
 * Everyone can read it; changing it needs the Edit tick on Week Calendar in Module Access Master.
 */
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (s, n) => { const d = new Date(`${s}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const span = (a, b) => Math.round((new Date(`${b}T00:00:00Z`) - new Date(`${a}T00:00:00Z`)) / 864e5) + 1;
const short = (s) => new Date(`${s}T00:00:00`).toLocaleDateString('en-GB', { day: '2-digit', month: 'short' });
const weekday = (s) => new Date(`${s}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short' });

export default function WeekCalendar() {
  const [year, setYear] = useState(new Date().getFullYear());
  const [data, setData] = useState(null);
  const [tab, setTab] = useState('calendar');
  const [editing, setEditing] = useState(null); // month object
  const [toast, toasts] = useToasts();
  const load = useCallback(() => api.req('GET', `/week-calendar?year=${year}`).then(setData)
    .catch((e) => toast('error', 'Could not load the week calendar', e.message)), [year, toast]);
  useEffect(() => { load(); }, [load]);

  const TABS = [['calendar', 'Calendar', CalendarDays], ...(data?.can_manage ? [['rule', 'Company Rule', Settings2]] : []), ['audit', 'History', History]];
  return (
    <div className="p-4 sm:p-6 space-y-4">
      {data && (
        <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
          <Info className="w-4 h-4 shrink-0 mt-px" />
          <span><b>Company rule:</b> {data.rule_text} A month you set by hand keeps its own weeks until you reset it.
            {data.this_week && <> Today is in <b>{data.this_week.label}</b> of {data.months.find((m) => m.month === data.this_week.month)?.label || data.this_week.month} ({short(data.this_week.start)} – {short(data.this_week.end)}).</>}</span>
        </div>
      )}
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto" role="tablist">
        {TABS.map(([k, l, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`px-4 py-2.5 text-sm font-bold border-b-2 -mb-px flex items-center gap-2 whitespace-nowrap ${tab === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" />{l}
          </button>
        ))}
      </div>
      {!data ? <div className="p-10 text-center text-sm text-slate-500">Loading week calendar…</div> : (
        <>
          {tab === 'calendar' && <YearTab data={data} year={year} setYear={setYear} onEdit={setEditing} />}
          {tab === 'rule' && data.can_manage && <RuleTab data={data} toast={toast} onSaved={load} />}
          {tab === 'audit' && <AuditTab />}
        </>
      )}
      {editing && <MonthEditor month={editing} rule={data.rule} onClose={() => setEditing(null)} toast={toast}
                               onSaved={() => { setEditing(null); load(); }} />}
      {toasts}
    </div>
  );
}

/* ---------------------------------------------------------------- year view */
function YearTab({ data, year, setYear, onEdit }) {
  const custom = data.months.filter((m) => m.source === 'custom').length;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center rounded-lg border border-slate-300 bg-white">
          <button onClick={() => setYear(year - 1)} aria-label="Previous year" className="p-2 hover:bg-slate-50 rounded-l-lg"><ChevronLeft className="w-4 h-4" /></button>
          <span className="px-3 text-sm font-bold text-[#0d2a44] tabular-nums">{year}</span>
          <button onClick={() => setYear(year + 1)} aria-label="Next year" className="p-2 hover:bg-slate-50 rounded-r-lg"><ChevronRight className="w-4 h-4" /></button>
        </div>
        <p className="text-xs text-slate-500">{custom ? `${custom} month(s) set by hand · ` : ''}{12 - custom} month(s) follow the company rule</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {data.months.map((m) => {
          const current = data.this_week?.month === m.month;
          return (
            <section key={m.month} className={`rounded-xl border bg-white ${current ? 'border-[#f26522] ring-1 ring-[#f26522]/30' : 'border-slate-200'}`}>
              <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-slate-100">
                <div className="min-w-0">
                  <h3 className="text-sm font-bold text-[#0d2a44]">{m.label}</h3>
                  <p className="text-[11px] text-slate-500">{m.weeks.length} weeks · {m.days} days · {m.working_days} working days</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className={`text-[10px] font-bold rounded-full border px-2 py-0.5 ${m.source === 'custom' ? 'bg-violet-50 text-violet-700 border-violet-200' : 'bg-slate-50 text-slate-600 border-slate-200'}`}
                        title={m.source === 'custom' ? `Set by ${m.updated_by || 'an administrator'}` : 'Built by the company rule'}>
                    {m.source === 'custom' ? 'Set by Hand' : 'Rule'}
                  </span>
                  {data.can_manage && <Btn small icon={Pencil} onClick={() => onEdit(m)}>Edit</Btn>}
                </div>
              </div>
              <DataTable value={m.weeks} dataKey="week_no" label="weeks" tableClassName="w-full text-xs"
                         rowClassName={(w) => (current && data.this_week?.week_no === w.week_no ? 'bg-orange-50/60' : '')}>
                <Column header="Week" sortable sortField="week_no" headerClassName="px-4 py-1.5 text-left font-bold" bodyClassName="px-4 py-1.5 font-semibold text-[#0d2a44] whitespace-nowrap"
                        body={(w) => <>{w.label}{current && data.this_week?.week_no === w.week_no && <span className="ml-1.5 text-[9px] font-bold text-[#f26522]">Now</span>}</>} />
                <Column header="Dates" sortable sortField="start" headerClassName="px-2 py-1.5 text-left font-bold" bodyClassName="px-2 py-1.5 whitespace-nowrap text-slate-700"
                        body={(w) => <>{short(w.start)} – {short(w.end)} <span className="text-slate-400">({weekday(w.start)}–{weekday(w.end)})</span></>} />
                <Column header="Days" field="days" sortable alignHeader="right" headerClassName="px-2 py-1.5 text-right font-bold" bodyClassName="px-2 py-1.5 text-right tabular-nums text-slate-600" />
                <Column header="Counted" field="working_days" sortable alignHeader="right" headerClassName="px-4 py-1.5 text-right font-bold" bodyClassName="px-4 py-1.5 text-right tabular-nums font-bold text-slate-800" />
              </DataTable>
            </section>
          );
        })}
      </div>
      <p className="text-[11px] text-slate-400">Counted = working days in the week (calendar days minus the weekly off days, or the number set by hand).</p>
    </div>
  );
}

/* ---------------------------------------------------------------- company rule */
function RuleTab({ data, toast, onSaved }) {
  const [f, setF] = useState(() => ({ ...data.rule }));
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState({});
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const preview = useMemo(() => previewWeeks(data.today.slice(0, 7), f), [f, data.today]);
  const dirty = JSON.stringify(['week_start', 'block_days', 'short_week', 'min_days', 'weekly_off'].map((k) => f[k]))
    !== JSON.stringify(['week_start', 'block_days', 'short_week', 'min_days', 'weekly_off'].map((k) => data.rule[k]));
  const save = async () => {
    setBusy(true); setErrs({});
    try {
      await api.req('PUT', '/week-calendar/rule', { week_start: f.week_start, block_days: Number(f.block_days), short_week: f.short_week, min_days: Number(f.min_days), weekly_off: f.weekly_off });
      toast('success', 'Company week rule saved', 'Every month without its own weeks now follows it.');
      onSaved();
    } catch (e) {
      setErrs(Object.fromEntries((e?.errors || []).map((x) => [x.field, x.message])));
      toast('error', 'Could not save the rule', e.message);
    } finally { setBusy(false); }
  };
  const toggleOff = (d) => set('weekly_off', f.weekly_off.includes(d) ? f.weekly_off.filter((x) => x !== d) : [...f.weekly_off, d]);
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Card title="How Weeks Are Counted" icon={Settings2}
            actions={<Btn kind="primary" icon={Save} busy={busy} disabled={!dirty} onClick={save}>Save Rule</Btn>}>
        <div className="space-y-4">
          <Field label="A Week Starts On" error={errs.week_start}
                 hint={f.week_start === 'DAY1' ? 'Fixed blocks from the 1st: 1–7, 8–14, 15–21, 22–28 …' : 'Every week begins on this weekday; the days before the first one form week 1.'}>
            <Select className={inputCls(errs.week_start)} value={f.week_start} onChange={(e) => set('week_start', e.target.value)}>
              <option value="DAY1">The 1st of the month (fixed blocks)</option>
              {data.weekdays.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
            </Select>
          </Field>
          {f.week_start === 'DAY1' && (
            <Field label="Days in Each Block" error={errs.block_days} hint="Usually 7.">
              <input type="number" min={5} max={10} className={inputCls(errs.block_days)} value={f.block_days} onChange={(e) => set('block_days', e.target.value)} />
            </Field>
          )}
          <Field label="A Short Week at the Start or End of the Month" error={errs.short_week}>
            <Select className={inputCls(errs.short_week)} value={f.short_week} onChange={(e) => set('short_week', e.target.value)}>
              <option value="MERGE">Joins the next / previous week</option>
              <option value="KEEP">Stays a week of its own</option>
            </Select>
          </Field>
          {f.short_week === 'MERGE' && (
            <Field label="A Week Is Short When It Has Fewer Than (Days)" error={errs.min_days} hint="E.g. 4: with blocks from the 1st, 29–31 joins 22–28, so every month has 4 weeks.">
              <input type="number" min={1} max={7} className={inputCls(errs.min_days)} value={f.min_days} onChange={(e) => set('min_days', e.target.value)} />
            </Field>
          )}
          <Field label="Weekly Off (Not Counted as Working Days)" error={errs.weekly_off}>
            <div className="flex flex-wrap gap-1.5">
              {data.weekdays.map((d) => {
                const on = f.weekly_off.includes(d.id);
                return (
                  <button key={d.id} type="button" aria-pressed={on} onClick={() => toggleOff(d.id)}
                          className={`px-3 py-1.5 rounded-md border text-xs font-bold ${on ? 'bg-[#0b3558] border-[#0b3558] text-white' : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-50'}`}>
                    {d.label.slice(0, 3)}
                  </button>
                );
              })}
            </div>
          </Field>
          {data.rule.updated_by && <p className="text-[11px] text-slate-400">Last changed by {data.rule.updated_by} · {fmtDateTime(data.rule.updated_at)}</p>}
        </div>
      </Card>
      <Card title={`Preview · ${preview.label}`} icon={Wand2}>
        <p className="text-xs text-slate-500 mb-2">How this month looks with the rule on the left (months set by hand keep their own weeks).</p>
        <DataTable value={preview.weeks} dataKey="week_no" label="weeks" tableClassName="w-full text-sm">
          <Column header="Week" sortable sortField="week_no" headerClassName="py-1.5 text-left font-bold" bodyClassName="py-1.5 font-semibold text-[#0d2a44]" body={(w) => `Week ${w.week_no}`} />
          <Column header="Dates" sortable sortField="start" headerClassName="py-1.5 text-left font-bold" bodyClassName="py-1.5 text-slate-700"
                  body={(w) => <>{short(w.start)} – {short(w.end)} <span className="text-slate-400 text-xs">({weekday(w.start)}–{weekday(w.end)})</span></>} />
          <Column header="Days" field="days" sortable alignHeader="right" headerClassName="py-1.5 text-right font-bold" bodyClassName="py-1.5 text-right tabular-nums" />
          <Column header="Counted" field="working_days" sortable alignHeader="right" headerClassName="py-1.5 text-right font-bold" bodyClassName="py-1.5 text-right tabular-nums font-bold" />
        </DataTable>
        <p className="text-xs text-slate-500 mt-2">{preview.weeks.length} weeks · {preview.weeks.reduce((a, w) => a + w.working_days, 0)} working days</p>
      </Card>
    </div>
  );
}

/** Same rule as the server (app/management/week_calendar/service.py build_weeks), for the live preview. */
const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
const dow = (s) => (new Date(`${s}T00:00:00Z`).getUTCDay() + 6) % 7; // Monday = 0
function countWorking(a, b, offs) {
  const off = new Set(offs.map((o) => DAYS.indexOf(o)));
  let n = 0;
  for (let s = a; s <= b; s = addDays(s, 1)) if (!off.has(dow(s))) n += 1;
  return n;
}
function previewWeeks(ym, r) {
  const [y, m] = ym.split('-').map(Number);
  const first = `${ym}-01`;
  const last = iso(new Date(Date.UTC(y, m, 0)));
  let chunks = [];
  if (r.week_start === 'DAY1') {
    const size = Math.max(1, Number(r.block_days) || 7);
    for (let s = first; s <= last;) { const e = [addDays(s, size - 1), last].sort()[0]; chunks.push([s, e]); s = addDays(e, 1); }
  } else {
    const wd = DAYS.indexOf(r.week_start);
    for (let s = first; s <= last;) {
      const toNext = ((wd - dow(s) - 1 + 7) % 7) + 1;
      const e = [addDays(s, toNext - 1), last].sort()[0];
      chunks.push([s, e]); s = addDays(e, 1);
    }
  }
  if (r.short_week === 'MERGE') {
    const need = Math.max(1, Number(r.min_days) || 1);
    while (chunks.length > 1 && span(...chunks[0]) < need) { chunks[1][0] = chunks[0][0]; chunks = chunks.slice(1); }
    while (chunks.length > 1 && span(...chunks[chunks.length - 1]) < need) { chunks[chunks.length - 2][1] = chunks[chunks.length - 1][1]; chunks = chunks.slice(0, -1); }
  }
  return {
    label: new Date(`${first}T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }),
    weeks: chunks.map(([s, e], i) => ({ week_no: i + 1, start: s, end: e, days: span(s, e), working_days: countWorking(s, e, r.weekly_off || []) })),
  };
}

/* ---------------------------------------------------------------- one month by hand */
function MonthEditor({ month, rule, onClose, onSaved, toast }) {
  const [weeks, setWeeks] = useState(() => month.weeks.map((w) => ({ end: w.end, working_days: w.working_days, label: w.label === `Week ${w.week_no}` ? '' : w.label, auto: month.source === 'rule' })));
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState([]);
  const first = `${month.month}-01`;
  const lastDay = month.weeks[month.weeks.length - 1].end;
  // Each week starts the day after the previous one ends, so only the end dates are edited.
  const rows = weeks.map((w, i) => {
    const start = i === 0 ? first : addDays(weeks[i - 1].end, 1);
    const days = w.end >= start ? span(start, w.end) : 0;
    return { ...w, idx: i, start, days, counted: w.auto ? countWorking(start, w.end >= start ? w.end : start, rule.weekly_off || []) : w.working_days };
  });
  const setRow = (i, patch) => setWeeks((ws) => ws.map((w, j) => (j === i ? { ...w, ...patch } : w)));
  const problems = [];
  rows.forEach((r, i) => { if (r.end < r.start) problems.push(`Week ${i + 1} ends before it starts.`); });
  if (rows.length && rows[rows.length - 1].end !== lastDay) problems.push(`The last week must end on ${short(lastDay)}.`);
  const add = () => setWeeks((ws) => {
    if (ws.length >= 6) return ws;
    const prev = ws[ws.length - 1];
    const prevStart = ws.length > 1 ? addDays(ws[ws.length - 2].end, 1) : first;
    const mid = addDays(prevStart, Math.max(0, Math.floor(span(prevStart, prev.end) / 2) - 1));
    return [...ws.slice(0, -1), { ...prev, end: mid, auto: true }, { end: lastDay, working_days: 0, label: '', auto: true }];
  });
  const remove = (i) => setWeeks((ws) => {
    if (ws.length <= 1) return ws;
    const next = ws.filter((_, j) => j !== i);
    if (i === ws.length - 1) next[next.length - 1] = { ...next[next.length - 1], end: lastDay };
    return next;
  });
  const save = async () => {
    setBusy(true); setErrors([]);
    try {
      await api.req('PUT', `/week-calendar/months/${month.month}`, { weeks: rows.map((r) => ({ start: r.start, end: r.end, working_days: r.counted === '' ? null : Number(r.counted), label: r.label || null })) });
      toast('success', `${month.label} saved`, `${rows.length} weeks set by hand.`);
      onSaved();
    } catch (e) {
      setErrors((e?.errors || []).map((x) => x.message).filter(Boolean));
      toast('error', 'Could not save the weeks', e.message);
    } finally { setBusy(false); }
  };
  const reset = async () => {
    setBusy(true);
    try {
      await api.req('DELETE', `/week-calendar/months/${month.month}`);
      toast('success', `${month.label} follows the company rule again`);
      onSaved();
    } catch (e) { toast('error', 'Could not reset the month', e.message); } finally { setBusy(false); }
  };
  const useRule = () => setWeeks(month.by_rule.map((w) => ({ end: w.end, working_days: w.working_days, label: '', auto: true })));
  return (
    <Modal wide title={`Weeks of ${month.label}`} onClose={onClose}
           footer={<>
             {month.source === 'custom' && <Btn icon={RotateCcw} onClick={reset} busy={busy}>Back to Company Rule</Btn>}
             <Btn onClick={onClose}>Cancel</Btn>
             <Btn kind="primary" icon={Save} onClick={save} busy={busy} disabled={problems.length > 0}>Save Weeks</Btn>
           </>}>
      <p className="text-xs text-slate-500 mb-3">Set where each week ends; the next week starts the day after. Weeks cover the whole month with no gaps or overlaps. Leave <b>Counted days</b> on Auto to count calendar days minus the weekly off days, or type the number to count.</p>
      <div className="overflow-x-auto">
        {/* r.idx is the week's position in `weeks` (the row may be shown in another order when sorted). */}
        <DataTable value={rows} dataKey="idx" pageSize={0} tableClassName="w-full text-sm min-w-[620px]">
          <Column header="Week" sortable sortField="idx" headerClassName="px-2 py-2 text-left" bodyClassName="px-2 py-2 font-bold text-[#0d2a44] whitespace-nowrap"
                  body={(r) => `Week ${r.idx + 1}`} />
          <Column header="Starts" field="start" sortable headerClassName="px-2 py-2 text-left" bodyClassName="px-2 py-2 whitespace-nowrap text-slate-700"
                  body={(r) => <>{short(r.start)} <span className="text-slate-400 text-xs">{weekday(r.start)}</span></>} />
          <Column header="Ends" field="end" sortable headerClassName="px-2 py-2 text-left" bodyClassName="px-2 py-2"
                  body={(r) => (
                    <input type="date" aria-label={`Week ${r.idx + 1} ends`} className={inputCls(r.end < r.start)} min={r.start} max={lastDay}
                           value={r.end} disabled={r.idx === rows.length - 1} onChange={(e) => setRow(r.idx, { end: e.target.value })} />
                  )} />
          <Column header="Days" field="days" sortable alignHeader="right" headerClassName="px-2 py-2 text-right" bodyClassName="px-2 py-2 text-right tabular-nums" />
          <Column header="Counted Days" field="counted" sortable headerClassName="px-2 py-2 text-left" bodyClassName="px-2 py-2"
                  body={(r) => (
                    <div className="flex items-center gap-1.5">
                      <input type="number" min={0} max={r.days} aria-label={`Week ${r.idx + 1} counted days`} className={`${inputCls(false, r.auto)} w-20`}
                             value={r.counted} disabled={r.auto} onChange={(e) => setRow(r.idx, { working_days: e.target.value === '' ? '' : Number(e.target.value) })} />
                      <label className="flex items-center gap-1 text-[11px] text-slate-500 whitespace-nowrap">
                        <input type="checkbox" checked={r.auto} onChange={(e) => setRow(r.idx, { auto: e.target.checked, working_days: r.counted })} />Auto
                      </label>
                    </div>
                  )} />
          <Column header="Name (Optional)" field="label" sortable headerClassName="px-2 py-2 text-left" bodyClassName="px-2 py-2"
                  body={(r) => <input className={inputCls(false)} value={r.label} maxLength={60} placeholder={`Week ${r.idx + 1}`} onChange={(e) => setRow(r.idx, { label: e.target.value })} />} />
          <Column headerClassName="px-2 py-2" bodyClassName="px-2 py-2 text-right"
                  body={(r) => (
                    <button type="button" onClick={() => remove(r.idx)} disabled={rows.length <= 1} aria-label={`Remove week ${r.idx + 1}`}
                            className="p-1.5 rounded hover:bg-rose-50 text-rose-600 disabled:opacity-30"><Trash2 className="w-4 h-4" /></button>
                  )} />
        </DataTable>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 mt-3">
        <div className="flex flex-wrap gap-2">
          <Btn small icon={Plus} onClick={add} disabled={rows.length >= 6}>Split Last Week</Btn>
          <Btn small icon={Wand2} onClick={useRule}>Start from Company Rule</Btn>
        </div>
        <p className="text-xs text-slate-500">{rows.length} weeks · {rows.reduce((a, r) => a + r.days, 0)} days · {rows.reduce((a, r) => a + (Number(r.counted) || 0), 0)} counted</p>
      </div>
      {[...problems, ...errors].length > 0 && (
        <ul className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700 list-disc pl-6" role="alert">
          {[...new Set([...problems, ...errors])].map((p) => <li key={p}>{p}</li>)}
        </ul>
      )}
    </Modal>
  );
}

/* ---------------------------------------------------------------- history */
function AuditTab() {
  const [rows, setRows] = useState(null);
  useEffect(() => { api.req('GET', '/week-calendar/audit').then(setRows).catch(() => setRows([])); }, []);
  const LABEL = { RULE: 'Changed the company rule', MONTH_SET: 'Set the weeks of', MONTH_RESET: 'Reset to the company rule:' };
  return (
    <Card title="Changes" icon={History}>
      {!rows ? <p className="text-sm text-slate-500">Loading…</p> : rows.length === 0 ? <p className="text-sm text-slate-500">No changes yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {rows.map((a) => (
            <li key={a.id} className="py-2.5">
              <p className="text-sm text-slate-700"><b>{a.actor}</b> {LABEL[a.action] || a.action} {a.month && <span className="font-bold text-[#0d2a44]">{fmtDate(`${a.month}-01`).slice(3)}</span>}</p>
              {a.detail && <p className="text-xs text-slate-500 whitespace-pre-line mt-0.5">{a.detail}</p>}
              <p className="text-[11px] text-slate-400 mt-0.5">{fmtDateTime(a.at)}</p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
