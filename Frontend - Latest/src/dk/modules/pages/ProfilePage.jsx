import React, { useMemo, useState } from 'react';
import { startMonth } from '../../frozen';
import { useDk } from '../../data/dkData';
import { Page, Card, Select, num, usePaged } from '../kit';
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
  const { items: kpiRows, pager: kpiPager } = usePaged(kpis, 10, 'KPIs', [10, 25, 50, 100]);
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
                  <>
                    {/* no sideways scroll: the table fits its card and the words wrap */}
                    <div className="dkm-tbl-wrap" style={{ overflowX: 'visible' }}>
                      <table className="dkm-tbl" style={{ tableLayout: 'fixed' }}>
                        <colgroup><col style={{ width: '38%' }} /><col /></colgroup>
                        <thead><tr><th>KPI</th><th>Description</th></tr></thead>
                        <tbody>
                          {kpiRows.map((k) => (
                            <tr key={k.code}>
                              <td style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}><b>{k.name}</b><span className="sub">{k.code}</span></td>
                              <td style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{has(k.definition) ? k.definition : '–'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {kpiPager}
                  </>
                )}
          {kpis.length > 0 && <p className="dkm-note">Your KPIs for the month with their descriptions. Weights, targets and how you did against them are on My scorecard.</p>}
        </Card>
      </div>
    </Page>
  );
}
