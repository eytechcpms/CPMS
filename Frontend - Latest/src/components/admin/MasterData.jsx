import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ListTree, Plus, Pencil, Trash2, Loader2, Search, Power, Save, Users, FileSpreadsheet } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts } from '../kpilib/common';
import Select from '../ui/Select';
import { DataTable, Column } from '../ui/DataTable';

/**
 * Master Data (Setup): the HR lists employee details are picked from (Department, Sub-department, Job Role,
 * Designation, Grade, Project, State, Branch, Sub Branch, Region, Prefix, Gender ...). One tab per list; each value
 * can be added, edited, deactivated or deleted. A rename is carried to every employee who has the value; a value in
 * use, or with values under it, can only be deactivated. The employee upload's drop-downs and checks read these lists.
 */
const BLANK = { name: '', code: '', parent_id: '', system_role: '', description: '', sort_order: 0, is_active: true };

export default function MasterData() {
  const [meta, setMeta] = useState(null);          // { lists, can_manage, system_roles }
  const [error, setError] = useState(null);
  const [kind, setKind] = useState('department');
  const [data, setData] = useState(null);          // { items, parents }
  const [q, setQ] = useState('');
  const [showInactive, setShowInactive] = useState(true);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toast, toasts] = useToasts();

  const loadMeta = useCallback(() => api.req('GET', '/master-data').then((m) => { setMeta(m); setError(null); })
    .catch((e) => setError(e.message || 'Could not load Master Data')), []);
  const loadKind = useCallback((k) => {
    setData(null);
    return api.req('GET', `/master-data/${k}`).then(setData)
      .catch((e) => setData({ items: [], parents: [], error: e.message || 'Could not load this list' }));
  }, []);
  useEffect(() => { loadMeta(); }, [loadMeta]);
  useEffect(() => { loadKind(kind); setQ(''); }, [kind, loadKind]);

  const list = meta?.lists?.find((l) => l.key === kind);
  const groups = useMemo(() => {
    const g = [];
    (meta?.lists || []).forEach((l) => {
      const last = g[g.length - 1];
      if (last && last.name === l.group) last.lists.push(l); else g.push({ name: l.group, lists: [l] });
    });
    return g;
  }, [meta]);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data?.items || []).filter((r) => (showInactive || r.is_active)
      && (!needle || [r.name, r.code, r.parent, r.system_role, r.description].some((s) => String(s || '').toLowerCase().includes(needle))));
  }, [data, q, showInactive]);
  const roleName = Object.fromEntries((meta?.system_roles || []).map((r) => [r.code, r.name]));

  const refresh = async () => { await Promise.all([loadKind(kind), loadMeta()]); };
  const save = async () => {
    setBusy(true);
    try {
      const body = { ...edit, sort_order: Number(edit.sort_order) || 0, parent_id: edit.parent_id || null, system_role: edit.system_role || null };
      if (edit.id) {
        const r = await api.req('PUT', `/master-data/${kind}/${edit.id}`, body);
        toast('success', 'Saved', r.employees_renamed ? `${r.name}: changed for ${r.employees_renamed} employee(s) too.` : r.name);
      } else {
        await api.req('POST', `/master-data/${kind}`, body);
        toast('success', 'Added', `${edit.name} is now in the ${list?.label} list.`);
      }
      setEdit(null);
      await refresh();
    } catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };
  const toggle = async (r) => {
    try {
      await api.req('PUT', `/master-data/${kind}/${r.id}`, { name: r.name, code: r.code, parent_id: r.parent_id, system_role: r.system_role, description: r.description, sort_order: r.sort_order, is_active: !r.is_active });
      toast('success', r.is_active ? 'Deactivated' : 'Activated', r.is_active ? `${r.name} is no longer offered for new uploads.` : r.name);
      await refresh();
    } catch (e) { toast('error', 'Not changed', e.message); }
  };
  const remove = async (r) => {
    if (!window.confirm(`Delete "${r.name}" from the ${list?.label} list? This cannot be undone.`)) return;
    try { await api.req('DELETE', `/master-data/${kind}/${r.id}`); toast('success', 'Deleted', r.name); await refresh(); }
    catch (e) { toast('error', 'Not deleted', e.message); }
  };

  if (error) return <div className="p-4 sm:p-6"><Card title="Master Data"><p className="text-sm text-rose-700">{error}</p></Card></div>;
  if (!meta) return <div className="p-8 text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading Master Data…</div>;
  const manage = meta.can_manage;

  return (
    <div className="p-4 sm:p-6 space-y-4">
      {toasts}
      <div className="flex flex-col lg:flex-row gap-4 items-start">
        {/* The lists, grouped; a drop-down on a phone */}
        <nav aria-label="Master lists" className="w-full lg:w-60 shrink-0 rounded-xl border border-slate-200 bg-white p-2 lg:sticky lg:top-4">
          <div className="lg:hidden p-1">
            <Select className={inputCls(false)} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Master list">
              {meta.lists.map((l) => <option key={l.key} value={l.key}>{`${l.group} · ${l.label} (${l.active})`}</option>)}
            </Select>
          </div>
          <div className="hidden lg:block">
            {groups.map((g) => (
              <div key={g.name} className="mb-2 last:mb-0">
                <div className="px-2 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">{g.name}</div>
                {g.lists.map((l) => (
                  <button key={l.key} type="button" onClick={() => setKind(l.key)} aria-current={l.key === kind ? 'page' : undefined}
                    className={`w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-sm text-left transition ${l.key === kind ? 'bg-[#0d2a44] text-white font-semibold' : 'text-slate-700 hover:bg-slate-100'}`}>
                    <span className="truncate">{l.label}</span>
                    <span className={`text-[11px] rounded-full px-1.5 ${l.key === kind ? 'bg-white/20' : 'bg-slate-100 text-slate-500'}`}>{l.active}</span>
                  </button>
                ))}
              </div>
            ))}
          </div>
        </nav>

        <div className="flex-1 min-w-0 w-full">
          <Card
            title={`${list?.label || ''} Master`}
            icon={ListTree}
            actions={(
              <div className="flex flex-wrap gap-2">
                <Btn icon={FileSpreadsheet} onClick={() => api.download('/employees/template', 'Employee_Upload_Format.xlsx')} title="The employee upload file, with drop-downs from these lists">Employee Upload Format</Btn>
                {manage && <Btn kind="primary" icon={Plus} onClick={() => setEdit({ ...BLANK, parent_id: '' })}>Add {list?.label}</Btn>}
              </div>
            )}
          >
            <p className="text-sm text-slate-600 mb-3">
              {list?.hint || `The ${list?.label} values an employee can have.`}
              {list?.parent && <> Each value belongs to a <b>{list.parent_label}</b>.</>}
              {' '}A value used by employees can be deactivated but not deleted; renaming it changes it for those employees too.
            </p>
            <div className="flex flex-wrap items-center gap-2 mb-3">
              <div className="relative flex-1 min-w-[200px] max-w-md">
                <Search className="w-4 h-4 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
                <input className={`${inputCls(false)} pl-8`} placeholder={`Search ${list?.label || ''}…`} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search values" />
              </div>
              <label className="flex items-center gap-2 text-sm text-slate-600">
                <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Show inactive
              </label>
              <span className="text-xs text-slate-500 ml-auto">{data ? `${rows.length} of ${data.items.length}` : ''}</span>
            </div>
            {!data ? (
              <div className="p-6 text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</div>
            ) : data.error ? (
              <p className="text-sm text-rose-700">{data.error}</p>
            ) : (
              <DataTable value={rows} dataKey="id" className="text-sm" label={list?.label || 'values'} exportName={`${list?.label || 'Master'}_Master`}
                emptyMessage={<div className="px-4 py-10 text-center text-slate-500">{data.items.length ? 'Nothing matches the search.' : `The ${list?.label} list is empty.${manage ? ' Add the first value.' : ''}`}</div>}>
                <Column header="Name" sortable field="name" bodyClassName="py-2 pr-3" body={(r) => (
                  <>
                    <div className="font-semibold text-[#0d2a44]">{r.name}</div>
                    {r.description && <div className="text-xs text-slate-500 max-w-md break-words">{r.description}</div>}
                  </>
                )} />
                <Column header="Code" sortable field="code" bodyClassName="pr-3 font-mono text-xs" body={(r) => r.code || <span className="text-slate-400">—</span>} />
                {list?.parent && <Column header={list.parent_label} sortable field="parent" bodyClassName="pr-3" body={(r) => r.parent || <span className="text-rose-600 text-xs">Not set</span>} />}
                {list?.has_system_role && <Column header="System Role" sortable field="system_role" exportValue={(r) => r.system_role || ''} bodyClassName="pr-3" body={(r) => (r.system_role
                  ? <span title={roleName[r.system_role]} className="text-xs font-semibold rounded bg-sky-50 text-sky-700 border border-sky-200 px-1.5 py-0.5">{r.system_role}</span>
                  : <span className="text-xs text-amber-700" title="New people with this job role get STAFF">Not set</span>)} />}
                <Column header="Employees" sortable field="used" bodyClassName="pr-3" body={(r) => <span className="inline-flex items-center gap-1 text-slate-700"><Users className="w-3.5 h-3.5 text-slate-400" />{r.used}</span>} />
                <Column header="Status" sortable field="is_active" exportValue={(r) => (r.is_active ? 'Active' : 'Inactive')} bodyClassName="pr-3" body={(r) => (
                  <span className={`text-xs rounded-full px-2 py-0.5 ${r.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-200 text-slate-600'}`}>{r.is_active ? 'Active' : 'Inactive'}</span>
                )} />
                {manage && <Column header="" bodyClassName="text-right whitespace-nowrap" body={(r) => (
                  <>
                    <Btn small icon={Pencil} onClick={() => setEdit({ ...BLANK, ...r, code: r.code || '', parent_id: r.parent_id || '', system_role: r.system_role || '', description: r.description || '' })}>Edit</Btn>{' '}
                    <Btn small icon={Power} onClick={() => toggle(r)} title={r.is_active ? 'Stop offering it for new uploads' : 'Offer it again'}>{r.is_active ? 'Deactivate' : 'Activate'}</Btn>{' '}
                    {!r.used && !r.children && <Btn small icon={Trash2} onClick={() => remove(r)}>Delete</Btn>}
                  </>
                )} />}
              </DataTable>
            )}
          </Card>
        </div>
      </div>

      {edit && (
        <Modal
          title={edit.id ? `Edit ${list?.label} — ${edit.name}` : `Add ${list?.label}`}
          onClose={() => setEdit(null)}
          footer={<><Btn onClick={() => setEdit(null)}>Cancel</Btn><Btn kind="primary" icon={Save} busy={busy}
            disabled={!edit.name.trim() || (list?.parent && !edit.parent_id) || (list?.code_required && !edit.code.trim())} onClick={save}>{edit.id ? 'Save' : 'Add'}</Btn></>}
        >
          <div className="space-y-3">
            <Field label="Name" required hint={edit.id && edit.used ? `${edit.used} employee(s) have this value; a new name is carried to them.` : undefined}>
              <input className={inputCls(false)} value={edit.name} autoFocus onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
            </Field>
            <Field label="Code" required={!!list?.code_required} hint={list?.code_required ? 'Short code, for example RJ.' : 'Optional short code.'}>
              <input className={inputCls(false)} value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} />
            </Field>
            {list?.parent && (
              <Field label={list.parent_label} required>
                <Select className={inputCls(false)} value={edit.parent_id} onChange={(e) => setEdit({ ...edit, parent_id: e.target.value })}>
                  <option value="">Pick a {list.parent_label}…</option>
                  {(data?.parents || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.is_active ? '' : ' (inactive)'}</option>)}
                </Select>
              </Field>
            )}
            {list?.has_system_role && (
              <Field label="System Role" hint="Decides the dashboards, KPIs and hierarchy level of people with this job role. Empty = STAFF for new people.">
                <Select className={inputCls(false)} value={edit.system_role} onChange={(e) => setEdit({ ...edit, system_role: e.target.value })}>
                  <option value="">Not set</option>
                  {(meta.system_roles || []).map((r) => <option key={r.code} value={r.code}>{`${r.name} (${r.code})`}</option>)}
                </Select>
              </Field>
            )}
            {kind !== 'state' && (
              <>
                <Field label="Description">
                  <textarea className={inputCls(false)} rows={2} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
                </Field>
                <Field label="Order" hint="Lower numbers come first in lists.">
                  <input type="number" className={inputCls(false)} value={edit.sort_order} onChange={(e) => setEdit({ ...edit, sort_order: e.target.value })} />
                </Field>
              </>
            )}
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} /> Active
            </label>
          </div>
        </Modal>
      )}
    </div>
  );
}
