import React, { useMemo, useRef, useState } from 'react';
import { X, Loader2, CalendarCheck } from 'lucide-react';
import { api } from '../../services/api';
import { PeoplePicker } from '../actions/shared';
import { ConfirmDialog } from './ui';
import Select from '../ui/Select';
import Portal from '../common/Portal';

const iso = (d) => d.toISOString().slice(0, 10);

/** Default reporting period for a type: the previous completed week / month / quarter... */
function defaultPeriod(period, today = new Date()) {
  const y = today.getFullYear();
  const m = today.getMonth();
  const utc = (yy, mm, dd) => new Date(Date.UTC(yy, mm, dd));
  if (period === 'WEEKLY') {
    const dow = (today.getDay() + 6) % 7; // Monday = 0
    const end = utc(y, m, today.getDate() - dow - 1);
    return [utc(end.getUTCFullYear(), end.getUTCMonth(), end.getUTCDate() - 6), end];
  }
  if (period === 'MONTHLY') return [utc(y, m - 1, 1), utc(y, m, 0)];
  if (period === 'QUARTERLY') { const q = Math.floor(m / 3) * 3; return [utc(y, q - 3, 1), utc(y, q, 0)]; }
  if (period === 'HALF_YEARLY') { const h = m < 6 ? 0 : 6; return [utc(y, h - 6, 1), utc(y, h, 0)]; }
  if (period === 'YEARLY') return [utc(y - 1, 0, 1), utc(y - 1, 11, 31)];
  return [null, null];
}

function Field({ label, required, error, htmlFor, children, hint }) {
  return (
    <div>
      <label htmlFor={htmlFor} className="block text-xs font-extrabold text-slate-800 mb-1.5">
        {label}{required && <span className="text-rose-600"> *</span>}
      </label>
      {children}
      {hint && !error && <p className="text-[11px] text-slate-400 mt-1">{hint}</p>}
      {error && <p className="text-[11px] text-rose-600 mt-1" role="alert">{error}</p>}
    </div>
  );
}

