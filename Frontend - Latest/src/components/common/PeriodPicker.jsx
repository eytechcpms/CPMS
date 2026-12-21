import React, { useCallback, useEffect, useRef, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { api } from '../../services/api';
import Select from '../ui/Select';

/**
 * The period picker used across the app: Day, Week, Month, Quarter, Half-yearly, Yearly.
 *   - weeks come from the admin Week calendar (Administration › Week calendar);
 *   - quarters, halves and years follow the financial year (April to March);
 *   - "Go to date" jumps to the period of that type that contains the date.
 * The chosen type is remembered for the whole app, so every page opens on the same kind of period.
 *
 *   const period = usePeriod();            // period.info = { type, key, label, start, end, prev, next, ... }
 *   <PeriodPicker period={period} guard={() => ok} />
 *   api: ?period_type=${period.info.type}&period=${period.info.key}
 */
const STORE = 'pulse.periodType';
const FALLBACK_TYPES = [
  { id: 'DAY', label: 'Day' }, { id: 'WEEK', label: 'Week' }, { id: 'MONTH', label: 'Month' },
  { id: 'QUARTER', label: 'Quarter' }, { id: 'HALF', label: 'Half-yearly' }, { id: 'YEAR', label: 'Yearly' },
];
const localToday = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const readType =() => { try { return localStorage.getItem(STORE) || 'MONTH'; } catch { return 'MONTH'; } };
const saveType = (t) => { try { localStorage.setItem(STORE, t); } catch { /* private mode: not remembered */ } };

export function usePeriod(initialType) {
  const [sel, setSel] = useState(() => ({ type: initialType || readType(), key: null, date: null }));
  const [info, setInfo] = useState(null);
  const [types, setTypes] = useState(FALLBACK_TYPES);
  const [error, setError] = useState(null);
  const seq = useRef(0);

  useEffect(() => {
    const n = ++seq.current;
    const q = new URLSearchParams({ type: sel.type });
    if (sel.key) q.set('key', sel.key);
    else if (sel.date) q.set('date', sel.date);
    setError(null);
    api.req('GET', `/periods/resolve?${q}`)
      .then((r) => { if (n === seq.current) { setInfo(r.period); if (r.types?.length) setTypes(r.types); } })
      .catch((e) => { if (n === seq.current) setError(e.message || 'Period could not be loaded'); });
  }, [sel]);

  // Keep the date when the type changes: Month -> Week opens the week inside the month shown.
  const setType = useCallback((type) => {
    saveType(type);
    setSel({ type, key: null, date: info ? (info.current ? null : info.start) : null });
  }, [info]);
  const go = useCallback((key) => setSel((s) => ({ ...s, key, date: null })), []);
  const goDate = useCallback((date) => setSel((s) => ({ ...s, key: null, date })), []);
  return { info, types, error, sel, setType, go, goDate };
}

// Shown under a table when the period is not one month: what the figures mean.
export function PeriodNote({ info, editWord = 'targets' }) {
  if (!info || info.type === 'MONTH') return null;
  const sub = info.type === 'DAY' || info.type === 'WEEK';
  return (
    <p className="px-4 py-2 text-xs text-slate-600 bg-slate-50 border-b border-slate-200">
      {editWord[0].toUpperCase() + editWord.slice(1)} are set per month: choose <b>Month</b> to change them.{' '}
      {sub
        ? <>For a {info.type === 'DAY' ? 'day' : 'week'}, the month's target and plan are spread over its working days ({info.working_days} here). Day-by-day actuals exist only for Meter Installation; other KPIs are measured monthly.</>
        : <>Counts add up the months; percentages and ratios are averaged.{info.current ? ' Months still to come are left out (to date).' : ''}</>}
    </p>
  );
}

export default function PeriodPicker({ period, guard, className = '' }) {
  const { info, types, error, sel, setType, go, goDate } = period;
  const ok = (fn) => (...a) => { if (!guard || guard()) fn(...a); };
  const btn = 'p-2 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed';
  return (
    <div className={`flex flex-wrap items-end gap-2 ${className}`}>
      <label className="flex flex-col gap-1.5 text-[11px] font-bold text-slate-500">Period
        <Select value={sel.type} onChange={(e) => ok(setType)(e.target.value)} aria-label="Period type"
                className="h-[38px] rounded-lg border border-slate-300 bg-white px-2.5 text-sm font-bold text-[#0d2a44] focus:outline-none focus:ring-2 focus:ring-[#f26522]/50">
          {types.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
        </Select>
      </label>
      <div className="inline-flex h-[38px] max-w-full items-center rounded-lg border border-slate-300 bg-white">
        <button type="button" onClick={ok(() => go(info.prev))} disabled={!info} aria-label="Previous period" className={`${btn} rounded-l-lg`}><ChevronLeft className="w-4 h-4" /></button>
        <span className="px-3 text-sm font-bold text-[#0d2a44] min-w-0 sm:min-w-[150px] text-center truncate" aria-live="polite">
          {error ? <span className="text-rose-600 font-semibold">{error}</span> : info ? info.label : 'Loading…'}
        </span>
        <button type="button" onClick={ok(() => go(info.next))} disabled={!info} aria-label="Next period" className={`${btn} rounded-r-lg`}><ChevronRight className="w-4 h-4" /></button>
      </div>
      <label className="flex flex-col gap-1.5 text-[11px] font-bold text-slate-500">Go to Date
        <span className="relative">
          <CalendarDays className="w-4 h-4 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input type="date" value={sel.date || ''} onChange={(e) => e.target.value && ok(goDate)(e.target.value)}
                 className="h-[38px] rounded-lg border border-slate-300 bg-white pl-8 pr-2 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#f26522]/50" />
        </span>
      </label>
      {info && !info.current && (
        <button type="button" onClick={ok(() => goDate(localToday()))}
                className="h-[38px] rounded-lg px-2 text-xs font-bold text-[#f26522] hover:underline">Back to Today</button>
      )}
    </div>
  );
}
