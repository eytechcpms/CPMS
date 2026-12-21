import React, { useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { useDk } from '../../data/dkData';
import { Page, Card, Select, num } from '../kit';
import { LINE_ROLES } from './MinePage';
import './mine.css';

/**
 * My profile (DK /profile): who the person is (from the employee master, as the sign-in sends it), the area they hold
 * and the KPIs they carry this month with their weight and target (scorecard-card/<own role>/<month>). No email or
 * phone number is shown, as in DK.
 */
const has = (v) => v != null && v !== '';
const figure = (v) => (has(v) ? String(num(v, 2)).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '') : '–');

export default function ProfilePage({ module, currentUser: u }) {
  const months = useMemo(() => {
    const t = new Date(), out = [];
    for (let i = 0; i < 12; i += 1) {
      const x = new Date(t.getFullYear(), t.getMonth() - i, 1);
      out.push({ id: `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`, label: x.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) });
    }
    return out;
  }, []);
  const [month, setMonth] = useState(startMonth(months));
  const dc = String(u?.designationCode || '').toUpperCase();
  const role = LINE_ROLES.includes(dc) ? dc : null;
  const state = useDk(role ? `scorecard-card/${role}/${month}` : null);
  const c = state.data?.card && (!u?.employeeCode || state.data.card.empCode === u.employeeCode) ? state.data.card : null;
  const kpis = (c?.kpis || []);
  const initials = String(u?.name || '?').split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
  const facts = [
    ['Employee ID', u?.employeeCode],
    ['Designation', u?.designationName || c?.roleTitle || u?.roleTitle],
    ['Access role', (u?.roles || []).map((r) => (typeof r === 'string' ? r : r?.name || r?.code)).filter(Boolean).join(', ') || u?.roleCode],
    ['Reports to', u?.reportingManagerName],
    ['Area', c?.area],
    ['Project', c?.project],
    ['Department', u?.department],
    ['Section', u?.section],
  ].filter(([, v]) => has(v));
  return (
    <Page title={module?.label || 'My profile'} sub="Who you are, your area and the KPIs you carry"
      tools={<Select label="Month" options={months} value={month} onChange={setMonth} />}>
      <div className="dkm-grid c2">
        <Card title="About you">
          <div className="mn-who" style={{ marginBottom: 'var(--s4)' }}>
            <span className="mn-av" aria-hidden="true">{initials}</span>
            <div><b>{u?.name || '–'}</b><span>{[u?.designationName || u?.roleTitle, c?.area].filter(Boolean).join(' · ')}</span></div>
          </div>
          <dl className="dkm-kv">
            {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
          </dl>
          <p className="dkm-note">From the employee master. A change is made there by an administrator.</p>
        </Card>
        <Card title="Your KPIs" note={c ? c.monthLabel : ''}>
          {!role ? <p className="dkm-empty">KPIs are carried by a seat of the line (SH, CPM, CI, DI or SDI).</p>
            : state.loading && !state.data ? <p className="dkm-empty">Loading…</p>
              : !kpis.length ? <p className="dkm-empty">{state.data?.message || state.error || 'No KPI targets are set for you for this month.'}</p>
                : (
                  <div className="dkm-tbl-wrap">
                    <table className="dkm-tbl">
                      <thead><tr><th>KPI</th><th className="num">Weight</th><th className="num">Plan</th><th className="num">Target</th><th>UOM</th></tr></thead>
                      <tbody>
                        {kpis.map((k) => (
                          <tr key={k.code}>
                            <td><b>{k.name}</b><span className="sub">{k.code}</span></td>
                            <td className="num">{has(k.weight) ? `${figure(k.weight)}%` : '–'}</td>
                            <td className="num">{has(k.plan) ? figure(k.plan) : '–'}</td>
                            <td className="num">{has(k.target) ? (k.targetLabel || figure(k.target)) : '–'}</td>
                            <td>{k.unit || '–'}</td>
                          </tr>
                        ))}
                        <tr><td><b>Total</b></td><td className="num"><b>{figure(Math.round(kpis.reduce((a, k) => a + (k.weight || 0), 0) * 100) / 100)}%</b></td><td /><td /><td /></tr>
                      </tbody>
                    </table>
                  </div>
                )}
          {kpis.length > 0 && <p className="dkm-note">Weights and targets as set for the month. How you did against them is on My card.</p>}
        </Card>
      </div>
    </Page>
  );
}
