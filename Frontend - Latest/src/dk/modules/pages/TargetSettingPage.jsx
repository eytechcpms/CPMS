import React, { useEffect, useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { Target, Users, Flag, Scale } from 'lucide-react';
import { useDk, clearDk } from '../../data/dkData';
import { api } from '../../../services/api';
import { Page, Loaded, Card, Strip, Select, Pill, int, num, pct, toneOfPct } from '../kit';
import './mine.css';
import './targetsetting.css';

/**
 * Plan and target setting (DK): the meter-installation target given to you for the month, and the share you give each CI
 * under you. Split it by their uploaded plan or equally, edit any share, save. Read from target-setting/<month>; saved
 * through PUT /targets/team (the same target the CI sees on My plan and the scorecards use).
 */
const KPI = 'GEN_001';
const monthOptions = () => {
  const t = new Date(), out = [];
  for (let i = -2; i < 10; i += 1) {
    const d = new Date(t.getFullYear(), t.getMonth() - i, 1);
    out.push({ id: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) });
  }
  return out;
};
const splitWhole = (total, shares) => {
  const n = shares.length;
  if (!n) return [];
  const w = shares.map((s) => Math.max(+s || 0, 0));
  const sum = w.reduce((a, b) => a + b, 0) || 0;
  const ww = sum > 0 ? w : w.map(() => 1), tot = sum > 0 ? sum : n;
  const raw = ww.map((x) => (total * x) / tot), out = raw.map(Math.floor);
  let left = Math.round(total) - out.reduce((a, b) => a + b, 0);
  [...raw.keys()].sort((a, b) => (raw[b] - out[b]) - (raw[a] - out[a])).forEach((i) => { if (left > 0) { out[i] += 1; left -= 1; } });
  return out;
};

export default function TargetSettingPage({ module }) {
  const months = useMemo(monthOptions, []);
  const now = `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, '0')}`;
  const [month, setMonth] = useState(startMonth(months));
  const state = useDk(`target-setting/${month}`);
  return (
    <Page title={module?.label || 'Plan and target setting'} sub="Share your target among the people under you"
      tools={<Select label="Month" options={months} value={month} onChange={setMonth} />}>
      <Loaded state={state}>{(d) => <Body key={`${month}-${d.allocated}`} d={d} month={month} reload={() => { clearDk(); state.retry(); }} />}</Loaded>
    </Page>
  );
}

