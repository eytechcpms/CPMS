import React, { useCallback, useState } from 'react';
import { CheckCircle2, XCircle, AlertTriangle, X, Loader2 } from 'lucide-react';
import Portal from '../common/Portal';

export const STATUS_STYLE = {
  DRAFT: 'bg-slate-100 text-slate-700 border-slate-300',
  SUBMITTED: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  RETURNED: 'bg-amber-50 text-amber-700 border-amber-200',
  REJECTED: 'bg-rose-50 text-rose-700 border-rose-200',
  APPROVED: 'bg-sky-50 text-sky-700 border-sky-200',
  PUBLISHED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  SUPERSEDED: 'bg-slate-50 text-slate-500 border-slate-200',
  SUSPENDED: 'bg-orange-50 text-orange-700 border-orange-200',
  RETIRED: 'bg-zinc-100 text-zinc-600 border-zinc-300',
};
export const STATUS_LABEL = {
  DRAFT: 'Draft', SUBMITTED: 'Submitted', RETURNED: 'Returned', REJECTED: 'Rejected', APPROVED: 'Approved / Scheduled',
  PUBLISHED: 'Published', SUPERSEDED: 'Superseded', SUSPENDED: 'Suspended', RETIRED: 'Retired',
};

export function StatusChip({ status, small }) {
  return (
    <span className={`inline-flex items-center rounded-full border font-bold whitespace-nowrap ${small ? 'text-[10px] px-1.5 py-px' : 'text-[11px] px-2 py-0.5'} ${STATUS_STYLE[status] || STATUS_STYLE.DRAFT}`}>
      {STATUS_LABEL[status] || status}
    </span>
  );
}

export function useToasts() {
  const [items, setItems] = useState([]);
  const toast = useCallback((type, title, body) => {
    const id = Math.random();
    setItems((t) => [...t, { id, type, title, body }]);
    setTimeout(() => setItems((t) => t.filter((x) => x.id !== id)), type === 'error' ? 8000 : 4500);
  }, []);
  const view = (
    <div className="fixed bottom-5 right-5 z-[90] space-y-2 w-[360px] max-w-[calc(100vw-2.5rem)]" aria-live="polite">
      {items.map((t) => {
        const s = { success: 'border-emerald-300 bg-emerald-50 text-emerald-800', error: 'border-rose-300 bg-rose-50 text-rose-800', warning: 'border-amber-300 bg-amber-50 text-amber-800' }[t.type];
        const Icon = { success: CheckCircle2, error: XCircle, warning: AlertTriangle }[t.type];
        return (
          <div key={t.id} className={`flex items-start gap-2 rounded-lg border shadow-lg px-3 py-2.5 text-sm ${s}`}>
            <Icon className="w-4 h-4 mt-0.5 shrink-0" />
            <div className="flex-1 min-w-0"><p className="font-bold">{t.title}</p>{t.body && <p className="text-xs mt-0.5 break-words">{t.body}</p>}</div>
            <button onClick={() => setItems((x) => x.filter((i) => i.id !== t.id))} aria-label="Dismiss"><X className="w-3.5 h-3.5 opacity-60" /></button>
          </div>
        );
      })}
    </div>
  );
  return [toast, view];
}

export const inputCls = (err, disabled) => `w-full rounded-md border px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/50 ${err ? 'border-rose-400 bg-rose-50/30' : 'border-slate-300'} ${disabled ? 'bg-slate-50 text-slate-600' : 'bg-white'}`;

export function Field({ label, required, error, hint, children, className = '' }) {
  return (
    <label className={`block ${className}`}>
      <span className="block text-xs font-extrabold text-slate-800 mb-1.5">{label}{required && <span className="text-rose-600"> *</span>}</span>
      {children}
      {error ? <span className="block text-[11px] text-rose-600 mt-1" role="alert">{error}</span>
        : hint ? <span className="block text-[11px] text-slate-400 mt-1">{hint}</span> : null}
    </label>
  );
}

export function Card({ title, icon: Icon, actions, children, className = '' }) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white ${className}`}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-slate-100">
          <h3 className="min-w-0 text-sm font-bold text-[#0d2a44] flex flex-wrap items-center gap-2">{Icon && <Icon className="w-4 h-4 text-[#f26522]" />}{title}</h3>
          {actions && <div className="flex flex-wrap items-center gap-2 ml-auto">{actions}</div>}
        </div>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Modal({ title, onClose, children, footer, wide }) {
  return (
    <Portal>
    <div className="fixed inset-0 z-[70] flex items-start sm:items-center justify-center bg-slate-900/50 p-3 overflow-y-auto" role="dialog" aria-modal="true"
         onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`bg-white rounded-xl shadow-2xl w-full ${wide ? 'max-w-4xl' : 'max-w-lg'} my-6`}>
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-200">
          <h2 className="font-bold text-[#0d2a44]">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="p-1 rounded hover:bg-slate-100"><X className="w-5 h-5" /></button>
        </div>
        <div className="px-5 py-4 max-h-[70vh] overflow-y-auto">{children}</div>
        {footer && <div className="flex justify-end gap-2 px-5 py-3 border-t border-slate-200 bg-slate-50 rounded-b-xl">{footer}</div>}
      </div>
    </div>
    </Portal>
  );
}

export function Btn({ children, onClick, kind = 'secondary', icon: Icon, disabled, busy, title, type = 'button', small }) {
  const k = {
    primary: 'bg-[#f26522] text-white hover:bg-[#d9551a] border-transparent',
    dark: 'bg-[#0b3558] text-white hover:bg-[#0d2a44] border-transparent',
    secondary: 'bg-white text-slate-700 hover:bg-slate-50 border-slate-300',
    danger: 'bg-rose-600 text-white hover:bg-rose-700 border-transparent',
    success: 'bg-emerald-600 text-white hover:bg-emerald-700 border-transparent',
  }[kind];
  return (
    <button type={type} onClick={onClick} disabled={disabled || busy} title={title}
            className={`app-btn app-btn-${kind} inline-flex items-center gap-1.5 rounded-md border font-bold whitespace-nowrap disabled:opacity-50 disabled:cursor-not-allowed ${small ? 'text-[11px] px-2 py-1' : 'text-xs px-3 py-2'} ${k}`}>
      {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : Icon && <Icon className="w-3.5 h-3.5" />}{children}
    </button>
  );
}

export const fmtNum = (v, d = 2) => (v == null || v === '' ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }));
export const fmtDate = (v) => (v ? new Date(v.length === 10 ? `${v}T00:00:00` : v).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—');
export const fmtDateTime = (v) => (v ? new Date(v).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—');
export const errMap = (e) => Object.fromEntries((e?.errors || []).map((x) => [x.field, x.message]));
