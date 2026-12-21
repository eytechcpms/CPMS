import React, { useCallback, useEffect, useState } from 'react';
import {
  CalendarCheck, CalendarDays, History, Info, Plus, Trash2, ChevronLeft, ChevronRight, Save, Copy, RotateCcw,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts, fmtDate, fmtDateTime } from '../kpilib/common';
import Select from '../ui/Select';

/**
 * Month Calendar (Setup): holidays and the working days of each month, for every project or for one project.
 * Working days = calendar days - weekly off days (Week Calendar rule) - holidays, unless a number is set for the month
 * (then that number is the month's total; the day-by-day spread still skips offs and holidays).
 * Every KPI working-day figure reads it (Backend app/services/workdays.py): plan per day, current and required rates,
 * the share of a week or a part month (My KPIs periods), Today, Command centre and the Plan pages.
 * Everyone can read it; changing it needs the Edit tick on Month Calendar in Module Access Master.
 */
const pad = (n) => String(n).padStart(2, '0');
const ymOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
const shiftYm = (ym, n) => { const [y, m] = ym.split('-').map(Number); return ymOf(new Date(y, m - 1 + n, 1)); };
const monthLabel = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
const dayLabel = (s) => new Date(`${s}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: 'short' });
const WD = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export default function MonthCalendar() {
  const [ym, setYm] = useState(ymOf(new Date()));
  const [tender, setTender] = useState('ALL');
  const [projects, setProjects] = useState([{ id: 'ALL', label: 'All projects' }]);
  const [data, setData] = useState(null);
  const [year, setYear] = useState(null);
  const [tab, setTab] = useState('month');
  const [copyOpen, setCopyOpen] = useState(false);
  const [toast, toasts] = useToasts();
  const y = ym.slice(0, 4);

  const load = useCallback(() => {
    api.req('GET', `/month-calendar/months/${ym}?tender=${encodeURIComponent(tender)}`).then(setData)
      .catch((e) => toast('error', 'Could not load the month calendar', e.message));
  }, [ym, tender, toast]);
  const loadYear = useCallback(() => {
    api.req('GET', `/month-calendar?year=${y}&tender=${encodeURIComponent(tender)}`)
      .then((r) => { setYear(r); if (Array.isArray(r.projects)) setProjects(r.projects); })
      .catch(() => setYear(null));
  }, [y, tender]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { loadYear(); }, [loadYear]);
  const refresh = (d) => { if (d && d.days) setData(d); else load(); loadYear(); };

  const TABS = [['month', 'Month', CalendarCheck], ['year', 'Year', CalendarDays], ['audit', 'History', History]];
  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Info className="w-4 h-4 shrink-0 mt-px" />
        <span><b>Working days</b> = calendar days − weekly off days{data ? ` (${data.weekly_off_text}, from the Week Calendar)` : ''} − holidays,
          unless you set the number for the month. KPI plans per day, current and required rates and the share of a week or
          part month all use these days. A project uses the holidays of <b>All projects</b> plus its own.</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex items-center rounded-lg border border-slate-300 bg-white">
          <button onClick={() => setYm(shiftYm(ym, -1))} aria-label="Previous month" className="p-2 hover:bg-slate-50 rounded-l-lg"><ChevronLeft className="w-4 h-4" /></button>
          <input type="month" aria-label="Month" value={ym} onChange={(e) => e.target.value && setYm(e.target.value)}
                 className="px-2 py-1 text-sm font-bold text-[#0d2a44] border-0 bg-transparent" />
          <button onClick={() => setYm(shiftYm(ym, 1))} aria-label="Next month" className="p-2 hover:bg-slate-50 rounded-r-lg"><ChevronRight className="w-4 h-4" /></button>
        </div>
        <Select aria-label="Project" className={`${inputCls(false)} w-auto min-w-[220px]`} value={tender} onChange={(e) => setTender(e.target.value)}>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </Select>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto" role="tablist">
        {TABS.map(([k, l, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`px-4 py-2.5 text-sm font-bold border-b-2 -mb-px flex items-center gap-2 whitespace-nowrap ${tab === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" />{l}
          </button>
        ))}
      </div>
      {tab === 'month' && (!data ? <div className="p-10 text-center text-sm text-slate-500">Loading…</div> : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
          <div className="space-y-4">
            <Summary d={data} />
            <MonthGrid d={data} />
          </div>
          <div className="space-y-4">
            <Holidays d={data} ym={ym} tender={tender} toast={toast} onChange={refresh} onCopy={() => setCopyOpen(true)} />
            <DaysOverride d={data} ym={ym} tender={tender} toast={toast} onChange={refresh} />
          </div>
        </div>
      ))}
      {tab === 'year' && <YearTab year={year} onPick={(m) => { setYm(m); setTab('month'); }} />}
      {tab === 'audit' && <AuditTab />}
      {copyOpen && data && <CopyModal d={data} ym={ym} tender={tender} projects={projects} toast={toast}
                                       onClose={() => setCopyOpen(false)} onDone={() => { setCopyOpen(false); refresh(); }} />}
      {toasts}
    </div>
  );
}

