import React, { useEffect, useMemo, useRef, useState } from 'react';
import { X, ClipboardList, Layers, Users, Paperclip, UploadCloud, FileText, Trash2, AlertTriangle, Loader2, CheckCircle2 } from 'lucide-react';
import { Button } from '../ui';
import { api } from '../../services/api';
import { PeoplePicker, fmtSize } from './shared';
import Select from '../ui/Select';

const EMPTY = {
  name: '', status: 'TODO', priority: '', description: '', function_code: '', reference_code: '', target_date: '',
  follow_up: '', accountable_id: '', responsible_ids: [], coowner_ids: [],
};
const MSG = {
  required: 'This field is required.',
  pastDate: 'Target Date cannot be earlier than today.',
  type: 'This file type is not supported.',
  size: 'The selected file exceeds the maximum allowed size.',
  uploading: 'Please wait for all attachments to finish uploading.',
  busy: 'Your task is already being created. Please wait.',
  discard: 'You have unsaved changes. Do you want to discard them?',
};
const todayIso = () => new Date().toLocaleDateString('en-CA');
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);
const inputCls = (err) => `w-full rounded-md border text-sm px-3 py-2 bg-white text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#f26522]/60 focus:border-[#f26522] disabled:bg-slate-50 ${err ? 'border-rose-400 bg-rose-50/40' : 'border-slate-300'}`;

function Field({ label, htmlFor, required, error, hint, children, span }) {
  return (
    <div className={span ? 'sm:col-span-2' : ''}>
      <label htmlFor={htmlFor} className="block text-[11px] font-bold text-slate-500 mb-1">
        {label} {required && <span className="text-rose-500" aria-hidden>*</span>}
      </label>
      {children}
      {error ? <p role="alert" className="mt-1 text-[11px] font-medium text-rose-600">{error}</p>
        : hint ? <p className="mt-1 text-[11px] text-slate-400">{hint}</p> : null}
    </div>
  );
}

function Section({ icon: Icon, title, children }) {
  return (
    <fieldset className="rounded-xl border border-slate-200 bg-white">
      <legend className="sr-only">{title}</legend>
      <div className="flex items-center gap-2 px-4 py-2.5 border-b border-slate-100 bg-slate-50/70 rounded-t-xl">
        <Icon className="w-4 h-4 text-[#f26522]" aria-hidden />
        <h4 className="text-xs font-extrabold text-[#0d2a44]">{title}</h4>
      </div>
      <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-3">{children}</div>
    </fieldset>
  );
}