export default function CheckinFormModal({ lookups, initial, onClose, onSaved }) {
  const editing = Boolean(initial?.id);
  const start = useMemo(() => ({
    type_code: initial?.type_code || '',
    checkin_date: initial?.checkin_date || iso(new Date()),
    period_start: initial?.period_start || '',
    period_end: initial?.period_end || '',
    assignee_ids: initial?.assignee_ids || [],
    accepting: initial ? initial.status !== 'CLOSED' : lookups.accepting_default,
  }), [initial, lookups]);
  const [form, setForm] = useState(start);
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState('');
  const [saving, setSaving] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const requestKey = useRef(crypto.randomUUID ? crypto.randomUUID() : String(Date.now()));
  const dirty = JSON.stringify(form) !== JSON.stringify(start);

  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); };

  const pickType = (code) => {
    const t = lookups.types.find((x) => x.code === code);
    const [ps, pe] = defaultPeriod(t?.period);
    setForm((f) => ({
      ...f, type_code: code,
      period_start: !f.period_start && ps ? iso(ps) : f.period_start,
      period_end: !f.period_end && pe ? iso(pe) : f.period_end,
    }));
    setErrors((e) => ({ ...e, type_code: undefined }));
  };

  const validate = () => {
    const e = {};
    if (!form.type_code) e.type_code = 'Select a check-in type.';
    if (!form.checkin_date) e.checkin_date = 'Check-in Date is required.';
    if (!form.period_start) e.period_start = 'Period Start Date is required.';
    if (!form.period_end) e.period_end = 'Period End Date is required.';
    if (form.period_start && form.period_end && form.period_start > form.period_end) {
      e.period_end = 'Period End Date must be on or after the Period Start Date.';
    }
    if (!form.assignee_ids.length) e.assignee_ids = 'Assign at least one person.';
    setErrors(e);
    return !Object.keys(e).length;
  };

  const submit = async () => {
    setBanner('');
    if (!validate()) return;
    setSaving(true);
    try {
      const body = { ...form, request_key: editing ? undefined : requestKey.current };
      const saved = editing ? await api.checkins.update(initial.id, body) : await api.checkins.create(body);
      onSaved(saved, editing);
    } catch (err) {
      if (err.errors?.length) setErrors(Object.fromEntries(err.errors.map((x) => [x.field, x.message])));
      setBanner(err.message);
    } finally {
      setSaving(false);
    }
  };

  const cancel = () => {
    if (dirty) setConfirmDiscard(true);
    else onClose();
  };

  const input = (err) => `w-full rounded-md border px-2.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#f26522]/60 ${err ? 'border-rose-400' : 'border-slate-300'}`;

  return (
    <Portal>
    <div className="fixed inset-0 z-[60] flex items-start sm:items-center justify-center bg-slate-900/50 p-3 overflow-y-auto" role="dialog" aria-modal="true" aria-labelledby="chk-form-title">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-xl my-6">
        <div className="flex items-center justify-between gap-3 px-5 py-4 border-b border-slate-200">
          <h2 id="chk-form-title" className="min-w-0 font-bold text-[#0d2a44] flex items-center gap-2 [overflow-wrap:anywhere]">
            <CalendarCheck className="w-5 h-5 shrink-0 text-[#f26522]" /> {editing ? `Edit ${initial.code}` : 'Create Check-In'}
          </h2>
          <button onClick={cancel} aria-label="Close" className="p-1 rounded hover:bg-slate-100"><X className="w-5 h-5" /></button>
        </div>

        <div className="px-5 py-4 space-y-4">
          {banner && <div className="rounded-md border border-rose-200 bg-rose-50 text-rose-700 text-sm px-3 py-2">{banner}</div>}

          <Field label="Check-In Type" required error={errors.type_code} htmlFor="chk-type">
            <Select id="chk-type" value={form.type_code} onChange={(e) => pickType(e.target.value)} className={input(errors.type_code)}>
              <option value="">Select type…</option>
              {lookups.types.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}
            </Select>
          </Field>

          <Field label="Check-In Date" required error={errors.checkin_date} htmlFor="chk-date"
                 hint="The date on which the check-in is initiated or scheduled.">
            <input id="chk-date" type="date" value={form.checkin_date} onChange={(e) => set('checkin_date', e.target.value)} className={input(errors.checkin_date)} />
          </Field>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Period Start Date" required error={errors.period_start} htmlFor="chk-ps">
              <input id="chk-ps" type="date" value={form.period_start} max={form.period_end || undefined}
                     onChange={(e) => set('period_start', e.target.value)} className={input(errors.period_start)} />
            </Field>
            <Field label="Period End Date" required error={errors.period_end} htmlFor="chk-pe">
              <input id="chk-pe" type="date" value={form.period_end} min={form.period_start || undefined}
                     onChange={(e) => set('period_end', e.target.value)} className={input(errors.period_end)} />
            </Field>
          </div>

          <Field label="Assign To" required error={errors.assignee_ids} htmlFor="chk-assign"
                 hint="Search by employee name, email address or employee ID.">
            <PeoplePicker id="chk-assign" multi people={lookups.people} value={form.assignee_ids}
                          onChange={(v) => set('assignee_ids', v)} placeholder="Select people…" error={errors.assignee_ids} />
          </Field>

          <div className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
            <div className="min-w-0">
              <p className="text-sm font-bold text-slate-800">Accepting Responses</p>
              <p className="text-[11px] text-slate-500">
                {form.accepting ? 'Assignees can add, edit and submit responses.' : 'Check-in will be Closed; assignees get view-only access.'}
              </p>
            </div>
            <button type="button" role="switch" aria-checked={form.accepting} aria-label="Accepting Responses"
                    onClick={() => set('accepting', !form.accepting)}
                    className={`relative shrink-0 w-11 h-6 rounded-full transition ${form.accepting ? 'bg-emerald-500' : 'bg-slate-300'}`}>
              <span className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white shadow transition-transform ${form.accepting ? 'translate-x-5' : ''}`} />
            </button>
          </div>
        </div>

        <div className="flex justify-end gap-2 px-5 py-3 border-t border-slate-200 bg-slate-50 rounded-b-xl">
          <button onClick={cancel} className="px-4 py-2 text-sm font-semibold rounded-md border border-slate-300 bg-white hover:bg-slate-100">Cancel</button>
          <button onClick={submit} disabled={saving}
                  className="px-4 py-2 text-sm font-bold rounded-md bg-[#f26522] text-white hover:bg-[#d9551a] disabled:opacity-60 flex items-center gap-2">
            {saving && <Loader2 className="w-4 h-4 animate-spin" />} {editing ? 'Save Changes' : 'Create Check-In'}
          </button>
        </div>
      </div>
      {confirmDiscard && (
        <ConfirmDialog title="Discard Changes?" tone="warning" confirmLabel="Discard" cancelLabel="Keep Editing"
                       message="You have unsaved changes. If you close this form, they will be lost."
                       onCancel={() => setConfirmDiscard(false)} onConfirm={onClose} />
      )}
    </div>
    </Portal>
  );
}
