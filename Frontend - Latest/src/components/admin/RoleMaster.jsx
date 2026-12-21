import React, { useEffect, useState } from 'react';
import { UserCog, Plus, Pencil, Trash2, Lock, Users, Loader2, ShieldCheck } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts } from '../kpilib/common';
import Select from '../ui/Select';
import { desigCode } from '../../lib/designation';
import { DataTable, Column } from '../ui/DataTable';

/**
 * Role Master (Setup, Admin only): create and manage the access roles (Leadership, Functional Admin, User ...).
 * A role decides which modules a person opens and what they may do; those boxes are set in Module Access Master.
 * A new role can start as a copy of an existing one. Built-in roles cannot be deleted; Admin cannot be changed.
 */
const BLANK = { name: '', code: '', description: '', rank: 100, is_active: true, copy_from: '' };

export default function RoleMaster() {
  const [roles, setRoles] = useState(null);
  const [error, setError] = useState(null);
  const [edit, setEdit] = useState(null);       // null | {…form, existing?: code}
  const [busy, setBusy] = useState(false);
  const [people, setPeople] = useState(null);   // {role, users}
  const [toast, toasts] = useToasts();

  const load = () => api.req('GET', '/role-master').then((r) => { setRoles(r.roles); setError(null); })
    .catch((e) => setError(e.message || 'Could not load roles'));
  useEffect(() => { load(); }, []);

  const save = async () => {
    setBusy(true);
    try {
      const body = { name: edit.name, description: edit.description, rank: Number(edit.rank) || 100, is_active: edit.is_active };
      if (edit.existing) {
        await api.req('PUT', `/role-master/${edit.existing}`, body);
        toast('success', 'Role saved', edit.name);
      } else {
        await api.req('POST', '/role-master', { ...body, code: edit.code || null, copy_from: edit.copy_from || null });
        toast('success', 'Role created', `${edit.name} can now be given modules in Module Access Master.`);
      }
      setEdit(null);
      await load();
    } catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };

  const remove = async (r) => {
    if (!window.confirm(`Delete the role "${r.name}"? Its menu and permission settings are removed. This cannot be undone.`)) return;
    try { await api.req('DELETE', `/role-master/${r.code}`); toast('success', 'Role deleted', r.name); await load(); }
    catch (e) { toast('error', 'Not deleted', e.message); }
  };

  // people of a role, 30 at a time; the dialog opens at once and the search waits for a pause in typing
  const fetchPeople = async (r, q, offset, keep) => {
    try {
      const x = await api.req('GET', `/role-master/${r.code}/users?q=${encodeURIComponent(q)}&offset=${offset}&limit=30`);
      setPeople((p) => (p && p.role.code === r.code && p.q === q ? { ...p, users: keep ? [...(p.users || []), ...x.users] : x.users, more: x.more, busy: false } : p));
    } catch (e) { setPeople(null); toast('error', 'Could not load', e.message); }
  };
  const showPeople = (r) => { setPeople({ role: r, users: null, q: '', asked: '', more: false, busy: true }); fetchPeople(r, '', 0, false); };
  useEffect(() => {
    if (!people) return undefined;
    const t = setTimeout(() => { if (people.q !== people.asked) { setPeople((p) => p && { ...p, asked: p.q, users: null }); fetchPeople(people.role, people.q, 0, false); } }, 250);
    return () => clearTimeout(t);
  }, [people?.q]); // eslint-disable-line

  if (error) return <Card title="Roles"><p className="text-sm text-rose-700">{error}</p></Card>;
  if (!roles) return <div className="p-8 text-slate-500 flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading roles…</div>;

  return (
    <div className="space-y-4">
      {toasts}
      <Card
        title="Roles"
        icon={UserCog}
        actions={<Btn kind="primary" icon={Plus} onClick={() => setEdit({ ...BLANK })}>New Role</Btn>}
      >
        <p className="text-sm text-slate-600 mb-3">
          Roles decide who sees which modules. Create a role here, then tick its modules and permissions in <b>Module Access Master</b>,
          and give it to people in Employee Master. A lower rank number is more privileged (it picks a person's main role when they hold several).
        </p>
        <DataTable value={roles} dataKey="code" className="text-sm" label="roles" rowClassName={() => 'align-top'}>
          <Column header="Role" sortable field="name" bodyClassName="py-2 pr-3" body={(r) => (
            <>
              <div className="font-semibold text-[#0d2a44] flex items-center gap-1.5">
                {r.name}{r.locked && <Lock className="w-3.5 h-3.5 text-slate-400" title="Cannot be changed" />}
                {r.built_in && !r.locked && <span className="text-[10px] font-medium rounded bg-slate-100 text-slate-600 px-1.5 py-0.5">Built-In</span>}
              </div>
              {r.description && <div className="text-xs text-slate-500 max-w-md break-words">{r.description}</div>}
            </>
          )} />
          <Column header="Code" sortable field="code" bodyClassName="pr-3 font-mono text-xs" />
          <Column header="Rank" sortable field="rank" bodyClassName="pr-3" />
          <Column header="People" sortable field="users" bodyClassName="pr-3" body={(r) => (
            <button type="button" className="inline-flex items-center gap-1 text-[#f26522] hover:underline" onClick={() => showPeople(r)}>
              <Users className="w-3.5 h-3.5" />{r.users}
            </button>
          )} />
          <Column header="Modules" sortable field="modules" bodyClassName="pr-3" />
          <Column header="Status" sortable field="is_active" bodyClassName="pr-3" body={(r) => (
            <span className={`text-xs rounded-full px-2 py-0.5 ${r.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-200 text-slate-600'}`}>{r.is_active ? 'Active' : 'Inactive'}</span>
          )} />
          <Column header="" bodyClassName="text-right whitespace-nowrap" body={(r) => (
            !r.locked && (
              <>
                <Btn small icon={Pencil} onClick={() => setEdit({ name: r.name, code: r.code, description: r.description || '', rank: r.rank, is_active: r.is_active, existing: r.code })}>Edit</Btn>{' '}
                {!r.built_in && <Btn small icon={Trash2} onClick={() => remove(r)}>Delete</Btn>}
              </>
            )
          )} />
        </DataTable>
      </Card>

      {edit && (
        <Modal
          title={edit.existing ? `Edit Role — ${edit.name}` : 'New Role'}
          onClose={() => setEdit(null)}
          footer={<><Btn onClick={() => setEdit(null)}>Cancel</Btn><Btn kind="primary" icon={ShieldCheck} busy={busy} disabled={!edit.name.trim()} onClick={save}>{edit.existing ? 'Save' : 'Create Role'}</Btn></>}
        >
          <div className="space-y-3">
            <Field label="Role Name" required>
              <input className={inputCls(false)} value={edit.name} placeholder="e.g. Leadership" onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
            </Field>
            <Field label="Code" hint={edit.existing ? 'The code cannot be changed.' : 'Leave empty to make it from the name (LEADERSHIP, FUNCTIONAL_ADMIN …).'}>
              <input className={inputCls(false, !!edit.existing)} disabled={!!edit.existing} value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} />
            </Field>
            <Field label="What This Role Is For">
              <textarea className={inputCls(false)} rows={2} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
            </Field>
            <Field label="Rank" hint="Lower is more privileged. Admin is 1.">
              <input type="number" min={1} max={1000} className={inputCls(false)} value={edit.rank} onChange={(e) => setEdit({ ...edit, rank: e.target.value })} />
            </Field>
            {!edit.existing && (
              <Field label="Start From" hint="Copies the menu and permissions of that role; you can change them later in Module Access Master.">
                <Select className={inputCls(false)} value={edit.copy_from} onChange={(e) => setEdit({ ...edit, copy_from: e.target.value })}>
                  <option value="">Nothing (no modules yet)</option>
                  {roles.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
                </Select>
              </Field>
            )}
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} /> Active
            </label>
          </div>
        </Modal>
      )}

      {people && (
        <Modal title={`People with the Role ${people.role.name}`} onClose={() => setPeople(null)} footer={<Btn onClick={() => setPeople(null)}>Close</Btn>}>
          {people.role.users > 30 && (
            <input className={`${inputCls(false)} mb-3`} placeholder="Search name or employee code" value={people.q}
              onChange={(e) => setPeople({ ...people, q: e.target.value })} />
          )}
          {!people.users ? <Loader2 className="w-4 h-4 animate-spin" /> : !people.users.length ? <p className="text-sm text-slate-500">Nobody found.</p> : (
            <>
              <ul className="text-sm divide-y">
                {people.users.map((u) => (
                  <li key={u.code} className="py-1.5"><b>{u.name}</b> <span className="text-slate-500">{u.code} · {desigCode(u.designation) || '–'} · {u.project || 'All projects'}</span></li>
                ))}
              </ul>
              {people.more && <div className="pt-3"><Btn small onClick={() => fetchPeople(people.role, people.q, people.users.length, true)}>Show More</Btn></div>}
            </>
          )}
        </Modal>
      )}
    </div>
  );
}