function Summary({ d }) {
  const items = [
    ['Calendar days', d.calendar_days], ['Weekly off', d.off_days], ['Holidays', d.holiday_days],
    ['Counted', d.counted], ['Working days used', d.working_days],
  ];
  return (
    <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
      {items.map(([k, v], i) => (
        <div key={k} className={`rounded-xl border px-3 py-2 ${i === 4 ? 'border-[#f26522] bg-orange-50' : 'border-slate-200 bg-white'}`}>
          <p className="text-[11px] font-bold text-slate-500">{k}</p>
          <p className="text-xl font-bold tabular-nums text-[#0d2a44]">{v}</p>
          {i === 4 && <p className="text-[10px] text-slate-500">{d.source === 'set' ? 'Set for the month' : 'Counted'}</p>}
        </div>
      ))}
    </div>
  );
}

function MonthGrid({ d }) {
  const cells = [...Array(d.first_weekday).fill(null), ...d.days];
  return (
    <Card title={`${d.label}${d.tender !== 'ALL' ? ` · TN-${d.tender}` : ''}`} icon={CalendarDays}>
      <div className="grid grid-cols-7 gap-1 text-center" role="grid" aria-label={`Days of ${d.label}`}>
        {WD.map((w) => <div key={w} className="text-[11px] font-bold text-slate-500 py-1">{w}</div>)}
        {cells.map((c, i) => {
          if (!c) return <div key={`b${i}`} />;
          const hol = c.holiday.length > 0;
          const cls = c.off ? 'bg-slate-100 text-slate-400 border-slate-200'
            : hol ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-white text-[#0d2a44] border-slate-200';
          const title = [c.off ? 'Weekly off' : null, ...c.holiday.map((h) => `${h.name}${h.tender !== 'ALL' ? ` (TN-${h.tender})` : ''}`)].filter(Boolean).join(' · ') || 'Working day';
          return (
            <div key={c.date} role="gridcell" title={title} aria-label={`${c.day}: ${title}`}
                 className={`rounded-lg border min-h-[56px] p-1 text-left ${cls}`}>
              <span className="text-xs font-bold tabular-nums">{c.day}</span>
              {c.off && <span className="block text-[9px] font-bold uppercase">Off</span>}
              {hol && <span className="block text-[9px] leading-tight font-semibold truncate">{c.holiday[0].name}</span>}
            </div>
          );
        })}
      </div>
      <div className="flex flex-wrap gap-3 mt-3 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1"><i className="w-3 h-3 rounded border border-slate-200 bg-white inline-block" />Working day</span>
        <span className="inline-flex items-center gap-1"><i className="w-3 h-3 rounded border border-slate-200 bg-slate-100 inline-block" />Weekly off</span>
        <span className="inline-flex items-center gap-1"><i className="w-3 h-3 rounded border border-rose-200 bg-rose-50 inline-block" />Holiday</span>
      </div>
    </Card>
  );
}

function Holidays({ d, ym, tender, toast, onChange, onCopy }) {
  const [f, setF] = useState({ date: '', name: '' });
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState({});
  const first = `${ym}-01`;
  const last = d.days[d.days.length - 1]?.date;
  const add = async () => {
    setBusy(true); setErrs({});
    try {
      const r = await api.req('POST', '/month-calendar/holidays', { date: f.date, name: f.name, tender });
      toast('success', 'Holiday saved', `${dayLabel(f.date)}: ${f.name}`);
      setF({ date: '', name: '' });
      onChange(r);
    } catch (e) {
      setErrs(Object.fromEntries((e?.errors || []).map((x) => [x.field, x.message])));
      toast('error', 'Could not save the holiday', e.message);
    } finally { setBusy(false); }
  };
  const remove = async (h) => {
    try {
      const r = await api.req('DELETE', `/month-calendar/holidays/${h.id}?tender=${encodeURIComponent(tender)}`);
      toast('success', 'Holiday removed', `${dayLabel(h.date)}: ${h.name}`);
      onChange(r);
    } catch (e) { toast('error', 'Could not remove the holiday', e.message); }
  };
  return (
    <Card title={`Holidays · ${d.label}`} icon={CalendarCheck}
          actions={d.can_manage && d.holidays.some((h) => h.tender === tender) ? <Btn small icon={Copy} onClick={onCopy}>Copy</Btn> : null}>
      {d.holidays.length === 0 ? <p className="text-sm text-slate-500">No holidays in this month.</p> : (
        <ul className="divide-y divide-slate-100">
          {d.holidays.map((h) => (
            <li key={h.id} className="py-2 flex items-center gap-2">
              <div className="grow min-w-0">
                <p className="text-sm font-semibold text-[#0d2a44]">{dayLabel(h.date)} · {h.name}</p>
                <p className="text-[11px] text-slate-500">{h.tender === 'ALL' ? 'All projects' : `TN-${h.tender} only`}
                  {h.on_off_day ? ' · falls on a weekly off (no effect on the count)' : ''}{h.updated_by ? ` · by ${h.updated_by}` : ''}</p>
              </div>
              {d.can_manage && (h.tender === tender || tender === 'ALL') && (
                <button type="button" onClick={() => remove(h)} aria-label={`Remove ${h.name}`}
                        className="p-1.5 rounded hover:bg-rose-50 text-rose-600"><Trash2 className="w-4 h-4" /></button>
              )}
            </li>
          ))}
        </ul>
      )}
      {d.can_manage && (
        <div className="mt-3 grid gap-2 sm:grid-cols-[150px_minmax(0,1fr)_auto] items-end">
          <Field label="Date" error={errs.date}>
            <input type="date" className={inputCls(errs.date)} min={first} max={last} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} />
          </Field>
          <Field label="Holiday Name" error={errs.name}>
            <input className={inputCls(errs.name)} maxLength={120} value={f.name} placeholder="e.g. Christmas" onChange={(e) => setF({ ...f, name: e.target.value })} />
          </Field>
          <Btn kind="primary" icon={Plus} busy={busy} disabled={!f.date || !f.name.trim()} onClick={add}>Add</Btn>
        </div>
      )}
      {d.can_manage && <p className="text-[11px] text-slate-400 mt-2">Added for {tender === 'ALL' ? 'all projects' : `TN-${tender} only`} (pick the project above).</p>}
    </Card>
  );
}

