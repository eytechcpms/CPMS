import React, { useEffect, useMemo, useState } from 'react';
import {
  ShieldCheck, Save, RotateCcw, Search, History, Info, Lock, Users, Link2, LayoutGrid, Grid3X3, Check, Minus,
} from 'lucide-react';
import { api } from '../../services/api';
import { Btn, Card, useToasts, fmtDateTime } from '../kpilib/common';
import StickySaveBar from '../common/StickySaveBar';
import { titleCase } from '../../lib/titleCase';
import { desigCode } from '../../lib/designation';
import { DataTable, Column, naturalSort } from '../ui/DataTable';

const sameList = (a = [], b = []) => a.length === b.length && [...a].sort().join() === [...b].sort().join();

/** Capabilities of a module that share exactly the same permissions as `key` (they are granted together). */
function linkedCaps(mod, key) {
  const perms = mod.caps[key]?.perms || [];
  if (!perms.length) return [];
  return Object.entries(mod.caps).filter(([k, c]) => k !== key && sameList(c.perms, perms)).map(([k]) => k);
}

function toggleCap(mod, current, key, on) {
  const next = new Set(current);
  const group = [key, ...linkedCaps(mod, key)];
  if (on) {
    group.forEach((k) => next.add(k));
    ['view', ...linkedCaps(mod, 'view')].forEach((k) => next.add(k));
  } else if (key === 'view' || group.includes('view')) {
    next.clear();
  } else {
    group.forEach((k) => next.delete(k));
  }
  return [...next];
}

function levelOf(mod, caps) {
  const all = Object.keys(mod.caps);
  if (!caps?.length) return 'none';
  if (all.every((k) => caps.includes(k))) return 'full';
  if (caps.length === 1 && caps[0] === 'view') return 'view';
  return 'custom';
}
const LEVEL = {
  full: ['Full', 'bg-emerald-50 text-emerald-700 border-emerald-200'],
  view: ['View Only', 'bg-sky-50 text-sky-700 border-sky-200'],
  custom: ['Custom', 'bg-amber-50 text-amber-700 border-amber-200'],
  none: ['No Access', 'bg-slate-50 text-slate-400 border-slate-200'],
};
// Sort value of an access level: no access < view only < custom (by number of rights) < full.
function accessRank(mod, caps) {
  const lv = levelOf(mod, caps);
  return lv === 'none' ? 0 : lv === 'view' ? 1 : lv === 'full' ? 1000 : 1 + caps.length;
}
// Sorts within each module category, so the category sub-headers stay together.
function sortInGroups(e, get, groups) {
  const rank = new Map(groups.map((g, i) => [g.category, i]));
  return naturalSort({ data: e.data, field: get, order: e.order })
    .sort((a, b) => rank.get(a.category) - rank.get(b.category));
}
// A group (one side-bar module) is a full-width band, so its pages read as belonging to it.
const groupHeader = (m) => <span className="block bg-slate-100 px-3 py-2 text-xs font-extrabold tracking-wide text-[#0d2a44] border-l-4 border-[#f26522]">{titleCase(m.category)}</span>;

function useGroups(modules, q) {
  return useMemo(() => {
    const out = [];
    modules.filter((m) => `${m.name} ${m.code} ${m.category}`.toLowerCase().includes(q.toLowerCase())).forEach((m) => {
      let g = out.find((x) => x.category === m.category);
      if (!g) { g = { category: m.category, items: [] }; out.push(g); }
      g.items.push(m);
    });
    return out;
  }, [modules, q]);
}

