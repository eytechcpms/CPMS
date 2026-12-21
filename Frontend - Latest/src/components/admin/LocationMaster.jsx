import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  MapPin, Plus, Pencil, UploadCloud, Download, FileSpreadsheet, ChevronRight, Search, Power, RotateCcw, Info,
  AlertTriangle, CheckCircle2, FolderKanban, Building2, Network,
} from 'lucide-react';
import StatCard from '../ui/StatCard';
import { api } from '../../services/api';
import { Btn, Card, Field, Modal, inputCls, useToasts, fmtNum, fmtDateTime, errMap } from '../kpilib/common';
import { DataTable, Column, naturalSort } from '../ui/DataTable';
import Select from '../ui/Select';

/**
 * Location Master (Setup): State > Project > Circle > Division > Sub-division.
 * Browse a state, open a project, a circle, a division; add or edit at any level, deactivate a branch, or upload an
 * Excel / CSV for the levels below what is selected. Projects, circles, divisions and sub-divisions saved here feed
 * Installation Data (area owners), the KPI figures by area and the Circle scorecard.
 */
const LEVELS = ['PROJECT', 'CIRCLE', 'DIVISION', 'SUBDIVISION'];
const LABEL = { STATE: 'State', PROJECT: 'Project', CIRCLE: 'Circle', DIVISION: 'Division', SUBDIVISION: 'Sub-Division' };
const PLURAL = { PROJECT: 'Projects', CIRCLE: 'Circles', DIVISION: 'Divisions', SUBDIVISION: 'Sub-Divisions' };
const CHILD = { STATE: 'PROJECT', PROJECT: 'CIRCLE', CIRCLE: 'DIVISION', DIVISION: 'SUBDIVISION', SUBDIVISION: null };
// Upload columns per level (the first header of each; the backend also accepts the WFM names).
const COLS = {
  PROJECT: ['Project Code', 'Project Name', 'Tender No', 'Discom'],
  CIRCLE: ['Circle Code', 'Circle Name', 'Zone Code', 'Zone Name'],
  DIVISION: ['Division Code', 'Division Name'],
  SUBDIVISION: ['Sub-Division Code', 'Sub-Division Name'],
};
const columnsBelow = (level) => LEVELS.slice(level === 'STATE' ? 0 : LEVELS.indexOf(level) + 1).flatMap((l) => COLS[l]);
const SOURCE = { WFM: 'WFM Files', UPLOAD: 'Upload', MANUAL: 'Added Here' };