function DaysOverride({ d, ym, tender, toast, onChange }) {
  const [n, setN] = useState(d.override ?? '');
  const [remarks, setRemarks] = useState(d.override_remarks || '');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  useEffect(() => { setN(d.override ?? ''); setRemarks(d.override_remarks || ''); }, [d.override, d.override_remarks, d.month, d.tender]);
  const save = async (value) => {
    setBusy(true); setErr(null);
    try {
      const r = await api.req('PUT', `/month-calendar/months/${ym}`, { tender, working_days: value === '' || value == null ? null : Number(value), remarks });
      toast('success', value === '' || value == null ? 'Working days are counted again' : `Working days set to ${value}`, d.label);
      onChange(r);
    } catch (e) { setErr(e?.errors?.[0]?.message || e.message); toast('error', 'Could not save', e.message); } finally { setBusy(false); }
  };
  return (
    <Card title="Working Days in the Month" icon={Save}
          actions={d.can_manage ? <>
            {d.override != null && <Btn small icon={RotateCcw} busy={busy} onClick={() => save('')}>Use Counted</Btn>}
            <Btn small kind="primary" icon={Save} busy={busy} onClick={() => save(n)}>Save</Btn>
          </> : null}>
      <p className="text-xs text-slate-500 mb-2">Counted: <b>{d.counted}</b> ({d.calendar_days} days − {d.off_days} off − {d.holiday_days} holidays).
        {d.tender !== 'ALL' && d.override_all != null ? <> All projects: <b>{d.override_all}</b> (set).</> : null}
        {' '}Leave blank to use the counted days.</p>
      <div className="grid gap-2 sm:grid-cols-[140px_minmax(0,1fr)]">
        <Field label="Set Working Days" error={err}>
          <input type="number" min={0} max={d.calendar_days} disabled={!d.can_manage} className={inputCls(err)} value={n}
                 placeholder={String(d.counted)} onChange={(e) => setN(e.target.value)} />
        </Field>
        <Field label="Remarks (Optional)">
          <input className={inputCls(false)} maxLength={300} disabled={!d.can_manage} value={remarks} onChange={(e) => setRemarks(e.target.value)} />
        </Field>
      </div>
      <p className="text-[11px] text-slate-400 mt-2">Used now: <b>{d.working_days}</b> working days ({d.source === 'set' ? 'set for the month' : 'counted'}).
        A set number is the month&apos;s total for plans per day; the daily spread still skips weekly offs and holidays.</p>
    </Card>
  );
}