// ---------------------------------------------------------------- role editor
function RoleEditor({ data, role, draft, setDraft, onSaved, toast }) {
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const saved = data.matrix[role.code] || {};
  const state = draft || saved;
  const dirty = data.modules.filter((m) => !sameList(state[m.code], saved[m.code]));
  const groups = useGroups(data.modules, q);
  const extras = useMemo(() => {
    const s = new Map();
    data.modules.forEach((m) => Object.entries(m.caps).forEach(([k, c]) => { if (c.extra) s.set(k, c.label); }));
    return [...s.entries()];
  }, [data.modules]);
  const cols = [...data.columns, ...extras.map(([key, label]) => ({ key, label }))];
  const capsOf = (m) => (role.locked ? Object.keys(m.caps) : (state[m.code] || []));

  // Read the draft as it is NOW: a row's buttons keep the state they were drawn with (rows redraw only when their own ticks
  // change), so building the new draft from `state` here would drop the ticks just made on other modules.
  const setModule = (code, caps) => setDraft((cur) => ({ ...(cur || saved), [code]: caps }));
  const save = async () => {
    setBusy(true);
    try {
      const body = { modules: Object.fromEntries(dirty.map((m) => [m.code, state[m.code] || []])) };
      const r = await api.req('PUT', `/module-access/roles/${role.code}`, body);
      onSaved(r);
      toast('success', `${role.name} access saved`, `${r.saved.changes} module(s) changed. Users get the new access on their next page load or sign-in.`);
    } catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };

  return (
    <Card title={<span className="flex flex-wrap items-center gap-2 min-w-0 break-words">{role.name} <span className="font-mono text-[11px] text-slate-400">{role.code}</span>{role.locked && <span className="inline-flex items-center gap-1 text-[10px] font-bold rounded-full bg-slate-100 text-slate-600 border border-slate-300 px-2 py-0.5"><Lock className="w-3 h-3" />Locked</span>}</span>}
          icon={ShieldCheck}
          actions={!role.locked && <>
            {dirty.length > 0 && <span className="text-[11px] font-bold text-amber-700">{dirty.length} unsaved module(s)</span>}
            <Btn small icon={RotateCcw} disabled={!dirty.length} onClick={() => setDraft(null)}>Discard</Btn>
            <Btn small kind="primary" icon={Save} busy={busy} disabled={!dirty.length} onClick={save}>Save Access</Btn>
          </>}>
      {/* Phone / tablet: the editor sits below the role list, so keep Save reachable without scrolling. */}
      <StickySaveBar show={!role.locked && dirty.length > 0} mobileOnly label={`${dirty.length} unsaved · ${role.name}`}>
        <Btn small icon={RotateCcw} onClick={() => setDraft(null)}>Discard</Btn>
        <Btn small kind="primary" icon={Save} busy={busy} onClick={save}>Save</Btn>
      </StickySaveBar>
      <p className="text-xs text-slate-500 mb-3">
        {role.locked
          ? 'Admin always has full access to every module, including this Module Access Master. It cannot be reduced, so the system can never be locked out.'
          : <>{role.description}. Tick <b>View</b> to show a module in this role&apos;s menu; the other boxes decide what they can do there. Boxes marked <Link2 className="inline w-3 h-3" /> share one permission and switch together.
            {role.code === 'ADMIN' && <> Admin can show or hide modules like any other role. Role Master, Role Assignment and this Module Access Master always stay available to Admin, even under &quot;Hide: Setup&quot;, so Admin can never be locked out.</>}</>}
      </p>
      <div className="relative mb-3 max-w-sm">
        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search module…" aria-label="Search modules"
               className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-1.5 text-sm" />
      </div>
      <div className="rounded-lg border border-slate-200">
        {/* Each row carries its current ticks (_on): the table redraws a row only when its row object changes, so
            without it a click was stored (row turns amber, "unsaved" counts it) but the box did not show as ticked. */}
        <DataTable value={groups.flatMap((g) => g.items).map((m) => ({ ...m, _on: capsOf(m).join(',') }))} dataKey="code" pageSize={0} tableClassName="text-sm min-w-full"
                   rowGroupMode="subheader" groupRowsBy="category" rowGroupHeaderTemplate={groupHeader}
                   rowClassName={(m) => `border-t border-slate-100 ${!role.locked && !sameList(capsOf(m), saved[m.code]) ? 'bg-amber-50/60' : 'hover:bg-orange-50/30'}`}
                   emptyMessage={<p className="px-3 py-8 text-center text-xs text-slate-400">No modules match “{q}”.</p>}>
          <Column header="Module" sortable sortField="name" headerClassName="px-3 py-2 text-left min-w-[240px]" bodyClassName="px-3 py-2"
                  sortFunction={(e) => sortInGroups(e, (m) => m.name, groups)}
                  body={(m) => (
                    <>
                      <p className="font-semibold text-slate-800 flex flex-wrap items-center gap-1.5">{m.name}
                        {m.kind === 'dashboard' && <span className="text-[9px] font-bold text-slate-400 border border-slate-200 rounded px-1">Dashboard</span>}
                      </p>
                      <p className="text-[10px] text-slate-400 font-mono">{m.code}{m.requires_direct_reports && ' · shown only to people with direct reports'}</p>
                    </>
                  )} />
          <Column header="Access" sortable sortField="code" headerClassName="px-2 py-2 text-left" bodyClassName="px-2 py-2"
                  sortFunction={(e) => sortInGroups(e, (m) => accessRank(m, capsOf(m)), groups)}
                  body={(m) => {
                    const [lvl, tone] = LEVEL[levelOf(m, capsOf(m))];
                    return <span className={`text-[10px] font-bold border rounded-full px-2 py-0.5 whitespace-nowrap ${tone}`}>{lvl}</span>;
                  }} />
          {cols.map((c) => (
            <Column key={c.key} header={c.label} alignHeader="center" headerClassName="px-2 py-2 text-center whitespace-nowrap"
                    sortable sortField={`cap_${c.key}`}
                    sortFunction={(e) => sortInGroups(e, (m) => (!m.caps[c.key] ? 2 : capsOf(m).includes(c.key) ? 0 : 1), groups)}
                    bodyClassName={(m) => (m.caps[c.key] ? 'text-center px-2' : 'text-center text-slate-300')}
                    body={(m) => {
                      const cap = m.caps[c.key];
                      if (!cap) return '–';
                      const caps = capsOf(m);
                      const on = caps.includes(c.key);
                      const linked = linkedCaps(m, c.key);
                      return (
                        <label className="inline-flex items-center gap-0.5 cursor-pointer" title={`${cap.hint}${linked.length ? ` · same permission as ${linked.map((k) => m.caps[k].label).join(', ')}` : ''}`}>
                          <input type="checkbox" checked={on} disabled={role.locked}
                                 onChange={() => setModule(m.code, toggleCap(m, caps, c.key, !on))}
                                 className="w-4 h-4 accent-[#f26522] cursor-pointer disabled:cursor-not-allowed"
                                 aria-label={`${role.name}: ${c.label} on ${m.name}`} />
                          {linked.length > 0 && <Link2 className="w-3 h-3 text-slate-300" />}
                        </label>
                      );
                    }} />
          ))}
          {!role.locked && (
            <Column header="Quick Set" alignHeader="right" headerClassName="px-2 py-2 text-right" bodyClassName="px-2 py-2 text-right whitespace-nowrap"
                    body={(m) => (
                      <>
                        <button onClick={() => setModule(m.code, Object.keys(m.caps))} className="text-[10px] font-bold text-emerald-700 hover:underline mr-2">Full</button>
                        <button onClick={() => setModule(m.code, ['view', ...linkedCaps(m, 'view')])} className="text-[10px] font-bold text-sky-700 hover:underline mr-2">View</button>
                        <button onClick={() => setModule(m.code, [])} className="text-[10px] font-bold text-rose-600 hover:underline">None</button>
                      </>
                    )} />
          )}
        </DataTable>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- overview (roles × modules)
function OverviewTab({ data, onPick }) {
  const groups = useGroups(data.modules, '');
  return (
    <Card title="Access Overview" icon={LayoutGrid}>
      <p className="text-xs text-slate-500 mb-3">What each role can do in every module. Click a cell to edit that role.</p>
      <div className="rounded-lg border border-slate-200">
        <DataTable value={groups.flatMap((g) => g.items)} dataKey="code" pageSize={0} tableClassName="text-sm min-w-full"
                   rowGroupMode="subheader" groupRowsBy="category" rowGroupHeaderTemplate={groupHeader} rowClassName={() => 'border-t border-slate-100'}>
          <Column header="Module" sortable sortField="name" headerClassName="px-3 py-2 text-left min-w-[220px]" bodyClassName="px-3 py-1.5 font-semibold text-slate-700"
                  sortFunction={(e) => sortInGroups(e, (m) => m.name, groups)} body={(m) => m.name} />
          {data.roles.map((r) => {
            const capsOf = (m) => (r.locked ? Object.keys(m.caps) : (data.matrix[r.code]?.[m.code] || []));
            return (
              <Column key={r.code} header={<>{r.name}<div className="text-[9px] font-normal normal-case text-slate-400">{r.users} user(s)</div></>}
                      sortable sortField={`role_${r.code}`} alignHeader="center" headerClassName="px-2 py-2 text-center whitespace-nowrap" bodyClassName="px-2 py-1.5 text-center"
                      sortFunction={(e) => sortInGroups(e, (m) => accessRank(m, capsOf(m)), groups)}
                      body={(m) => {
                        const caps = capsOf(m);
                        const lv = levelOf(m, caps);
                        const [lbl, tone] = LEVEL[lv];
                        return (
                          <button onClick={() => onPick(r.code)} title={caps.map((k) => m.caps[k]?.label).join(', ') || 'No access'}
                                  className={`text-[10px] font-bold border rounded-full px-2 py-0.5 whitespace-nowrap inline-flex items-center gap-1 ${tone}`}>
                            {lv === 'full' ? <Check className="w-3 h-3" /> : lv === 'none' ? <Minus className="w-3 h-3" /> : null}
                            {lv === 'custom' ? `${caps.length} rights` : lbl}
                          </button>
                        );
                      }} />
            );
          })}
        </DataTable>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- effective access per person
/** One person's draft exception for a module after ticking / unticking `key` (roles are the baseline). */
function toggleOverride(mod, cur, key, on) {
  const role = new Set(Object.keys(mod.granted));
  const grant = new Set(cur.grant);
  const deny = new Set(cur.deny);
  const group = [key, ...linkedCaps(mod, key)];
  if (on) {
    [...group, 'view', ...linkedCaps(mod, 'view')].forEach((c) => { deny.delete(c); if (!role.has(c)) grant.add(c); });
  } else if (group.includes('view')) {
    grant.clear();
    Object.keys(mod.caps).forEach((c) => { if (role.has(c)) deny.add(c); });
  } else {
    group.forEach((c) => { grant.delete(c); if (role.has(c)) deny.add(c); });
  }
  return { grant: [...grant], deny: [...deny] };
}
const effectiveOf = (mod, cur) => {
  const eff = new Set([...Object.keys(mod.granted), ...cur.grant].filter((c) => !cur.deny.includes(c)));
  return eff.has('view') ? eff : new Set();
};

function PeopleTab({ toast }) {
  const [people, setPeople] = useState(null);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(null);
  const [detail, setDetail] = useState(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({});
  const [mq, setMq] = useState('');
  const [busy, setBusy] = useState(false);
  const loadPeople = () => api.req('GET', '/module-access/people').then(setPeople).catch(() => setPeople([]));
  useEffect(() => { loadPeople(); }, []);
  useEffect(() => {
    if (!sel) return;
    setDetail(null); setEditing(false); setDraft({}); setMq('');
    api.req('GET', `/module-access/people/${sel}`).then(setDetail).catch(() => setDetail({ error: true }));
  }, [sel]);
  const cur = (m) => draft[m.code] || { grant: m.grant, deny: m.deny };
  const changed = (detail?.modules || []).filter((m) => draft[m.code] && (!sameList(draft[m.code].grant, m.grant) || !sameList(draft[m.code].deny, m.deny)));
  const rowsShown = (detail?.modules || [])
    .filter((m) => (editing ? `${m.name} ${m.code} ${m.category}`.toLowerCase().includes(mq.toLowerCase())
      : (m.effective.length || m.via_designation || m.grant.length || m.deny.length)))
    .map((m) => ({ ...m, _k: `${m.code}|${editing}|${JSON.stringify(cur(m))}` }));
  const save = async () => {
    setBusy(true);
    try {
      const body = { modules: Object.fromEntries(changed.map((m) => [m.code, cur(m)])) };
      const r = await api.req('PUT', `/module-access/people/${sel}`, body);
      setDetail(r); setDraft({}); setEditing(false); loadPeople();
      toast('success', `${r.name}: access saved`, `${r.saved.changes} change(s). They get it on their next page load or sign-in.`);
    } catch (e) { toast('error', 'Not saved', e.message); } finally { setBusy(false); }
  };
  const list = (people || []).filter((p) => `${p.name} ${p.employee_code} ${p.designation || ''} ${p.roles.map((r) => r.name).join(' ')}`.toLowerCase().includes(q.toLowerCase()));
  const RoleChip = ({ r }) => (
    <span title={r.ignored ? 'Ignored: this person has an admin role' : undefined}
          className={`text-[10px] font-bold rounded-full border px-2 py-0.5 whitespace-nowrap ${r.ignored ? 'line-through text-slate-400 border-slate-200 bg-slate-50' : 'text-indigo-700 border-indigo-200 bg-indigo-50'}`}>{r.name}</span>
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[300px_minmax(0,1fr)] gap-4 items-start">
      <aside className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="p-3 border-b border-slate-100 relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-6 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search person or role…" aria-label="Search people"
                 className="w-full rounded-md border border-slate-300 pl-9 pr-3 py-1.5 text-sm" />
        </div>
        <ul className="max-h-[62vh] overflow-y-auto divide-y divide-slate-100">
          {!people && <li className="px-4 py-6 text-xs text-slate-400">Loading…</li>}
          {list.map((p) => (
            <li key={p.id}>
              <button onClick={() => setSel(p.id)} className={`w-full text-left px-4 py-2.5 border-l-4 ${sel === p.id ? 'border-[#f26522] bg-orange-50/60' : 'border-transparent hover:bg-slate-50'}`}>
                <p className="text-sm font-bold text-slate-800 break-words">{p.name}</p>
                <p className="text-[10px] font-mono text-slate-400">{p.employee_code}{p.designation ? ` · ${desigCode(p.designation)}` : ''}</p>
                <div className="flex flex-wrap gap-1 mt-1">{p.roles.map((r) => <RoleChip key={r.code} r={r} />)}
                  {p.overrides > 0 && <span className="text-[10px] font-bold rounded-full border px-2 py-0.5 bg-sky-50 text-sky-700 border-sky-200" title="Personal exceptions to the roles">{p.overrides} personal</span>}</div>
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <Card title={detail?.name ? `${detail.name} · Effective Access` : 'Effective Access'} icon={Users}>
        {!sel ? <p className="text-sm text-slate-500">Pick a person to see exactly which modules they get and which role gives each right.</p>
          : !detail ? <p className="text-xs text-slate-400">Loading…</p>
          : detail.error ? <p className="text-xs text-rose-600">Could not load this person.</p> : (
            <>
              <div className="flex flex-wrap items-center gap-1.5 mb-2"><span className="text-xs text-slate-500">Roles:</span>{detail.roles.map((r) => <RoleChip key={r.code} r={r} />)}</div>
              {detail.note && <p className="mb-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800"><Info className="w-4 h-4 shrink-0" />{detail.note}</p>}
              <div className="flex flex-wrap items-center gap-2 mb-3">
                {detail.editable ? (
                  <>
                    {!editing
                      ? <Btn small icon={ShieldCheck} onClick={() => setEditing(true)}>Edit Personal Access</Btn>
                      : <>
                        <Btn small icon={RotateCcw} onClick={() => { setDraft({}); setEditing(false); }}>Discard</Btn>
                        <Btn small kind="primary" icon={Save} busy={busy} disabled={!changed.length} onClick={save}>Save Access{changed.length ? ` (${changed.length})` : ''}</Btn>
                        <div className="relative">
                          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                          <input value={mq} onChange={(e) => setMq(e.target.value)} placeholder="Search module…" aria-label="Search modules"
                                 className="rounded-md border border-slate-300 pl-9 pr-3 py-1.5 text-sm" />
                        </div>
                      </>}
                    <span className="text-[11px] text-slate-500">
                      <span className="inline-block w-2 h-2 rounded-full bg-emerald-500 mr-1" />from role
                      <span className="inline-block w-2 h-2 rounded-full bg-sky-500 ml-3 mr-1" />granted to this person
                      <span className="inline-block w-2 h-2 rounded-full bg-rose-500 ml-3 mr-1" />taken away from this person
                    </span>
                  </>
                ) : <p className="text-xs text-slate-500 flex items-center gap-1"><Lock className="w-3 h-3" />Admins always have full access, so personal changes do not apply.</p>}
              </div>
              <div className="overflow-auto rounded-lg border border-slate-200">
                <DataTable value={rowsShown} dataKey="_k" label="modules" tableClassName="text-sm min-w-full"
                           emptyMessage={<p className="px-3 py-6 text-center text-xs text-slate-400">No module access.</p>}>
                  <Column header="Module" field="name" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                          body={(m) => <><p className="font-semibold text-slate-800">{m.name}</p><p className="text-[10px] text-slate-400">{m.category}</p></>} />
                  <Column header="In Menu" sortable sortField="in_menu" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                          sortFunction={(e) => naturalSort({ data: e.data, field: (m) => (m.in_menu ? 2 : m.requires_direct_reports ? 1 : 0), order: e.order })}
                          body={(m) => (m.in_menu ? <Check className="w-4 h-4 text-emerald-600" /> : <span className="text-[10px] text-slate-400" title={m.requires_direct_reports ? 'Shown only to people with direct reports' : 'Hidden'}>{m.requires_direct_reports ? 'Needs Direct Reports' : 'Hidden'}</span>)} />
                  <Column header="Rights (Hover to See the Granting Role)" sortable sortField="granted" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                          sortFunction={(e) => naturalSort({ data: e.data, field: (m) => (m.via_designation ? 1 : Object.keys(m.granted).length), order: e.order })}
                          body={(m) => {
                            const c = cur(m);
                            if (editing) {
                              const eff = effectiveOf(m, c);
                              return (
                                <div className="flex flex-wrap gap-x-3 gap-y-1">
                                  {Object.entries(m.caps).map(([k, cap]) => {
                                    const fromRole = !!m.granted[k];
                                    const tone = c.deny.includes(k) ? 'text-rose-700' : c.grant.includes(k) ? 'text-sky-700' : fromRole ? 'text-emerald-700' : 'text-slate-500';
                                    return (
                                      <label key={k} title={`${cap.hint}${fromRole ? ` · from role: ${m.granted[k].join(', ')}` : ''}`}
                                             className={`inline-flex items-center gap-1 text-[11px] font-bold cursor-pointer ${tone}`}>
                                        <input type="checkbox" checked={eff.has(k)} className="w-4 h-4 accent-[#f26522] cursor-pointer"
                                               onChange={() => setDraft((d) => ({ ...d, [m.code]: toggleOverride(m, c, k, !eff.has(k)) }))}
                                               aria-label={`${detail.name}: ${cap.label} on ${m.name}`} />
                                        <span className={c.deny.includes(k) ? 'line-through' : ''}>{cap.label}</span>
                                      </label>
                                    );
                                  })}
                                  {(c.grant.length > 0 || c.deny.length > 0) && (
                                    <button onClick={() => setDraft((d) => ({ ...d, [m.code]: { grant: [], deny: [] } }))}
                                            className="text-[10px] font-bold text-slate-500 hover:underline">Reset to role</button>
                                  )}
                                </div>
                              );
                            }
                            return (
                              <div className="flex flex-wrap gap-1">
                                {m.via_designation && <span className="text-[10px] font-bold rounded-full border px-2 py-0.5 bg-violet-50 text-violet-700 border-violet-200">View · from designation {desigCode(detail.designation)}</span>}
                                {Object.entries(m.granted).map(([k, by]) => (m.deny.includes(k)
                                  ? <span key={k} title="Taken away from this person" className="text-[10px] font-bold rounded-full border px-2 py-0.5 line-through bg-rose-50 text-rose-700 border-rose-200">{m.caps[k]?.label || k}</span>
                                  : <span key={k} title={`Given by: ${by.join(', ')}`} className="text-[10px] font-bold rounded-full border px-2 py-0.5 bg-emerald-50 text-emerald-700 border-emerald-200">{m.caps[k]?.label || k}</span>))}
                                {m.grant.map((k) => (
                                  <span key={`g${k}`} title="Granted to this person" className="text-[10px] font-bold rounded-full border px-2 py-0.5 bg-sky-50 text-sky-700 border-sky-200">+ {m.caps[k]?.label || k}</span>
                                ))}
                              </div>
                            );
                          }} />
                </DataTable>
              </div>
            </>
          )}
      </Card>
    </div>
  );
}

function AuditTab() {
  const [rows, setRows] = useState(null);
  useEffect(() => { api.req('GET', '/module-access/audit').then(setRows).catch(() => setRows([])); }, []);
  return (
    <Card title="Module Access History" icon={History}>
      {!rows ? <p className="text-xs text-slate-400">Loading…</p> : !rows.length ? <p className="text-xs text-slate-400">No changes yet.</p> : (
        <ol className="relative border-l border-slate-200 ml-2 space-y-3">
          {rows.map((a, i) => (
            <li key={i} className="ml-4">
              <span className="absolute -left-1.5 w-3 h-3 rounded-full bg-[#f26522] ring-2 ring-white" />
              <p className="text-sm text-slate-700"><b>{a.actor}</b> changed <span className="font-mono text-xs font-bold text-[#0d2a44]">{a.role}</span></p>
              <ul className="text-xs mt-0.5 space-y-0.5">
                {(a.detail || '').split('\n').map((l) => (
                  <li key={l} className={l.startsWith('+') ? 'text-emerald-700' : 'text-rose-700'}>{l}</li>
                ))}
              </ul>
              <p className="text-[10px] text-slate-400">{fmtDateTime(a.at)}</p>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export default function ModuleAccessMaster() {
  const [data, setData] = useState(null);
  const [role, setRole] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [tab, setTab] = useState('roles');
  const [toast, toasts] = useToasts();

  useEffect(() => {
    api.req('GET', '/module-access').then((d) => {
      setData(d);
      setRole((r) => r || d.roles.find((x) => !x.locked)?.code || d.roles[0]?.code);
    }).catch((e) => toast('error', 'Could not load module access', e.message));
  }, [toast]);

  if (!data) return <div className="p-10 text-center text-sm text-slate-500">Loading module access…</div>;
  const current = data.roles.find((r) => r.code === role) || data.roles[0];
  const visibleCount = (r) => (r.locked ? data.modules.length : data.modules.filter((m) => data.matrix[r.code]?.[m.code]?.length).length);
  const isDirty = (r) => drafts[r.code] && data.modules.some((m) => !sameList(drafts[r.code][m.code], data.matrix[r.code]?.[m.code]));
  const TABS = [['roles', 'Role Access', Grid3X3], ['overview', 'Overview', LayoutGrid], ['people', 'Effective Access by User', Users], ['audit', 'History', History]];

  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-800">
        <Info className="w-4 h-4 shrink-0 mt-px" />
        <span>Rights are enforced by the server. A module without <b>View</b> disappears from the menu, and opening it by URL shows a 404 page. Dashboards also come from a person&apos;s <b>designation</b>, and the KPI data inside follows the <b>KPI Access Master</b>. A person with several roles gets the combined rights, except that an <b>Admin / Functional Admin</b> role overrides their baseline <b>User</b> role.
          {data.admin_only.length > 0 && <> {data.admin_only.map((m) => m.name).join(', ')} is reserved for Admin.</>}</span>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto [&>*]:shrink-0" role="tablist">
        {TABS.map(([k, l, Icon]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`px-4 py-2.5 text-sm font-bold border-b-2 -mb-px flex items-center gap-2 whitespace-nowrap ${tab === k ? 'border-[#f26522] text-[#f26522]' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" />{l}
          </button>
        ))}
      </div>

      {tab === 'roles' && (
        <div className="grid grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)] gap-4 items-start">
          <aside className="rounded-xl border border-slate-200 bg-white overflow-hidden">
            <p className="px-4 py-2.5 border-b border-slate-100 text-[11px] font-extrabold text-[#0d2a44]">Roles</p>
            <ul>
              {data.roles.map((r) => (
                <li key={r.code}>
                  <button onClick={() => setRole(r.code)}
                          className={`w-full text-left px-4 py-3 border-l-4 transition ${r.code === current.code ? 'border-[#f26522] bg-orange-50/60' : 'border-transparent hover:bg-slate-50'}`}>
                    <p className="font-bold text-sm text-slate-800 flex flex-wrap items-center gap-1.5 break-words">{r.name}
                      {r.locked && <Lock className="w-3 h-3 text-slate-400" />}
                      {isDirty(r) && <span className="w-2 h-2 rounded-full bg-amber-500" title="Unsaved changes" />}
                    </p>
                    <p className="text-[11px] text-slate-500 flex items-center gap-2"><Users className="w-3 h-3" />{r.users} user(s) · {visibleCount(r)} module(s)</p>
                  </button>
                </li>
              ))}
            </ul>
          </aside>
          <RoleEditor key={current.code} data={data} role={current} toast={toast}
                      draft={drafts[current.code] || null}
                      setDraft={(d) => setDrafts((x) => ({ ...x, [current.code]: typeof d === 'function' ? d(x[current.code]) : d }))}
                      onSaved={(d) => { setData(d); setDrafts((x) => ({ ...x, [current.code]: null })); }} />
        </div>
      )}
      {tab === 'overview' && <OverviewTab data={data} onPick={(c) => { setRole(c); setTab('roles'); }} />}
      {tab === 'people' && <PeopleTab toast={toast} />}
      {tab === 'audit' && <AuditTab />}
      {toasts}
    </div>
  );
}