export default function LocationMaster({ currentUser }) {
  const perms = currentUser?.permissions || [];
  const canManage = perms.includes('location:manage') || perms.includes('*');
  const [toast, toasts] = useToasts();
  const [states, setStates] = useState(null);
  const [stateQ, setStateQ] = useState('');
  const [onlyWithProjects, setOnlyWithProjects] = useState(false);
  const [sel, setSel] = useState({ stateId: null, parentId: null });
  const [view, setView] = useState(null); // /children response
  const [q, setQ] = useState('');
  const [editing, setEditing] = useState(null); // {mode:'add'|'edit', level, node?}
  const [editingState, setEditingState] = useState(null); // {mode, state?}
  const [uploading, setUploading] = useState(false);
  const [confirm, setConfirm] = useState(null);

  const loadStates = useCallback(() => api.req('GET', '/location-master/states').then((s) => {
    setStates(s);
    setSel((cur) => (cur.stateId ? cur : { stateId: (s.find((x) => x.project_count) || s[0])?.id || null, parentId: null }));
  }).catch((e) => toast('error', 'Could not load states', e.message)), [toast]);
  useEffect(() => { loadStates(); }, [loadStates]);

  const loadView = useCallback(() => {
    if (!sel.stateId) return Promise.resolve();
    return api.req('GET', `/location-master/children?state_id=${sel.stateId}${sel.parentId ? `&parent_id=${sel.parentId}` : ''}`)
      .then(setView).catch((e) => toast('error', 'Could not load locations', e.message));
  }, [sel, toast]);
  useEffect(() => { setView(null); setQ(''); loadView(); }, [loadView]);

  const refresh = () => { loadView(); loadStates(); };
  const open = (stateId, parentId = null) => setSel({ stateId, parentId });

  const items = useMemo(() => (view?.items || []).filter((n) => !q || `${n.code} ${n.name} ${n.zone_name || ''} ${n.discom || ''} ${n.tender_no || ''}`
    .toLowerCase().includes(q.toLowerCase())), [view, q]);
  const shownStates = (states || []).filter((s) => (!onlyWithProjects || s.project_count)
    && (!stateQ || `${s.code} ${s.name}`.toLowerCase().includes(stateQ.toLowerCase())));
  const curLevel = view?.node?.level || 'STATE';
  const counts = view?.node || states?.find((s) => s.id === sel.stateId);

  const setActive = async (n, active, cascade = false) => {
    try {
      const r = await api.req('PUT', `/location-master/nodes/${n.id}${cascade ? '?cascade=true' : ''}`, { ...nodeBody(n), state_id: n.state_id, parent_id: n.parent_id, is_active: active });
      toast('success', active ? 'Reactivated' : 'Deactivated', `${n.code} · ${n.name}${r.affected ? ` and ${r.affected} below it` : ''}`);
      setConfirm(null);
      refresh();
    } catch (e) {
      if (e.status === 409 && !cascade && !active) {
        setConfirm({ title: `Deactivate ${n.name}?`, body: `${e.message} Deactivating it also deactivates everything under it. They stay in the master and can be reactivated.`, action: () => setActive(n, false, true), danger: true });
      } else { toast('error', 'Could not change status', e.message); setConfirm(null); }
    }
  };

  return (
    <div className="p-4 sm:p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <GlobalSearch toast={toast} onPick={(n) => open(n.state_id, n.level === 'SUBDIVISION' ? n.parent_id : n.id)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
        {/* States */}
        <Card title="States" icon={MapPin} actions={canManage && <Btn small icon={Plus} onClick={() => setEditingState({ mode: 'add' })}>Add</Btn>}>
          <div className="p-3 space-y-2 border-b border-slate-100">
            <input className={inputCls()} placeholder="Search state" value={stateQ} onChange={(e) => setStateQ(e.target.value)} aria-label="Search state" />
            <label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" checked={onlyWithProjects} onChange={(e) => setOnlyWithProjects(e.target.checked)} />Only States with Projects</label>
          </div>
          <ul className="max-h-[260px] lg:max-h-[620px] overflow-y-auto divide-y divide-slate-100">
            {!states ? <li className="p-4 text-sm text-slate-500">Loading…</li> : shownStates.map((s) => (
              <li key={s.id}>
                <button onClick={() => open(s.id)} className={`w-full text-left px-3 py-2 flex items-center gap-2 hover:bg-slate-50 ${sel.stateId === s.id ? 'bg-orange-50' : ''}`}>
                  <span className={`w-9 shrink-0 text-[11px] font-bold ${s.is_active ? 'text-slate-500' : 'text-slate-300'}`}>{s.code}</span>
                  <span className={`flex-1 min-w-0 truncate text-sm ${sel.stateId === s.id ? 'font-bold text-[#f26522]' : s.is_active ? 'text-slate-800' : 'text-slate-400 line-through'}`}>{s.name}</span>
                  {s.kind === 'UT' && <span className="text-[9px] font-bold text-slate-400 border border-slate-200 rounded px-1">UT</span>}
                  {s.project_count > 0 && <span className="text-[11px] tabular-nums font-bold text-[#0d2a44] bg-slate-100 rounded px-1.5">{s.project_count}</span>}
                </button>
              </li>
            ))}
          </ul>
        </Card>

        {/* Browser */}
        <div className="space-y-4 min-w-0">
          {!view ? <Card><p className="p-10 text-center text-sm text-slate-500">Loading…</p></Card> : (
            <>
              <nav className="flex flex-wrap items-center gap-1 text-sm" aria-label="Breadcrumb">
                {view.breadcrumb.map((c, i) => (
                  <React.Fragment key={c.id}>
                    {i > 0 && <ChevronRight className="w-4 h-4 text-slate-300" />}
                    <button onClick={() => open(view.state.id, c.level === 'STATE' ? null : c.id)} disabled={i === view.breadcrumb.length - 1}
                            className={`rounded px-1.5 py-0.5 ${i === view.breadcrumb.length - 1 ? 'font-bold text-[#0d2a44]' : 'text-[#f26522] hover:underline'}`}>
                      <span className="text-[10px] text-slate-400 mr-1">{LABEL[c.level]}</span>{c.level === 'STATE' ? c.name : `${c.code} · ${c.name}`}
                    </button>
                  </React.Fragment>
                ))}
              </nav>

              <div className="stat-grid">
                {LEVELS.slice(curLevel === 'STATE' ? 0 : LEVELS.indexOf(curLevel) + 1).map((l) => (
                  <StatCard key={l} label={PLURAL[l]} value={fmtNum(counts?.[`${l.toLowerCase()}_count`] || 0, 0)}
                            icon={LEVEL_ICON[l]} tone={LEVEL_TONE[l]} sub={`Under ${view.node ? view.node.name : view.state.name}`} />
                ))}
                {view.node && <NodeFacts node={view.node} />}
              </div>

              {view.level ? (
                <Card title={`${PLURAL[view.level]} in ${view.node ? view.node.name : view.state.name} · ${fmtNum(view.items.length, 0)}`} icon={MapPin}
                      actions={(
                        <div className="flex flex-wrap gap-2">
                          <Btn small icon={Download} onClick={() => api.download(`/location-master/export?state_id=${sel.stateId}${sel.parentId ? `&parent_id=${sel.parentId}` : ''}`, 'Location_Master.xlsx').catch((e) => toast('error', 'Export failed', e.message))}
                               title="Everything under this selection, in the upload columns">Export</Btn>
                          {canManage && <Btn small icon={UploadCloud} onClick={() => setUploading(true)}>Upload</Btn>}
                          {canManage && <Btn small kind="primary" icon={Plus} onClick={() => setEditing({ mode: 'add', level: view.level })}>Add {LABEL[view.level]}</Btn>}
                        </div>
                      )}>
                  <div className="p-3 border-b border-slate-100">
                    <input className={`${inputCls()} max-w-sm`} placeholder={`Search ${PLURAL[view.level].toLowerCase()} by code or name`} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search this list" />
                  </div>
                  {!items.length ? (
                    <div className="p-8 text-center text-sm text-slate-500">
                      {view.items.length ? 'Nothing matches your search.' : `No ${PLURAL[view.level].toLowerCase()} yet.`}
                      {!view.items.length && canManage && <p className="mt-1">Add one, or upload an Excel / CSV with the columns {columnsBelow(curLevel).slice(0, 2).join(' and ')}…</p>}
                    </div>
                  ) : (
                    <DataTable value={items} dataKey="id" label={(PLURAL[view.level] || 'items').toLowerCase()} tableClassName="w-full text-sm"
                               rowClassName={(n) => `hover:bg-slate-50/60 ${n.is_active ? '' : 'opacity-60'}`}>
                      <Column header={LABEL[view.level]} field="name" sortable headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                              body={(n) => (
                                <>
                                  {CHILD[n.level] && n.is_active
                                    ? <button onClick={() => open(n.state_id, n.id)} className="text-left font-bold text-[#0d2a44] hover:text-[#f26522]">{n.name}</button>
                                    : <b className="text-[#0d2a44]">{n.name}</b>}
                                  <span className="block text-[11px] text-slate-500">{n.code}{!n.is_active && <span className="ml-1 font-bold text-rose-600">Inactive</span>}</span>
                                </>
                              )} />
                      {view.level === 'PROJECT' && (
                        <Column header="Tender No · Discom" sortable sortField="tender_no" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 whitespace-nowrap"
                                body={(n) => <>{n.tender_no || '—'}<span className="block text-[11px] text-slate-500">{n.discom || '—'}</span></>} />
                      )}
                      {view.level === 'CIRCLE' && (
                        <Column header="Zone" sortable sortField="zone_name" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2"
                                body={(n) => <>{n.zone_name || '—'}<span className="block text-[11px] text-slate-500">{n.zone_code}</span></>} />
                      )}
                      {LEVELS.slice(LEVELS.indexOf(view.level) + 1).map((l) => (
                        <Column key={l} header={PLURAL[l]} field={`${l.toLowerCase()}_count`} sortable alignHeader="right" headerClassName="px-3 py-2 text-right"
                                bodyClassName="px-3 py-2 text-right tabular-nums" body={(n) => fmtNum(n[`${l.toLowerCase()}_count`], 0)} />
                      ))}
                      <Column header="Source" sortable sortField="source" headerClassName="px-3 py-2 text-left" bodyClassName="px-3 py-2 text-xs text-slate-500"
                              sortFunction={(e) => naturalSort({ data: e.data, field: (n) => SOURCE[n.source] || n.source, order: e.order })}
                              body={(n) => <span title={n.updated_by ? `${n.updated_by} · ${fmtDateTime(n.updated_at)}` : undefined}>{SOURCE[n.source] || n.source}</span>} />
                      <Column headerClassName="px-3 py-2" bodyClassName="px-3 py-2"
                              body={(n) => (
                                <div className="flex justify-end gap-1">
                                  {CHILD[n.level] && n.is_active && <Btn small icon={ChevronRight} onClick={() => open(n.state_id, n.id)} title={`Open its ${PLURAL[CHILD[n.level]].toLowerCase()}`}>Open</Btn>}
                                  {canManage && <Btn small icon={Pencil} onClick={() => setEditing({ mode: 'edit', level: n.level, node: n })} title="Edit">Edit</Btn>}
                                  {canManage && (n.is_active
                                    ? <Btn small icon={Power} onClick={() => setConfirm({ title: `Deactivate ${n.name}?`, body: `${n.code} stops showing in Installation Data, area owners and the scorecards. You can reactivate it later.`, action: () => setActive(n, false), danger: true })} title="Deactivate">Deactivate</Btn>
                                    : <Btn small icon={RotateCcw} onClick={() => setActive(n, true)} title="Reactivate">Reactivate</Btn>)}
                                </div>
                              )} />
                    </DataTable>
                  )}
                </Card>
              ) : (
                <Card><p className="p-6 text-sm text-slate-500 text-center">A sub-division is the lowest level.</p></Card>
              )}
              {view.state && canManage && !view.node && (
                <p className="text-[11px] text-slate-400">
                  <button className="text-[#f26522] hover:underline" onClick={() => setEditingState({ mode: 'edit', state: states.find((s) => s.id === view.state.id) })}>Edit {view.state.name}</button>
                  {' '}(name or active / inactive).
                </p>
              )}
            </>
          )}
        </div>
      </div>

      {editing && view && (
        <NodeForm editing={editing} view={view} toast={toast} onClose={() => setEditing(null)}
                  onSaved={() => { setEditing(null); refresh(); }} />
      )}
      {editingState && <StateForm editing={editingState} toast={toast} onClose={() => setEditingState(null)}
                                  onSaved={(s) => { setEditingState(null); loadStates(); if (s?.id) open(s.id); }} />}
      {uploading && view && (
        <UploadDialog initial={{ stateId: sel.stateId, path: view.breadcrumb.slice(1) }} states={states || []} toast={toast}
                      onClose={() => setUploading(false)} onDone={() => { setUploading(false); refresh(); }} />
      )}
      {confirm && (
        <Modal title={confirm.title} onClose={() => setConfirm(null)}
               footer={<><Btn onClick={() => setConfirm(null)}>Cancel</Btn><Btn kind="primary" onClick={confirm.action}>{confirm.danger ? 'Deactivate' : 'Confirm'}</Btn></>}>
          <p className="text-sm text-slate-600">{confirm.body}</p>
        </Modal>
      )}
      {toasts}
    </div>
  );
}