function CopyModal({ d, ym, tender, projects, toast, onClose, onDone }) {
  const [months, setMonths] = useState([]);
  const [m, setM] = useState(shiftYm(ym, 12));
  const [tenders, setTenders] = useState([]);
  const [busy, setBusy] = useState(false);
  const own = d.holidays.filter((h) => h.tender === tender);
  const go = async () => {
    setBusy(true);
    try {
      const r = await api.req('POST', `/month-calendar/months/${ym}/copy`, { tender, to_months: months, to_tenders: tenders });
      toast('success', 'Holidays copied', `${r.added} added, ${r.skipped} skipped (already there or no such day).`);
      onDone();
    } catch (e) { toast('error', 'Could not copy', e.message); } finally { setBusy(false); }
  };
  const toggle = (id) => setTenders((ts) => (ts.includes(id) ? ts.filter((x) => x !== id) : [...ts, id]));
  return (
    <Modal title={`Copy ${own.length} holiday(s) of ${d.label}`} onClose={onClose}
           footer={<><Btn onClick={onClose}>Cancel</Btn><Btn kind="primary" icon={Copy} busy={busy} disabled={!months.length && !tenders.length} onClick={go}>Copy</Btn></>}>
      <p className="text-xs text-slate-500 mb-3">From {tender === 'ALL' ? 'All projects' : `TN-${tender}`}. To other months the same day of the month is used;
        to other projects the same dates. Holidays already there are skipped.</p>
      <Field label="To Months">
        <div className="flex flex-wrap items-center gap-2">
          <input type="month" className={`${inputCls(false)} w-auto`} value={m} onChange={(e) => setM(e.target.value)} />
          <Btn small icon={Plus} disabled={!m || months.includes(m)} onClick={() => setMonths([...months, m])}>Add Month</Btn>
          {months.map((x) => (
            <button key={x} type="button" onClick={() => setMonths(months.filter((y) => y !== x))}
                    className="text-xs rounded-full border border-slate-300 px-2 py-0.5 hover:bg-rose-50">{monthLabel(x)} ×</button>
          ))}
        </div>
      </Field>
      <Field label="To Projects (Leave Empty to Keep the Same)">
        <div className="max-h-48 overflow-y-auto rounded-lg border border-slate-200 p-2 grid sm:grid-cols-2 gap-1">
          {projects.filter((p) => p.id !== tender).map((p) => (
            <label key={p.id} className="flex items-center gap-2 text-xs text-slate-700">
              <input type="checkbox" checked={tenders.includes(p.id)} onChange={() => toggle(p.id)} />{p.label}
            </label>
          ))}
        </div>
      </Field>
    </Modal>
  );
}

