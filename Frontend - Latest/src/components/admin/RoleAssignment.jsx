import React, { useCallback, useEffect, useState } from 'react';
import { UserCheck, Loader2, Search, Pencil, Users } from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, Modal, inputCls, useToasts } from '../kpilib/common';
import Select from '../ui/Select';
import { desigCode } from '../../lib/designation';
import { DataTable, Column, naturalSort } from '../ui/DataTable';

/**
 * Role Assignment (Setup, Admin only): decide who holds which access role. Everyone is a User by default; here the
 * Admin gives Functional Admin, Leadership, Approver, Manager (or any role made in Role Master) to a person, or to
 * many people at once. A person can hold several roles; User is always kept.
 */
const CHIP = {
  ADMIN: 'bg-rose-100 text-rose-800', FUNCTIONAL_ADMIN: 'bg-violet-100 text-violet-800', LEADERSHIP: 'bg-sky-100 text-sky-800',
  APPROVER: 'bg-amber-100 text-amber-800', MANAGER: 'bg-emerald-100 text-emerald-800', USER: 'bg-slate-100 text-slate-600',
};
const Chip = ({ code, name }) => <span className={`text-xs rounded-full px-2 py-0.5 whitespace-nowrap ${CHIP[code] || 'bg-orange-100 text-orange-800'}`}>{name || code}</span>;
const PAGE = 10;

/** First, last, and the pages around the current one, with gaps shown as …  */
const pageList = (cur, last) => {
  const keep = new Set([0, last, cur - 1, cur, cur + 1].filter((p) => p >= 0 && p <= last));
  const out = [];
  [...keep].sort((a, b) => a - b).forEach((p, i, a) => { if (i && p - a[i - 1] > 1) out.push('gap' + p); out.push(p); });
  return out;
};