export default function TaskFormModal({ open, mode = 'create', task, parent, lookups, onClose, onSaved }) {
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [files, setFiles] = useState([]); // {key, file, name, size, progress, status: uploading|done|error, id, error}
  const [saving, setSaving] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [drag, setDrag] = useState(false);
  const initial = useRef(EMPTY);
  const requestKey = useRef(newKey());
  const nameRef = useRef(null);
  const fileRef = useRef(null);
  const isEdit = mode === 'edit';

  useEffect(() => {
    if (!open) return;
    let f = { ...EMPTY };
    if (isEdit && task) {
      f = {
        name: task.name, status: task.status, priority: task.priority || '', description: task.description || '',
        function_code: task.function_code, reference_code: task.reference_code || '', target_date: task.target_date || '',
        follow_up: task.follow_up, accountable_id: task.accountable.id,
        responsible_ids: task.responsible.map((p) => p.id), coowner_ids: task.coowners.map((p) => p.id),
      };
    } else if (parent) {
      f = { ...f, function_code: parent.function_code, reference_code: parent.reference_code || '',
            follow_up: parent.follow_up, priority: parent.priority || '', accountable_id: lookups?.me?.id || '' };
    } else {
      f = { ...f, accountable_id: lookups?.me?.id || '' };
    }
    setForm(f);
    initial.current = f;
    setErrors({});
    setFormError('');
    setFiles([]);
    setSaving(false);
    requestKey.current = newKey();
    setTimeout(() => nameRef.current?.focus(), 50);
  }, [open, isEdit, task, parent, lookups]);

  const dirty = useMemo(() => JSON.stringify(form) !== JSON.stringify(initial.current) || files.length > 0, [form, files]);
  const refs = useMemo(() => (lookups?.references || []).filter((r) => !r.function_code || r.function_code === form.function_code),
    [lookups, form.function_code]);
  const people = lookups?.people || [];
  const att = lookups?.attachments || { extensions: [], max_mb: 20, max_count: 10 };
  const existingCount = isEdit ? task?.attachments?.length || 0 : 0;

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') requestClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  if (!open) return null;

  const set = (k, v) => {
    setForm((f) => {
      const next = { ...f, [k]: v };
      if (k === 'function_code' && f.reference_code) {
        const ref = (lookups?.references || []).find((r) => r.code === f.reference_code);
        if (ref?.function_code && ref.function_code !== v) next.reference_code = '';
      }
      return next;
    });
    setErrors((e) => ({ ...e, [k]: undefined }));
  };

  const requestClose = () => {
    if (saving) return;
    if (dirty) setConfirmDiscard(true);
    else discard();
  };

  const discard = () => {
    files.filter((f) => f.id).forEach((f) => api.actions.removeAttachment(f.id).catch(() => {}));
    setConfirmDiscard(false);
    onClose();
  };

  const addFiles = (list) => {
    const incoming = Array.from(list || []);
    const room = att.max_count - existingCount - files.length;
    incoming.slice(0, Math.max(0, room)).forEach((file) => {
      const key = newKey();
      const ext = file.name.split('.').pop().toLowerCase();
      const base = { key, file, name: file.name, size: file.size, progress: 0 };
      if (!att.extensions.includes(ext)) { setFiles((fs) => [...fs, { ...base, status: 'error', error: MSG.type }]); return; }
      if (file.size > att.max_mb * 1024 * 1024) { setFiles((fs) => [...fs, { ...base, status: 'error', error: MSG.size }]); return; }
      setFiles((fs) => [...fs, { ...base, status: 'uploading' }]);
      api.actions.upload(file, (p) => setFiles((fs) => fs.map((x) => (x.key === key ? { ...x, progress: p } : x))))
        .then((res) => setFiles((fs) => fs.map((x) => (x.key === key ? { ...x, status: 'done', progress: 100, id: res.id } : x))))
        .catch((e) => setFiles((fs) => fs.map((x) => (x.key === key ? { ...x, status: 'error', error: e.message } : x))));
    });
    if (incoming.length > room) setErrors((e) => ({ ...e, attachments: `A task can have at most ${att.max_count} attachments.` }));
  };

  const removeFile = (f) => {
    if (f.id) api.actions.removeAttachment(f.id).catch(() => {});
    setFiles((fs) => fs.filter((x) => x.key !== f.key));
  };

  const validate = () => {
    const e = {};
    if (!form.name.trim()) e.name = MSG.required;
    else if (form.name.trim().length > 150) e.name = 'Task Name must be at most 150 characters.';
    if (!form.description.trim()) e.description = MSG.required;
    else if (form.description.length > 2000) e.description = 'Description must be at most 2000 characters.';
    if (!form.function_code) e.function_code = MSG.required;
    if (!form.follow_up) e.follow_up = MSG.required;
    if (!form.accountable_id) e.accountable_id = MSG.required;
    const dateChanged = !isEdit || form.target_date !== (task?.target_date || '');
    if (form.target_date && dateChanged && !lookups?.allow_past_target_date && form.target_date < todayIso()) e.target_date = MSG.pastDate;
    if (files.some((f) => f.status === 'uploading')) e.attachments = MSG.uploading;
    return e;
  };

  const submit = async (ev) => {
    ev.preventDefault();
    if (saving) { setFormError(MSG.busy); return; }
    const e = validate();
    if (Object.keys(e).length) {
      setErrors(e);
      setFormError(e.attachments === MSG.uploading && Object.keys(e).length === 1 ? MSG.uploading : 'Please correct the highlighted fields.');
      document.getElementById(`at-${Object.keys(e)[0]}`)?.focus();
      return;
    }
    setSaving(true);
    setFormError('');
    const body = {
      ...form, priority: form.priority || null, reference_code: form.reference_code || null, target_date: form.target_date || null,
      attachment_ids: files.filter((f) => f.status === 'done').map((f) => f.id),
    };
    try {
      const saved = isEdit
        ? await api.actions.update(task.id, body)
        : await api.actions.create({ ...body, parent_id: parent?.id || null, request_key: requestKey.current });
      onSaved(saved, isEdit ? 'updated' : parent ? 'subtask' : 'created');
    } catch (err) {
      const fe = {};
      (err.errors || []).forEach((x) => { fe[x.field] = x.message; });
      setErrors(fe);
      setFormError(err.message || 'Task could not be created. Please try again.');
      setSaving(false);
    }
  };

  const title = isEdit ? `Edit ${task?.task_code}` : parent ? 'Add Sub Task' : 'Create Task';
  const err = (k) => errors[k];

  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/60 flex items-center justify-center p-3" role="dialog" aria-modal="true" aria-labelledby="at-title">
      <form onSubmit={submit} noValidate className="bg-slate-50 rounded-2xl shadow-2xl w-full max-w-3xl max-h-[94vh] flex flex-col overflow-hidden">
        <div className="bg-[#0d2a44] text-white px-4 sm:px-6 py-4 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id="at-title" className="font-bold text-lg [overflow-wrap:anywhere]">{title}</h3>
            <p className="text-xs text-slate-300 [overflow-wrap:anywhere]">
              {parent ? `Sub-task of ${parent.task_code} · ${parent.name}` : isEdit ? task?.name : 'Create and assign a task for tracking and follow-up'}
            </p>
          </div>
          <button type="button" onClick={requestClose} aria-label="Close" className="p-1.5 rounded-md text-slate-300 hover:text-white hover:bg-white/10 shrink-0">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-3 sm:p-5 space-y-4">
          {formError && (
            <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
              <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" /> {formError}
            </div>
          )}

          <Section icon={ClipboardList} title="Task Details">
            <Field label="Task Name" htmlFor="at-name" required error={err('name')} span>
              <input id="at-name" ref={nameRef} maxLength={150} value={form.name} onChange={(e) => set('name', e.target.value)}
                     placeholder="Concise task title" className={inputCls(err('name'))} aria-invalid={!!err('name')} />
            </Field>
            {lookups?.can_set_status && !isEdit && (
              <Field label="Status" htmlFor="at-status" error={err('status')} hint="New tasks normally start in To Do">
                <Select id="at-status" value={form.status} onChange={(e) => set('status', e.target.value)} className={inputCls(err('status'))}>
                  {(lookups?.statuses || []).map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
                </Select>
              </Field>
            )}
            <Field label="Priority" htmlFor="at-priority" error={err('priority')}>
              <Select id="at-priority" value={form.priority} onChange={(e) => set('priority', e.target.value)} className={inputCls(err('priority'))}>
                <option value="">Select priority</option>
                {(lookups?.priorities || []).map((p) => <option key={p.code} value={p.code}>{p.label}</option>)}
              </Select>
            </Field>
            <Field label="Description" htmlFor="at-description" required error={err('description')} span
                   hint={`${form.description.length}/2000`}>
              <textarea id="at-description" rows={4} maxLength={2000} value={form.description}
                        onChange={(e) => set('description', e.target.value)}
                        placeholder="Detailed action, expected outcome and relevant context"
                        className={inputCls(err('description'))} aria-invalid={!!err('description')} />
            </Field>
          </Section>

          <Section icon={Layers} title="Classification and Timing">
            <Field label="Function" htmlFor="at-function_code" required error={err('function_code')}>
              <Select id="at-function_code" value={form.function_code} onChange={(e) => set('function_code', e.target.value)}
                      className={inputCls(err('function_code'))} aria-invalid={!!err('function_code')}>
                <option value="">Select function</option>
                {(lookups?.functions || []).map((f) => <option key={f.code} value={f.code}>{f.name}</option>)}
              </Select>
            </Field>
            <Field label="Reference" htmlFor="at-reference_code" error={err('reference_code')}>
              <Select id="at-reference_code" value={form.reference_code} onChange={(e) => set('reference_code', e.target.value)}
                      className={inputCls(err('reference_code'))}>
                <option value="">None</option>
                {refs.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
              </Select>
            </Field>
            <Field label="Target Date" htmlFor="at-target_date" error={err('target_date')}>
              <input id="at-target_date" type="date" value={form.target_date}
                     min={lookups?.allow_past_target_date ? undefined : todayIso()}
                     onChange={(e) => set('target_date', e.target.value)} className={inputCls(err('target_date'))} />
            </Field>
            <Field label="Follow-Up" htmlFor="at-follow_up" required error={err('follow_up')} hint="Reminder emails are sent at this frequency">
              <Select id="at-follow_up" value={form.follow_up} onChange={(e) => set('follow_up', e.target.value)}
                      className={inputCls(err('follow_up'))} aria-invalid={!!err('follow_up')}>
                <option value="">Select follow-up</option>
                {(lookups?.follow_ups || []).map((f) => <option key={f.code} value={f.code}>{f.label}</option>)}
              </Select>
            </Field>
          </Section>

          <Section icon={Users} title="People">
            <Field label="Accountable" htmlFor="at-accountable_id" required error={err('accountable_id')} hint="One person ultimately accountable">
              <PeoplePicker id="at-accountable_id" people={people} value={form.accountable_id} error={err('accountable_id')}
                            onChange={(v) => set('accountable_id', v)} placeholder="Select accountable person" />
            </Field>
            <Field label="Responsible" htmlFor="at-responsible_ids" error={err('responsible_ids')} hint="People executing the task">
              <PeoplePicker id="at-responsible_ids" multi people={people} value={form.responsible_ids}
                            onChange={(v) => set('responsible_ids', v)} placeholder="Select responsible people" />
            </Field>
            <Field label="Co-Owner" htmlFor="at-coowner_ids" error={err('coowner_ids')} span>
              <PeoplePicker id="at-coowner_ids" multi people={people} value={form.coowner_ids}
                            onChange={(v) => set('coowner_ids', v)} placeholder="Select co-owners" />
            </Field>
          </Section>

          <Section icon={Paperclip} title="Attachments">
            <div className="sm:col-span-2">
              <div
                id="at-attachments"
                role="button"
                tabIndex={0}
                aria-label="Upload attachments"
                onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && fileRef.current?.click()}
                onClick={() => fileRef.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files); }}
                className={`cursor-pointer rounded-lg border-2 border-dashed p-5 text-center transition ${drag ? 'border-[#f26522] bg-orange-50' : 'border-slate-300 hover:border-[#f26522]'} ${err('attachments') ? 'border-rose-400' : ''}`}
              >
                <input ref={fileRef} type="file" multiple hidden accept={att.extensions.map((x) => `.${x}`).join(',')}
                       onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
                <UploadCloud className="w-7 h-7 mx-auto text-[#f26522]" aria-hidden />
                <p className="text-sm text-slate-600 mt-1"><strong className="text-[#0d2a44]">Click to upload</strong> or drag and drop</p>
                <p className="text-[11px] text-slate-400 [overflow-wrap:anywhere]">{att.extensions.map((x) => x.toUpperCase()).join(', ')} · max {att.max_mb} MB each · up to {att.max_count} files</p>
              </div>
              {err('attachments') && <p role="alert" className="mt-1 text-[11px] font-medium text-rose-600">{err('attachments')}</p>}
              {files.length > 0 && (
                <ul className="mt-3 space-y-2">
                  {files.map((f) => (
                    <li key={f.key} className={`flex items-center gap-3 rounded-lg border px-3 py-2 text-sm ${f.status === 'error' ? 'border-rose-200 bg-rose-50' : 'border-slate-200 bg-white'}`}>
                      <FileText className="w-4 h-4 text-slate-400 shrink-0" aria-hidden />
                      <div className="flex-1 min-w-0">
                        <p className="truncate font-semibold text-slate-700" title={f.name}>{f.name} <span className="font-normal text-slate-400">· {fmtSize(f.size)}</span></p>
                        {f.status === 'uploading' && (
                          <div className="h-1.5 rounded bg-slate-100 mt-1 overflow-hidden"><div className="h-full bg-[#f26522] transition-all" style={{ width: `${f.progress}%` }} /></div>
                        )}
                        {f.status === 'error' && <p className="text-[11px] text-rose-600">{f.error}</p>}
                      </div>
                      {f.status === 'uploading' && <Loader2 className="w-4 h-4 animate-spin text-[#f26522]" aria-label="Uploading" />}
                      {f.status === 'done' && <CheckCircle2 className="w-4 h-4 text-emerald-600" aria-label="Uploaded" />}
                      <button type="button" onClick={() => removeFile(f)} aria-label={`Remove ${f.name}`} className="shrink-0 p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Section>
        </div>

        <div className="border-t border-slate-200 bg-white px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-[11px] text-slate-400"><span className="text-rose-500">*</span> Mandatory fields</p>
          <div className="flex flex-wrap justify-end gap-2 ml-auto">
            <Button variant="secondary" onClick={requestClose} disabled={saving}>Cancel</Button>
            <Button type="submit" loading={saving}>{isEdit ? 'Save Changes' : parent ? 'Add Sub Task' : 'Create'}</Button>
          </div>
        </div>
      </form>

      {confirmDiscard && (
        <div className="fixed inset-0 z-[60] bg-slate-900/40 flex items-center justify-center p-4" role="alertdialog" aria-modal="true" aria-labelledby="at-discard">
          <div className="bg-white rounded-xl shadow-2xl p-5 w-full max-w-sm">
            <h4 id="at-discard" className="font-bold text-[#0d2a44]">Discard Changes?</h4>
            <p className="text-sm text-slate-600 mt-1">{MSG.discard}</p>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setConfirmDiscard(false)} autoFocus>Keep Editing</Button>
              <Button variant="danger" onClick={discard}>Discard</Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