function YearTab({ year, onPick }) {
  if (!year) return <div className="p-10 text-center text-sm text-slate-500">Loading…</div>;
  return (
    <Card title={`${year.year} · ${year.tender === 'ALL' ? 'All projects' : `TN-${year.tender}`}`} icon={CalendarDays}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-slate-500">
            <th className="py-1.5">Month</th><th className="py-1.5 text-right">Days</th><th className="py-1.5 text-right">Weekly off</th>
            <th className="py-1.5 text-right">Holidays</th><th className="py-1.5 text-right">Counted</th><th className="py-1.5 text-right">Used</th><th />
          </tr></thead>
          <tbody>
            {year.months.map((m) => (
              <tr key={m.month} className="border-t border-slate-100">
                <td className="py-1.5 font-semibold text-[#0d2a44]"><button type="button" className="hover:underline" onClick={() => onPick(m.month)}>{m.label}</button></td>
                <td className="py-1.5 text-right tabular-nums">{m.calendar_days}</td>
                <td className="py-1.5 text-right tabular-nums">{m.off_days}</td>
                <td className="py-1.5 text-right tabular-nums">{m.holiday_days}</td>
                <td className="py-1.5 text-right tabular-nums">{m.counted}</td>
                <td className="py-1.5 text-right tabular-nums font-bold">{m.working_days}</td>
                <td className="py-1.5 pl-2 text-[10px] text-slate-500">{m.source === 'set' ? 'Set' : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function AuditTab() {
  const [rows, setRows] = useState(null);
  useEffect(() => { api.req('GET', '/month-calendar/audit').then(setRows).catch(() => setRows([])); }, []);
  const LABEL = { HOLIDAY_ADD: 'Added a holiday in', HOLIDAY_REMOVE: 'Removed a holiday in', DAYS_SET: 'Set the working days of',
    DAYS_CLEAR: 'Went back to counted days for', COPY: 'Copied holidays of' };
  return (
    <Card title="Changes" icon={History}>
      {!rows ? <p className="text-sm text-slate-500">Loading…</p> : rows.length === 0 ? <p className="text-sm text-slate-500">No changes yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {rows.map((a) => (
            <li key={a.id} className="py-2.5">
              <p className="text-sm text-slate-700"><b>{a.actor}</b> {LABEL[a.action] || a.action} {a.month && <span className="font-bold text-[#0d2a44]">{fmtDate(`${a.month}-01`).slice(3)}</span>}
                {a.tender && <span className="text-slate-500"> · {a.tender === 'ALL' ? 'All projects' : `TN-${a.tender}`}</span>}</p>
              {a.detail && <p className="text-xs text-slate-500 whitespace-pre-line mt-0.5">{a.detail}</p>}
              <p className="text-[11px] text-slate-400 mt-0.5">{fmtDateTime(a.at)}</p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