export default function RoleAssignment() {
  const [roles, setRoles] = useState([]);
  const [rows, setRows] = useState(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [q, setQ] = useState('');
  const [role, setRole] = useState('');
  const [desig, setDesig] = useState('');
  const [sel, setSel] = useState(new Set());
  const [edit, setEdit] = useState(null);   // person being edited
  const [busy, setBusy] = useState(false);
  const [bulk, setBulk] = useState({ role: '', mode: 'add' });
  const [error, setError] = useState(null);
  const [toast, toasts] = useToasts();

  const [desigs, setDesigs] = useState([]);
  useEffect(() => { api.req('GET', '/role-master/designations').then((r) => setDesigs(r.designations)).catch(() => {}); }, []);
  useEffect(() => { api.req('GET', '/role-master').then((r) => setRoles(r.roles.filter((x) => x.is_active))).catch(() => {}); }, []);
  const nameOf = (c) => roles.find((r) => r.code === c)?.name || c;

  const fetchPage = useCallback((pg) => {
    const qs = new URLSearchParams({ q, role, designation: desig, offset: pg * PAGE, limit: PAGE });
    api.req('GET', `/role-master/assignments?${qs}`)
      .then((r) => { setRows(r.people); setTotal(r.total); setError(null); })
      .catch((e) => setError(e.message));
  }, [q, role, desig]);
  useEffect(() => { setPage(0); }, [q, role, desig]);          // a new search starts on page 1
  useEffect(() => {   // search waits for a pause in typing
    setRows(null); setSel(new Set());
    const t = setTimeout(() => fetchPage(page), q ? 250 : 0);
    return () => clearTimeout(t);
  }, [fetchPage, page]); // eslint-disable-line

  const refreshRow = (code, roles2) => setRows((cur) => cur && cur.map((p) => (p.code === code ? { ...p, roles: roles2 } : p)));
  const saveOne = async () => {
    setBusy(true);
    try {
      const r = await api.req('PUT', `/role-master/assignments/${edit.code}`, { roles: [...edit.picked].filter((c) => c !== 'USER') });
      refreshRow(edit.code, r.roles);
      toast('success', 'Roles saved', r.changes.length ? `${edit.name}: ${r.changes.join(' ')}` : 'No change');
      setEdit(null);
    } catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };
  const applyBulk = async () => {
    const label = nameOf(bulk.role);
    if (!window.confirm(`${bulk.mode === 'add' ? 'Give' : 'Remove'} the role "${label}" ${bulk.mode === 'add' ? 'to' : 'from'} ${sel.size} selected people?`)) return;
    setBusy(true);
    try {
      const r = await api.req('POST', '/role-master/assignments/bulk', {
        employee_codes: [...sel], add: bulk.mode === 'add' ? [bulk.role] : [], remove: bulk.mode === 'remove' ? [bulk.role] : [],
      });
      toast('success', 'Roles updated', `${r.changed} changed${r.skipped ? `, ${r.skipped} skipped` : ''}.`);
      setSel(new Set()); fetchPage(0, false);
    } catch (e) { toast('error', 'Not done', e.message); } finally { setBusy(false); }
  };
  const toggle = (c) => setSel((s) => { const n = new Set(s); n.has(c) ? n.delete(c) : n.add(c); return n; });
  const allOn = rows?.length && rows.every((p) => sel.has(p.code));

  return (
    <div className="space-y-4">
      {toasts}
      <Card title="People and Roles" icon={UserCheck}>
        <p className="text-sm text-slate-600 mb-3">
          Everyone is a <b>User</b> by default. Give a person <b>Functional Admin</b>, <b>Leadership</b>, <b>Approver</b>, <b>Manager</b> or any role from Role Master;
          they get the new menu the next time they sign in or reload. What each role can open is set in Module Access Master.
        </p>
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <div className="relative w-full sm:w-auto">
            <Search className="w-4 h-4 absolute left-2.5 top-2.5 text-slate-400" />
            <input className={`${inputCls(false)} !pl-8 !w-full sm:!w-64`} placeholder="Search name or employee code" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select className={`${inputCls(false)} !w-auto`} value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">Any role</option><option value="USER_ONLY">User only (no extra role)</option>
            {roles.filter((r) => r.code !== 'USER').map((r) => <option key={r.code} value={r.code}>Has {r.name}</option>)}
          </Select>
          <Select className={`${inputCls(false)} !w-auto`} value={desig} onChange={(e) => setDesig(e.target.value)}>
            <option value="">Any designation</option>{desigs.map((d) => <option key={d.code} value={d.code}>{desigCode(d.code)}{d.title && d.title !== d.code ? ` — ${d.title}` : ''} ({d.people})</option>)}
          </Select>
        </div>

        {sel.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 mb-3 rounded-lg border border-orange-300 bg-orange-50 px-3 py-2 text-sm">
            <b>{sel.size} selected</b>
            <Select className={`${inputCls(false)} !w-auto`} value={bulk.mode} onChange={(e) => setBulk({ ...bulk, mode: e.target.value })}>
              <option value="add">Give role</option><option value="remove">Remove role</option>
            </Select>
            <Select className={`${inputCls(false)} !w-auto`} value={bulk.role} onChange={(e) => setBulk({ ...bulk, role: e.target.value })}>
              <option value="">Choose role…</option>{roles.filter((r) => r.code !== 'USER').map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
            </Select>
            <Btn kind="primary" busy={busy} disabled={!bulk.role} onClick={applyBulk}>Apply</Btn>
            <Btn onClick={() => setSel(new Set())}>Clear</Btn>
          </div>
        )}

        {error ? <p className="text-sm text-rose-700">{error}</p> : !rows ? <Loader2 className="w-4 h-4 animate-spin" /> : !rows.length ? (
          <p className="text-sm text-slate-500 py-6 text-center">Nobody matches.</p>
        ) : (
          <div className="overflow-x-auto">
            {/* The server sends one page at a time (pager below), so sorting orders the people on this page. */}
            <DataTable value={rows} dataKey="code" pageSize={0} className="text-sm">
              <Column headerClassName="w-8" bodyClassName="py-2 pr-2"
                      header={<input type="checkbox" checked={!!allOn} onChange={() => setSel(allOn ? new Set() : new Set(rows.map((p) => p.code)))} aria-label="Select all shown" />}
                      body={(p) => <input type="checkbox" checked={sel.has(p.code)} onChange={() => toggle(p.code)} aria-label={`Select ${p.name}`} />} />
              <Column header="Person" sortable field="name" bodyClassName="pr-3" body={(p) => <><b className="text-[#0d2a44]">{p.name}</b><div className="text-xs text-slate-500">{p.code}</div></>} />
              <Column header="Designation" sortable field="designation" bodyClassName="pr-3" body={(p) => desigCode(p.designation) || '–'} />
              <Column header="Project" sortable field="project" bodyClassName="pr-3 max-w-[220px] truncate" body={(p) => <span title={p.project}>{p.project || 'All projects'}</span>} />
              <Column header="Roles" sortable sortField="roles" sortFunction={(e) => naturalSort({ data: e.data, field: (p) => p.roles.map(nameOf).join(', '), order: e.order })}
                      bodyClassName="pr-3" body={(p) => <div className="flex flex-wrap gap-1">{p.roles.map((c) => <Chip key={c} code={c} name={nameOf(c)} />)}</div>} />
              <Column header="" bodyClassName="text-right" body={(p) => <Btn small icon={Pencil} onClick={() => setEdit({ ...p, picked: new Set(p.roles) })}>Roles</Btn>} />
            </DataTable>
            {total > PAGE && (() => {
              const last = Math.ceil(total / PAGE) - 1;
              const btn = 'min-w-[2rem] px-2 py-1 rounded border text-sm';
              return (
                <div className="flex flex-wrap items-center justify-between gap-2 pt-3 text-sm">
                  <span className="text-slate-500">{page * PAGE + 1}–{Math.min((page + 1) * PAGE, total)} of {total} people</span>
                  <div className="flex flex-wrap items-center gap-1">
                    <button type="button" className={`${btn} border-slate-300 disabled:opacity-40`} disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
                    {pageList(page, last).map((p) => (typeof p === 'string' ? <span key={p} className="px-1 text-slate-400">…</span> : (
                      <button key={p} type="button" onClick={() => setPage(p)}
                        className={`${btn} ${p === page ? 'bg-[#f26522] text-white border-[#f26522]' : 'border-slate-300 hover:bg-slate-50'}`}>{p + 1}</button>
                    )))}
                    <button type="button" className={`${btn} border-slate-300 disabled:opacity-40`} disabled={page >= last} onClick={() => setPage(page + 1)}>Next</button>
                  </div>
                </div>
              );
            })()}
          </div>
        )}
      </Card>

      {edit && (
        <Modal title={`Roles of ${edit.name}`} onClose={() => setEdit(null)}
          footer={<><Btn onClick={() => setEdit(null)}>Cancel</Btn><Btn kind="primary" icon={Users} busy={busy} onClick={saveOne}>Save Roles</Btn></>}>
          <p className="text-xs text-slate-500 mb-2">{edit.code} · {desigCode(edit.designation) || '–'}. User is the default and always stays.</p>
          <ul className="divide-y">
            {roles.map((r) => {
              const isUser = r.code === 'USER';
              const on = isUser || edit.picked.has(r.code);
              return (
                <li key={r.code}>
                  <label className={`flex items-start gap-3 py-2 ${isUser ? 'opacity-70' : 'cursor-pointer'}`}>
                    <input type="checkbox" className="mt-1" checked={on} disabled={isUser}
                      onChange={() => setEdit((e) => { const n = new Set(e.picked); n.has(r.code) ? n.delete(r.code) : n.add(r.code); return { ...e, picked: n }; })} />
                    <span><b>{r.name}</b>{isUser && <span className="text-xs text-slate-500"> · default</span>}
                      {r.description && <span className="block text-xs text-slate-500">{r.description}</span>}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </Modal>
      )}
    </div>
  );
}
