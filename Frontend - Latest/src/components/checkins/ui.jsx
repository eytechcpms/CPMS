import React, { useEffect, useRef } from 'react';
import { AlertTriangle, Loader2 } from 'lucide-react';
import Portal from '../common/Portal';

/** In-app confirmation dialog (replaces the browser's window.confirm). */
export function ConfirmDialog({ title, message, confirmLabel = 'Confirm', cancelLabel = 'Cancel', tone = 'danger', busy, onConfirm, onCancel }) {
  const cancelRef = useRef(null);
  useEffect(() => {
    cancelRef.current?.focus();
    const onKey = (e) => { if (e.key === 'Escape') onCancel(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onCancel]);
  const danger = tone === 'danger';
  return (
    <Portal>
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-900/50 p-3" role="alertdialog" aria-modal="true"
         aria-labelledby="confirm-title" aria-describedby="confirm-msg" onMouseDown={(e) => e.target === e.currentTarget && onCancel()}>
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-sm p-5">
        <div className="flex items-start gap-3">
          <span className={`w-10 h-10 rounded-full flex items-center justify-center shrink-0 ${danger ? 'bg-rose-50 text-rose-600' : 'bg-amber-50 text-amber-600'}`}>
            <AlertTriangle className="w-5 h-5" />
          </span>
          <div className="min-w-0">
            <h2 id="confirm-title" className="font-bold text-[#0d2a44]">{title}</h2>
            <p id="confirm-msg" className="text-sm text-slate-600 mt-1">{message}</p>
          </div>
        </div>
        <div className="flex justify-end gap-2 mt-5">
          <button ref={cancelRef} onClick={onCancel} className="px-4 py-2 text-sm font-semibold rounded-md border border-slate-300 bg-white hover:bg-slate-50">{cancelLabel}</button>
          <button onClick={onConfirm} disabled={busy}
                  className={`px-4 py-2 text-sm font-bold rounded-md text-white disabled:opacity-60 flex items-center gap-2 ${danger ? 'bg-rose-600 hover:bg-rose-700' : 'bg-[#f26522] hover:bg-[#d9551a]'}`}>
            {busy && <Loader2 className="w-4 h-4 animate-spin" />} {confirmLabel}
          </button>
        </div>
      </div>
    </div>
    </Portal>
  );
}

export function StatusChip({ status }) {
  const on = status === 'ACCEPTING';
  return (
    <span className={`inline-flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full border whitespace-nowrap ${on ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-100 text-slate-600 border-slate-300'}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${on ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
      {on ? 'Accepting' : 'Closed'}
    </span>
  );
}

export function ResponseChip({ status }) {
  const done = status === 'SUBMITTED';
  return (
    <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border whitespace-nowrap ${done ? 'bg-sky-50 text-sky-700 border-sky-200' : 'bg-amber-50 text-amber-700 border-amber-200'}`}>
      {done ? 'Submitted' : 'Pending'}
    </span>
  );
}

export function Progress({ submitted, expected, percent }) {
  const color = percent >= 100 ? 'bg-emerald-500' : percent >= 50 ? 'bg-sky-500' : 'bg-[#f26522]';
  return (
    <div className="min-w-[120px]" title={`${submitted} of ${expected} responses submitted`}>
      <div className="flex justify-between text-[11px] mb-1">
        <span className="font-bold text-slate-700">{submitted}/{expected}</span>
        <span className="text-slate-500">{percent}%</span>
      </div>
      <div className="h-1.5 rounded-full bg-slate-200 overflow-hidden" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(percent, 100)}%` }} />
      </div>
    </div>
  );
}