function Body({ d, month, reload }) {
  const rows = d.people || [];
  const [edit, setEdit] = useState(() => Object.fromEntries(rows.map((r) => [r.id, r.target == null ? '' : String(r.target)])));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  useEffect(() => { setEdit(Object.fromEntries(rows.map((r) => [r.id, r.target == null ? '' : String(r.target)]))); }, [d]);
  const mine = d.mine;
  const given = rows.reduce((a, r) => a + (+edit[r.id] || 0), 0);
  const left = mine ? mine.target - given : null;
  const dirty = rows.some((r) => String(r.target ?? '') !== String(edit[r.id] ?? ''));
  const setAll = (vals) => setEdit(Object.fromEntries(rows.map((r, i) => [r.id, String(vals[i])])));
  const byPlan = () => {
    const all = rows.every((r) => r.plan != null && r.plan > 0);
    setAll(splitWhole(mine.target, all ? rows.map((r) => r.plan) : rows.map(() => 1)));
    setMsg(all ? 'Split by each person’s uploaded plan.' : 'Not everyone has an uploaded plan, so the split is equal.');
  };
  const save = async () => {
    const items = [];
    for (const r of rows) {
      const v = String(edit[r.id] ?? '').trim();
      const n = v === '' ? null : Number(v);
      if (n != null && (Number.isNaN(n) || n < 0)) { setMsg(`${r.name}: enter a number of 0 or more.`); return; }
      if (String(r.target ?? '') !== (n == null ? '' : String(n))) items.push({ employee_id: r.id, kpi_code: KPI, target_value: n });
    }
    setBusy(true);
    try {
      const r = await api.req('PUT', '/targets/team', { period: month, manager_id: null, items });
      setMsg(`Saved ${r.saved} target${r.saved === 1 ? '' : 's'}.`);
      reload();
    } catch (e) { setMsg(`Not saved: ${e.message}`); } finally { setBusy(false); }
  };
  return (
    <div className="ts">
      <Strip label="Target" items={[
        { label: 'Target given to you', value: mine ? int(mine.target) : '–', icon: Target, sub: mine ? `by ${mine.setBy || 'your manager'}` : 'No target set for you this month' },
        { label: 'Your plan', value: mine?.plan != null ? int(mine.plan) : '0', icon: Flag, sub: mine?.plan != null ? 'uploaded' : 'No plan available' },
        { label: `Given to your ${d.childRole || 'CI'}s`, value: int(given), icon: Users, sub: `${rows.length} ${d.childRole || 'CI'}${rows.length === 1 ? '' : 's'}` },
        { label: 'Still to give', value: left == null ? '–' : int(left), icon: Scale, tone: left == null ? undefined : left === 0 ? 'green' : left < 0 ? 'red' : 'amber', sub: left == null ? '' : left === 0 ? 'Fully shared' : left < 0 ? 'More than your target' : 'Not yet shared' },
      ]} />
      {d.message && <Card><p className="dkm-empty">{d.message}</p></Card>}
      {rows.length > 0 && (
        <Card title={`${d.kpi.name} · ${d.monthLabel}`} note={d.locked ? 'This month is locked' : null}
          right={d.canEdit && mine ? (
            <span className="ts-act">
              <button type="button" onClick={byPlan}>Split by plan</button>
              <button type="button" onClick={() => { setAll(splitWhole(mine.target, rows.map(() => 1))); setMsg('Split equally.'); }}>Split equally</button>
              <button type="button" className="go" disabled={!dirty || busy} onClick={save}>{busy ? 'Saving…' : 'Save targets'}</button>
            </span>
          ) : null}>
          <div className="ts-scroll">
            <table className="ts-t">
              <thead><tr><th>{d.childRole || 'CI'}</th><th>Area</th><th className="num">Plan (uploaded)</th><th className="num">Target</th><th className="num">Share</th><th className="num">Actual</th><th className="num">Of target</th><th>Set by</th></tr></thead>
              <tbody>
                {rows.map((r) => {
                  const v = +edit[r.id] || 0;
                  const ach = v > 0 && r.actual != null ? (r.actual / v) * 100 : null;
                  return (
                    <tr key={r.id}>
                      <td><b>{r.name}</b><small>{r.code}</small></td>
                      <td>{r.area || '–'}</td>
                      <td className="num">{r.plan != null ? int(r.plan) : <span className="dkm-muted">–</span>}</td>
                      <td className="num">{d.canEdit ? <input type="number" min="0" value={edit[r.id] ?? ''} onChange={(e) => setEdit({ ...edit, [r.id]: e.target.value })} aria-label={`Target for ${r.name}`} /> : (r.target != null ? int(r.target) : '–')}</td>
                      <td className="num">{mine && v ? pct((v / mine.target) * 100, 1) : '–'}</td>
                      <td className="num">{r.actual != null ? int(r.actual) : '–'}</td>
                      <td className="num">{ach == null ? '–' : <Pill tone={toneOfPct(ach)}>{pct(ach, 1)}</Pill>}</td>
                      <td>{r.setBy ? <>{r.setBy}<small>{r.source === 'MANAGER' ? 'Manager' : r.source === 'ADMIN' ? 'Admin' : r.source}</small></> : <span className="dkm-muted">Not set</span>}</td>
                    </tr>
                  );
                })}
                <tr className="all"><td colSpan="3"><b>Total</b></td><td className="num"><b>{int(given)}</b></td><td className="num">{mine ? pct((given / mine.target) * 100, 1) : '–'}</td><td className="num">{int(rows.reduce((a, r) => a + (r.actual || 0), 0))}</td><td colSpan="2" /></tr>
              </tbody>
            </table>
          </div>
          {msg && <p className="dkm-note" role="status">{msg}</p>}
          <p className="dkm-note">The target you give is their target on My plan and the scorecard. {d.canEdit ? 'Each share is a whole number; the total should equal your target.' : 'You can see these targets but not change them.'}</p>
        </Card>
      )}
    </div>
  );
}


