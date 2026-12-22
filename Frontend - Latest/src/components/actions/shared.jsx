import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronDown, X, Search } from 'lucide-react';
import { desigCode } from '../../lib/designation';

export const GROUP_STYLE = {
  TODO: { bar: 'bg-slate-500', chip: 'bg-slate-100 text-slate-700 border-slate-200' },
  IN_PROGRESS: { bar: 'bg-sky-600', chip: 'bg-sky-50 text-sky-700 border-sky-200' },
  SUBMITTED: { bar: 'bg-indigo-600', chip: 'bg-indigo-50 text-indigo-700 border-indigo-200' },
  DELAYED: { bar: 'bg-rose-600', chip: 'bg-rose-50 text-rose-700 border-rose-200' },
  COMPLETED: { bar: 'bg-emerald-600', chip: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  CANCELLED: { bar: 'bg-slate-400', chip: 'bg-slate-50 text-slate-500 border-slate-200' },
};

export const PRIORITY_STYLE = {
  LOW: 'bg-slate-100 text-slate-600',
  MEDIUM: 'bg-amber-50 text-amber-700',
  HIGH: 'bg-orange-100 text-orange-700',
  CRITICAL: 'bg-rose-600 text-white',
};

export function StatusChip({ code, label }) {
  const s = GROUP_STYLE[code] || GROUP_STYLE.TODO;
  return <span className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-bold whitespace-nowrap ${s.chip}`}>{label}</span>;
}

export function PriorityChip({ code, label }) {
  if (!code) return <span className="text-slate-300">—</span>;
  return <span className={`inline-flex px-2 py-0.5 rounded text-[11px] font-bold ${PRIORITY_STYLE[code]}`}>{label}</span>;
}

export const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' });
};

export const fmtDateTime = (iso) => (iso ? new Date(iso).toLocaleString(undefined, {
  day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
}) : '—');

export const fmtSize = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

export const initials = (name = '') => name.split(' ').map((p) => p[0]).join('').slice(0, 2).toUpperCase();

export function Avatar({ name, size = 'w-6 h-6 text-[10px]' }) {
  return (
    <span title={name} className={`${size} rounded-full bg-[#0d2a44] text-white font-normal inline-flex items-center justify-center shrink-0 ring-2 ring-white`}>
      {initials(name)}
    </span>
  );
}

/** Searchable single / multi person selector with chips. */
export function PeoplePicker({ id, people, value, onChange, multi = false, placeholder = 'Select…', error, exclude = [] }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const ref = useRef(null);
  const panelRef = useRef(null);
  const [box, setBox] = useState(null);   // where the list is drawn (fixed, in <body>, so no card or modal section can cover it)
  const selected = multi ? value || [] : value ? [value] : [];
  const byId = useMemo(() => Object.fromEntries(people.map((p) => [p.id, p])), [people]);

  useEffect(() => {
    const close = (e) => {
      if (ref.current && !ref.current.contains(e.target) && !(panelRef.current && panelRef.current.contains(e.target))) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  useLayoutEffect(() => {
    if (!open) return undefined;
    const place = () => {
      const r = ref.current?.getBoundingClientRect();
      if (!r) return;
      const below = window.innerHeight - r.bottom - 8;
      const up = below < 260 && r.top > below;      // not enough room underneath: open upwards
      setBox({ left: r.left, width: r.width, ...(up ? { bottom: window.innerHeight - r.top + 4, maxH: Math.min(r.top - 12, 340) }
        : { top: r.bottom + 4, maxH: Math.min(Math.max(below, 160), 340) }) });
    };
    place();
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => { window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true); };
  }, [open]);

  const options = people.filter((p) => !exclude.includes(p.id)
    && `${p.name} ${p.employee_code} ${p.email || ''} ${p.designation_code || ''}`.toLowerCase().includes(q.toLowerCase()));

  const pick = (pid) => {
    if (multi) onChange(selected.includes(pid) ? selected.filter((x) => x !== pid) : [...selected, pid]);
    else { onChange(pid); setOpen(false); }
    setQ('');
  };

  return (
    <div ref={ref} className="relative">
      <button
        id={id}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className={`w-full min-h-[38px] rounded-md border bg-white px-2.5 py-1.5 text-left text-sm flex items-center gap-1.5 flex-wrap focus:outline-none focus:ring-2 focus:ring-[#f26522]/60 ${error ? 'border-rose-400' : 'border-slate-300'}`}
      >
        {selected.length === 0 && <span className="text-slate-400">{placeholder}</span>}
        {selected.map((pid) => (
          <span key={pid} className="inline-flex items-center gap-1 rounded-full bg-slate-100 border border-slate-200 pl-1 pr-1.5 py-0.5 text-xs max-w-full min-w-0 [overflow-wrap:anywhere]">
            <Avatar name={byId[pid]?.name || '?'} size="w-5 h-5 text-[9px]" />
            {byId[pid]?.name || 'Unknown'}
            {multi && (
              <X className="w-3 h-3 text-slate-400 hover:text-rose-600" aria-label={`Remove ${byId[pid]?.name}`}
                 onClick={(e) => { e.stopPropagation(); pick(pid); }} />
            )}
          </span>
        ))}
        <ChevronDown className="w-4 h-4 text-slate-400 ml-auto" />
      </button>
      {open && box && createPortal(
        <div ref={panelRef} className="fixed z-[10000] rounded-md border border-slate-200 bg-white shadow-xl flex flex-col"
             style={{ left: box.left, width: box.width, top: box.top, bottom: box.bottom, maxHeight: box.maxH }}>
          <div className="p-2 border-b border-slate-100 relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-4 top-1/2 -translate-y-1/2" />
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, email or ID…"
                   className="w-full rounded border border-slate-200 pl-7 pr-2 py-1.5 text-sm focus:outline-none focus:border-[#f26522]" />
          </div>
          <ul role="listbox" aria-multiselectable={multi} className="flex-1 min-h-0 overflow-y-auto py-1">
            {options.length === 0 && <li className="px-3 py-2 text-xs text-slate-400">No matching active users</li>}
            {options.map((p) => {
              const on = selected.includes(p.id);
              return (
                <li key={p.id} role="option" aria-selected={on} tabIndex={0}
                    onClick={() => pick(p.id)} onKeyDown={(e) => e.key === 'Enter' && pick(p.id)}
                    className={`px-3 py-1.5 text-sm cursor-pointer flex items-center gap-2 hover:bg-orange-50 ${on ? 'bg-orange-50/70' : ''}`}>
                  {multi && <input type="checkbox" readOnly checked={on} className="accent-[#f26522]" tabIndex={-1} />}
                  <Avatar name={p.name} />
                  <span className="flex-1 min-w-0 truncate" title={p.name}>{p.name}</span>
                  <span className="text-[11px] text-slate-400 shrink-0">{p.employee_code}{p.designation_code ? ` · ${desigCode(p.designation_code)}` : ''}</span>
                </li>
              );
            })}
          </ul>
        </div>,
        document.body,
      )}
    </div>
  );
}
