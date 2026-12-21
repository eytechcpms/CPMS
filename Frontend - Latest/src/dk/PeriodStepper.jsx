import React, { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { api } from '../services/api';
import './periodStepper.css';
import { FROZEN_MONTH_END } from './frozen';

/**
 * The period stepper shown next to the Today / WTD / MTD / QTD / YTD buttons on every DK page:
 *   ‹ December 2026 ›   (MTD)      ‹ Week 2 · 08 Dec – 14 Dec 2026 ›   (WTD)
 *   ‹ Q3 FY 2026-27 ›   (QTD)      ‹ FY 2026-27 ›                       (YTD)      ‹ date › (Today)
 * Arrows step to the previous / next period; clicking the label opens a list of recent periods. Weeks come from the
 * Week calendar master and quarters / years follow the financial year (both from GET /periods/resolve and /list).
 *
 * value: '' = the current period (read as of today), or a day (YYYY-MM-DD) in a past period - the stepper always
 * hands back that period's LAST day, so a page reads a past period as of its end (Nov MTD = 1-30 Nov).
 * onChange(value) gets the same ('' when the user comes back to the current period).
 */
const TYPE = { today: 'DAY', day: 'DAY', week: 'WEEK', month: 'MONTH', quarter: 'QUARTER', year: 'YEAR', ytd: 'YEAR' };
const COUNT = { DAY: 1, WEEK: 16, MONTH: 24, QUARTER: 12, YEAR: 6 };
const localToday = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const shortLabel = (p) => (p ? String(p.label).replace(' (to date)', '') : '');


export default function PeriodStepper({ kind, value, onChange, onInfo, className = '' }) {
  const type = TYPE[kind] || 'MONTH';
  // When the screen loads (or the filter is switched) on Month with no date picked, open on the frozen month.
  useEffect(() => {
    if (FROZEN_MONTH_END && type === 'MONTH' && !value) onChange(FROZEN_MONTH_END);
  }, [type]); // eslint-disable-line react-hooks/exhaustive-deps
  const today = localToday();
  const [info, setInfo] = useState(null);
  const [list, setList] = useState(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const n = ++seq.current;
    const q = new URLSearchParams({ type });
    if (value) q.set('date', value);
    api.req('GET', `/periods/resolve?${q}`).then((r) => { if (n === seq.current) { setInfo(r.period); if (onInfo) onInfo(r.period); } }).catch(() => {});
  }, [type, value]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setList(null);
    if (type === 'DAY') return;
    api.req('GET', `/periods/list?type=${type}&n=${COUNT[type]}`).then(setList).catch(() => setList([]));
  }, [type]);

  // a period is handed back as its last day; the current one as '' (read as of today)
  const emit = (p) => onChange(!p || p.current || p.end >= today ? '' : p.end);
  const step = async (key) => {
    if (!key || busy) return;
    setBusy(true);
    try {
      const r = await api.req('GET', `/periods/resolve?type=${type}&key=${encodeURIComponent(key)}`);
      if (r.period.start <= today) emit(r.period);
    } catch { /* stay on the period shown */ } finally { setBusy(false); }
  };
  const atNow = !info || info.current || info.end >= today;

  return (
    <div className={`dk-pstep ${className}`} role="group" aria-label="Choose the period">
      <button type="button" onClick={() => step(info?.prev)} disabled={!info || busy} aria-label="Previous period"><ChevronLeft size={16} /></button>
      {type === 'DAY' ? (
        <input type="date" aria-label="Day" value={value || today} max={today}
               onChange={(e) => e.target.value && onChange(e.target.value >= today ? '' : e.target.value)} />
      ) : list && list.length ? (
        <select aria-label="Period" value={info?.key || ''} onChange={(e) => emit(list.find((p) => p.key === e.target.value))}>
          {info && !list.some((p) => p.key === info.key) && <option value={info.key}>{shortLabel(info)}</option>}
          {list.map((p) => <option key={p.key} value={p.key}>{shortLabel(p)}{p.current ? ' (current)' : ''}</option>)}
        </select>
      ) : <span className="dk-pstep-l" aria-live="polite">{info ? shortLabel(info) : '…'}</span>}
      <button type="button" onClick={() => step(info?.next)} disabled={atNow || busy} aria-label="Next period"><ChevronRight size={16} /></button>
      {(type === 'MONTH' || type === 'QUARTER' || type === 'YEAR') && (
        <label className="dk-pstep-td" title="Start date: the first day of the period being read">
          <span>Start date</span>
          <input type="date" aria-label="Start date" value={info?.start || ''} readOnly disabled />
        </label>
      )}
      {(type === 'MONTH' || type === 'QUARTER' || type === 'YEAR') && (
        <label className="dk-pstep-td" title="Till date: the month / quarter / year is read from its start up to this date">
          <span>Till date</span>
          <input type="date" aria-label="Till date" value={value || today} max={today}
                 onChange={(e) => e.target.value && onChange(e.target.value >= today ? '' : e.target.value)} />
        </label>
      )}
      {value && <button type="button" className="dk-pstep-now" onClick={() => onChange('')}>Current</button>}
    </div>
  );
}

/** `<name>/at-<day>` for a DK answer read as of a picked day (see Backend app/api/v1/endpoints/dk.py). */
export const atName = (name, on) => (on ? `${name}/at-${on}` : name);