// Icon and tone of each level's count card.
const LEVEL_ICON = { PROJECT: FolderKanban, CIRCLE: Building2, DIVISION: Network, SUBDIVISION: MapPin };
const LEVEL_TONE = { PROJECT: undefined, CIRCLE: 'violet', DIVISION: 'teal', SUBDIVISION: 'accent' };

const nodeBody = (n) => ({ code: n.code, name: n.name, tender_no: n.tender_no, discom: n.discom, zone_code: n.zone_code, zone_name: n.zone_name });

function NodeFacts({ node }) {
  const facts = node.level === 'PROJECT' ? [['Tender No', node.tender_no], ['Discom', node.discom]]
    : node.level === 'CIRCLE' ? [['Zone', node.zone_name && `${node.zone_name} (${node.zone_code || '—'})`]] : [];
  if (!facts.length) return null;
  return (
    <div className="fact-card">
      <dl>{facts.map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd>{v || '—'}</dd></React.Fragment>)}</dl>
    </div>
  );
}

/* ---------------------------------------------------------------- search across all levels */
function GlobalSearch({ onPick, toast }) {
  const [q, setQ] = useState('');
  const [hits, setHits] = useState(null);
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return undefined; }
    const t = setTimeout(() => api.req('GET', `/location-master/search?q=${encodeURIComponent(q.trim())}`).then(setHits)
      .catch((e) => toast('error', 'Search failed', e.message)), 250);
    return () => clearTimeout(t);
  }, [q, toast]);
  return (
    <div className="relative w-full sm:w-80">
      <Search className="w-4 h-4 text-slate-400 absolute left-2.5 top-2.5" />
      <input className={`${inputCls()} pl-8`} placeholder="Find any project, circle, division, sub-division" value={q}
             onChange={(e) => setQ(e.target.value)} aria-label="Find a location" />
      {hits && (
        <div className="absolute z-30 mt-1 w-full max-h-80 overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-lg">
          {!hits.length ? <p className="p-3 text-sm text-slate-500">No match.</p> : hits.map((h) => (
            <button key={h.id} onClick={() => { onPick(h); setQ(''); }} className="w-full text-left px-3 py-2 hover:bg-slate-50 border-b border-slate-100 last:border-0">
              <span className="text-[10px] font-bold text-[#f26522] mr-1">{LABEL[h.level]}</span>
              <b className="text-sm text-[#0d2a44]">{h.name}</b> <span className="text-xs text-slate-500">{h.code}</span>
              <span className="block text-[11px] text-slate-400 truncate">{h.path}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- add / edit a node */
function NodeForm({ editing, view, toast, onClose, onSaved }) {
  const { mode, level, node } = editing;
  const [form, setForm] = useState(node ? nodeBody(node) : { code: '', name: '', tender_no: '', discom: '', zone_code: '', zone_name: '' });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const parentName = view.node ? `${LABEL[view.node.level]} ${view.node.code} · ${view.node.name}` : view.state.name;
  const save = async () => {
    const errs = {};
    if (!form.code.trim()) errs.code = 'Enter a code.';
    if (!form.name.trim()) errs.name = 'Enter a name.';
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      if (mode === 'add') {
        await api.req('POST', '/location-master/nodes', { ...form, state_id: view.state.id, parent_id: view.node?.id || null });
      } else {
        await api.req('PUT', `/location-master/nodes/${node.id}`, { ...form, state_id: node.state_id, parent_id: node.parent_id, is_active: node.is_active });
      }
      toast('success', mode === 'add' ? `${LABEL[level]} added` : `${LABEL[level]} saved`, `${form.code} · ${form.name}`);
      onSaved();
    } catch (e) {
      setErrors(errMap(e));
      toast('error', 'Could not save', e.message);
    } finally { setBusy(false); }
  };
  return (
    <Modal title={`${mode === 'add' ? 'Add' : 'Edit'} ${LABEL[level]}`} onClose={onClose}
           footer={<><Btn onClick={onClose}>Cancel</Btn><Btn kind="primary" busy={busy} onClick={save}>{mode === 'add' ? 'Add' : 'Save'}</Btn></>}>
      <p className="text-xs text-slate-500 mb-3">{mode === 'add' ? 'Under' : 'In'} {mode === 'add' ? parentName : view.breadcrumb.map((c) => c.name).join(' › ')}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={`${LABEL[level]} Code`} required error={errors.code}><input className={inputCls(errors.code)} value={form.code} onChange={set('code')} maxLength={40} /></Field>
        <Field label={`${LABEL[level]} Name`} required error={errors.name}><input className={inputCls(errors.name)} value={form.name} onChange={set('name')} maxLength={200} /></Field>
        {level === 'PROJECT' && (
          <>
            <Field label="Tender No" error={errors.tender_no} hint="Links WFM installation data; defaults to the project code"><input className={inputCls(errors.tender_no)} value={form.tender_no || ''} onChange={set('tender_no')} maxLength={20} /></Field>
            <Field label="Discom"><input className={inputCls()} value={form.discom || ''} onChange={set('discom')} maxLength={100} /></Field>
          </>
        )}
        {level === 'CIRCLE' && (
          <>
            <Field label="Zone Code"><input className={inputCls()} value={form.zone_code || ''} onChange={set('zone_code')} maxLength={40} /></Field>
            <Field label="Zone Name"><input className={inputCls()} value={form.zone_name || ''} onChange={set('zone_name')} maxLength={150} /></Field>
          </>
        )}
      </div>
      {mode === 'edit' && <p className="mt-3 text-[11px] text-slate-500">Changing a code also changes it in Installation Data. Area owners set on the old code need to be set again.</p>}
    </Modal>
  );
}

/* ---------------------------------------------------------------- add / edit a state */
function StateForm({ editing, toast, onClose, onSaved }) {
  const s = editing.state;
  const [form, setForm] = useState(s ? { code: s.code, name: s.name, is_active: s.is_active } : { code: '', name: '', is_active: true });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = s ? await api.req('PUT', `/location-master/states/${s.id}`, form) : await api.req('POST', '/location-master/states', form);
      toast('success', s ? 'State saved' : 'State added', `${r.code} · ${r.name}`);
      onSaved(r);
    } catch (e) { setErrors(errMap(e)); toast('error', 'Could not save', e.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={s ? `Edit ${s.name}` : 'Add State'} onClose={onClose}
           footer={<><Btn onClick={onClose}>Cancel</Btn><Btn kind="primary" busy={busy} onClick={save}>{s ? 'Save' : 'Add'}</Btn></>}>
      <div className="grid gap-3 sm:grid-cols-[120px_1fr]">
        <Field label="Code" required error={errors.code} hint={s ? 'Fixed once set' : '2–10 letters'}>
          <input className={inputCls(errors.code, !!s)} value={form.code} disabled={!!s} maxLength={10} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} />
        </Field>
        <Field label="Name" required error={errors.name}><input className={inputCls(errors.name)} value={form.name} maxLength={100} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      </div>
      {s && (
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
          Active <span className="text-xs text-slate-500">(an inactive state's projects stop showing in Installation Data)</span></label>
      )}
    </Modal>
  );
}

/* ---------------------------------------------------------------- upload by selected parameters */
function UploadDialog({ initial, states, toast, onClose, onDone }) {
  const [stateId, setStateId] = useState(initial.stateId);
  // picks[i] = selected node id at LEVELS[i] ('' = not selected); options[i] = choices at that level
  const [picks, setPicks] = useState(LEVELS.slice(0, 3).map((l) => initial.path.find((c) => c.level === l)?.id || ''));
  const [options, setOptions] = useState([[], [], []]);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);

  // Load the choices for each level down the selection.
  useEffect(() => {
    let alive = true;
    (async () => {
      const opts = [[], [], []];
      let parent = null;
      for (let i = 0; i < 3; i += 1) {
        if (i > 0 && !picks[i - 1]) break;
        // eslint-disable-next-line no-await-in-loop
        const r = await api.req('GET', `/location-master/children?state_id=${stateId}${parent ? `&parent_id=${parent}` : ''}`).catch(() => null);
        opts[i] = (r?.items || []).filter((n) => n.is_active);
        parent = picks[i];
      }
      if (alive) setOptions(opts);
    })();
    return () => { alive = false; };
  }, [stateId, picks]);

  const depth = picks.findIndex((p) => !p);
  const anchorLevel = depth === 0 ? 'STATE' : LEVELS[(depth === -1 ? 3 : depth) - 1];
  const parentId = depth === 0 ? null : picks[(depth === -1 ? 3 : depth) - 1];
  const cols = columnsBelow(anchorLevel);
  const qs = `state_id=${stateId}${parentId ? `&parent_id=${parentId}` : ''}`;
  const pick = (i, v) => { setPicks((p) => p.map((x, j) => (j < i ? x : j === i ? v : ''))); setPreview(null); };

  const run = async (commit) => {
    if (!file) { toast('error', 'Choose a file', 'Pick an Excel (.xlsx) or CSV file to upload.'); return; }
    setBusy(true);
    try {
      const r = await api.uploadFile(`/location-master/upload?${qs}&commit=${commit}`, file);
      if (commit) {
        toast('success', 'Location master updated', `${r.created_total} added · ${r.updated_total} updated${r.error_count ? ` · ${r.error_count} rows with errors skipped` : ''}`);
        onDone();
      } else setPreview(r);
    } catch (e) { toast('error', commit ? 'Import failed' : 'Could not read the file', e.message); } finally { setBusy(false); }
  };
  const stateName = states.find((s) => s.id === stateId)?.name;

  return (
    <Modal wide title="Upload Locations" onClose={onClose}
           footer={(
             <>
               <Btn onClick={onClose}>Cancel</Btn>
               <Btn icon={FileSpreadsheet} busy={busy && !preview} onClick={() => run(false)} disabled={!file}>Check File</Btn>
               <Btn kind="primary" icon={UploadCloud} busy={busy && !!preview} disabled={!preview || (!preview.created_total && !preview.updated_total)} onClick={() => run(true)}
                    title={!preview ? 'Check the file first' : undefined}>Import</Btn>
             </>
           )}>
      <div className="space-y-4">
        <div>
          <p className="text-[11px] font-bold text-slate-500 mb-2">1. Select Where the Data Goes</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="State" required>
              <Select className={inputCls()} value={stateId} onChange={(e) => { setStateId(e.target.value); setPicks(['', '', '']); setPreview(null); }}>
                {states.filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            </Field>
            {LEVELS.slice(0, 3).map((l, i) => (
              <Field key={l} label={LABEL[l]} hint={i === 0 || picks[i - 1] ? 'Optional' : undefined}>
                <Select className={inputCls(false, i > 0 && !picks[i - 1])} value={picks[i]} disabled={i > 0 && !picks[i - 1]} onChange={(e) => pick(i, e.target.value)}>
                  <option value="">{i > 0 && !picks[i - 1] ? '—' : `All (file has ${PLURAL[l].toLowerCase()})`}</option>
                  {options[i].map((n) => <option key={n.id} value={n.id}>{n.code} · {n.name}</option>)}
                </Select>
              </Field>
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-600">
            Uploading into <b>{stateName}</b>{picks.filter(Boolean).map((id, i) => <span key={id}> › <b>{options[i].find((n) => n.id === id)?.name || '…'}</b></span>)}.
            {' '}The file adds {LEVELS.slice(anchorLevel === 'STATE' ? 0 : LEVELS.indexOf(anchorLevel) + 1).map((l) => PLURAL[l].toLowerCase()).join(', ')}.
          </p>
        </div>
        <div>
          <p className="text-[11px] font-bold text-slate-500 mb-2">2. Prepare the File</p>
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <span className="text-xs text-slate-600 flex-1 min-w-[200px]">Columns: {cols.map((c) => <code key={c} className="mr-1 rounded bg-white border border-slate-200 px-1 text-[11px]">{c}</code>)}</span>
            <Btn small icon={Download} onClick={() => api.download(`/location-master/template?${qs}`, 'Location_Template.xlsx').catch((e) => toast('error', 'Download failed', e.message))}>Template</Btn>
          </div>
          <p className="mt-1 flex items-start gap-1 text-[11px] text-slate-500"><Info className="w-3.5 h-3.5 shrink-0 mt-px" />Existing codes are updated, new codes added, nothing is deleted. A WFM installation export can be uploaded as it is.</p>
        </div>
        <div>
          <p className="text-[11px] font-bold text-slate-500 mb-2">3. Choose the File and Check It</p>
          <input type="file" accept=".xlsx,.xlsm,.csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); }}
                 className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-[#0b3558] file:px-3 file:py-1.5 file:text-sm file:font-bold file:text-white" />
        </div>
        {preview && <UploadPreview r={preview} />}
      </div>
    </Modal>
  );
}

function UploadPreview({ r }) {
  const levels = ['Project', 'Circle', 'Division', 'Sub-division'];
  const levelRows = levels.filter((l) => r.created[l] || r.updated[l] || r.columns_used.includes(l))
    .map((l) => ({ level: l, created: r.created[l] || 0, updated: r.updated[l] || 0 }));
  return (
    <div className="rounded-lg border border-slate-200">
      <div className={`flex items-center gap-2 px-3 py-2 text-sm font-bold ${r.error_count ? 'bg-amber-50 text-amber-800' : 'bg-emerald-50 text-emerald-800'}`}>
        {r.error_count ? <AlertTriangle className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
        {fmtNum(r.rows, 0)} rows read: {r.created_total} new, {r.updated_total} changed{r.error_count ? `, ${r.error_count} rows with errors (skipped on import)` : ''}.
        {!r.created_total && !r.updated_total && !r.error_count && ' Everything is already in the master.'}
      </div>
      <DataTable value={levelRows} dataKey="level" label="levels" tableClassName="w-full text-sm">
        <Column header="Level" field="level" sortable headerClassName="px-3 py-1.5 text-left" bodyClassName="px-3 py-1.5" />
        <Column header="New" field="created" sortable alignHeader="right" headerClassName="px-3 py-1.5 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums"
                body={(x) => fmtNum(x.created, 0)} />
        <Column header="Changed" field="updated" sortable alignHeader="right" headerClassName="px-3 py-1.5 text-right" bodyClassName="px-3 py-1.5 text-right tabular-nums"
                body={(x) => fmtNum(x.updated, 0)} />
      </DataTable>
      {(r.skipped_other > 0 || r.blank_rows > 0 || r.name_conflicts.length > 0) && (
        <ul className="px-3 py-2 text-xs text-slate-600 space-y-0.5 border-t border-slate-100">
          {r.skipped_other > 0 && <li>{fmtNum(r.skipped_other, 0)} rows belong to another project / circle / division than the one selected and are skipped.</li>}
          {r.blank_rows > 0 && <li>{fmtNum(r.blank_rows, 0)} blank rows ignored.</li>}
          {r.name_conflicts.length > 0 && <li>The same code has different names in the file (first name kept): {r.name_conflicts.slice(0, 5).join('; ')}</li>}
        </ul>
      )}
      {r.errors.length > 0 && (
        <div className="max-h-48 overflow-y-auto border-t border-slate-100">
          <DataTable value={r.errors} label="errors" tableClassName="w-full text-xs">
            <Column header="Row" field="row" sortable headerClassName="px-3 py-1 text-left w-16" bodyClassName="px-3 py-1 tabular-nums" />
            <Column header="Problem" field="message" sortable headerClassName="px-3 py-1 text-left" bodyClassName="px-3 py-1 text-rose-700" />
          </DataTable>
          {r.error_count > r.errors.length && <p className="px-3 py-1 text-[11px] text-slate-500">…and {r.error_count - r.errors.length} more.</p>}
        </div>
      )}
    </div>
  );
}
