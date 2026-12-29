import React, { useEffect, useState } from 'react';
import { Loader2, Save, Medal } from 'lucide-react';
import { api } from '../../services/api';
import { clearDk } from '../../dk/data/dkData';

/**
 * Setup > League Settings: the Meter Installation league (My Team Performance > League).
 *   MI Achievement = actual MI / planned MI x 100  (GEN_001)
 *   Leading  >= "Leading from"      Steady  "Steady from" up to just below "Leading from"      Lagging  below "Steady from"
 * GET / PUT /dk-data/league-config (admin only to save).
 */
const FIELDS = [
  ['leading_min', 'Leading from (%)', 'MI Achievement at or above this is Leading.', '0.01'],
  ['steady_min', 'Steady from (%)', 'At or above this (and below Leading) is Steady; below it is Lagging.', '0.01'],
  ['top_n', 'Leading performers shown', 'How many top seats the League page lists.', '1'],
  ['page_size', 'Rows per page', 'Default page size of the league table.', '1'],
];

export default function LeagueSettings() {
  const [v, setV] = useState(null);
  const [can, setCan] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  useEffect(() => {
    api.req('GET', '/dk-data/league-config').then((r) => { setV(r.config); setCan(r.canEdit); })
      .catch((e) => setMsg({ ok: false, text: e.message || 'Could not load the settings.' }));
  }, []);
  if (!v) return <div className="p-6 text-sm text-slate-500">{msg ? msg.text : <Loader2 className="h-4 w-4 animate-spin" />}</div>;
  const lead = Number(v.leading_min), steady = Number(v.steady_min);
  const bad = !(steady < lead);
  const set = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }));
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.req('PUT', '/dk-data/league-config', {
        leading_min: Number(v.leading_min), steady_min: Number(v.steady_min), top_n: Number(v.top_n), page_size: Number(v.page_size) });
      setV(r.config); clearDk();
      setMsg({ ok: true, text: 'Saved. The League page uses these limits straight away.' });
    } catch (e) { setMsg({ ok: false, text: e.message || 'Could not save.' }); } finally { setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4">
      <div className="flex items-center gap-3">
        <span className="grid h-10 w-10 place-items-center rounded-xl bg-[#0d2a44] text-white"><Medal className="h-5 w-5" /></span>
        <div>
          <h2 className="text-lg font-bold text-[#0d2a44]">League Settings</h2>
          <p className="text-xs text-slate-500">Meter Installation league: how seats are classed Leading, Steady or Lagging.</p>
        </div>
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <p className="mb-3 rounded-md bg-slate-50 px-3 py-2 text-sm font-semibold text-[#0d2a44]">MI Achievement (%) = Actual MI ÷ Planned MI × 100</p>
        <div className="grid gap-4 sm:grid-cols-2">
          {FIELDS.map(([k, label, hint, step]) => (
            <label key={k} className="text-xs font-semibold text-slate-600">{label}
              <input type="number" step={step} value={v[k]} disabled={!can} onChange={set(k)}
                className="mt-1 block w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-sm text-[#0d2a44] disabled:bg-slate-50" />
              <span className="mt-1 block text-[11px] font-normal text-slate-400">{hint}</span>
            </label>
          ))}
        </div>
        <div className="mt-4 grid gap-2 text-sm sm:grid-cols-3">
          <div className="rounded-lg bg-emerald-50 px-3 py-2 text-emerald-700"><b>Leading</b><br />≥ {lead}%</div>
          <div className="rounded-lg bg-blue-50 px-3 py-2 text-blue-700"><b>Steady</b><br />{steady}% – {Math.round((lead - 0.01) * 100) / 100}%</div>
          <div className="rounded-lg bg-rose-50 px-3 py-2 text-rose-700"><b>Lagging</b><br />&lt; {steady}%</div>
        </div>
        {bad && <p className="mt-3 text-xs text-rose-600">Steady from must be lower than Leading from.</p>}
        <div className="mt-4 flex items-center gap-3">
          <button type="button" disabled={!can || busy || bad} onClick={save}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0d2a44] px-3.5 py-2 text-sm font-semibold text-white disabled:opacity-50">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} Save settings
          </button>
          {!can && <span className="text-xs text-slate-500">Only an admin can change these.</span>}
          {msg && <span className={`text-xs ${msg.ok ? 'text-emerald-700' : 'text-rose-600'}`}>{msg.text}</span>}
        </div>
      </div>
    </div>
  );
}
