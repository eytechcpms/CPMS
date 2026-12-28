import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ListChecks, CalendarClock, CalendarCheck, Bell, Users, UserX } from 'lucide-react';
import { api } from '../services/api';
import { placesFor } from './places';
import DkToday from './today/DkToday';
import { CountUp, spotlight } from './modules/kit';
import { titleCase } from '../lib/titleCase';
import { desigCode } from '../lib/designation';

const n = (v) => (v === null || v === undefined || v === '' ? '–' : Number(v).toLocaleString('en-IN'));
const fmtDate = (d) => (d ? new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : '');

/**
 * Each block asks one backend route, only when the person's access opens that module, and
 * renders the moment its own answer arrives (no waiting for the slowest one). The last answers
 * are kept for this browser tab, so coming back to Today shows figures instantly and refreshes them.
 */
const CACHE_KEY = 'dk-home-cache';
const readCache = (uid) => {
  try { const c = JSON.parse(sessionStorage.getItem(CACHE_KEY) || 'null'); return c && c.uid === uid ? c.data : null; } catch { return null; }
};
const writeCache = (uid, data) => {
  try { sessionStorage.setItem(CACHE_KEY, JSON.stringify({ uid, data })); } catch { /* storage full / blocked: no cache */ }
};

const SHOW_NOTIFICATIONS = false; // "Latest Notifications" is hidden

function useHomeData(user) {
  const uid = user?.dbId || user?.id || user?.employeeCode || '';
  const [data, setData] = useState(() => readCache(uid) || {});
  const [asOf, setAsOf] = useState('');
  useEffect(() => {
    const h = (e) => setAsOf(/^\d{4}-\d{2}-\d{2}/.test(e.detail?.asOf || '') ? e.detail.asOf.slice(0, 10) : '');
    window.addEventListener('dk-period', h);
    return () => window.removeEventListener('dk-period', h);
  }, []);
  useEffect(() => {
    let live = true;
    const can = (v) => (user?.allowedViews || []).includes(v);
    const sources = {
      actions: can('action_tracker') && `/action-tracker/report${asOf ? `?on=${asOf}` : ''}`,
      checkins: can('check_in') && '/check-ins?tab=assigned',
      inbox: '/inbox',
      employees: can('employee_master') && '/employees/summary',
    };
    let acc = readCache(uid) || {};
    Object.entries(sources).forEach(([key, path]) => {
      if (!path) return;
      api.req('GET', path)
        .then((r) => (key === 'employees' ? { summary: r } : r))
        .catch((e) => ({ __error: e?.message || 'Could not load' }))
        .then((value) => {
          if (!live) return;
          acc = { ...acc, [key]: value };
          setData(acc);
          writeCache(uid, acc);
        });
    });
    return () => { live = false; };
  }, [uid, asOf]); // eslint-disable-line react-hooks/exhaustive-deps
  return data;
}

/** A status card: the tone (good / warn / bad / accent) colours its edge, glow, dot and icon tile. */
function Tile({ label, value, detail, tone, icon: Icon, onClick }) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag type={onClick ? 'button' : undefined} className={`dk-kpi${Icon ? ' has-ico' : ''}`} data-tone={tone} onClick={onClick} onPointerMove={spotlight}>
      {Icon && <span className="ico" aria-hidden="true"><Icon /></span>}
      <div className="l" title={titleCase(label)}><span>{titleCase(label)}</span></div>
      <div className={`v${tone ? ` ${tone}` : ''}`} title={String(value)}><CountUp value={value} /></div>
      {detail && <div className="d">{detail}</div>}
    </Tag>
  );
}

export default function DkHome({ currentUser, onNavigate, onOpenLink }) {
  const d = useHomeData(currentUser);
  const places = useMemo(() => placesFor(currentUser), [currentUser]);
  const a = d.actions && !d.actions.__error ? d.actions.summary : null;
  const c = d.checkins && !d.checkins.__error ? d.checkins : null;
  const e = d.employees && !d.employees.__error ? d.employees.summary : null;
  const inbox = d.inbox && !d.inbox.__error ? d.inbox : null;
  const errors = [d.actions, d.checkins, d.employees].filter((x) => x?.__error).map((x) => x.__error);
  const designations = e ? Object.entries(e.by_designation || {}).sort((x, y) => y[1] - x[1]) : [];
  // The Delayed / Due this week cards open the Action Tracker already filtered to exactly those tasks (the tracker reads
  // this preset once when it opens).
  const openTracker = (due) => {
    try { sessionStorage.setItem('cpms.actionPreset', JSON.stringify({ due })); } catch { /* ignore */ }
    onNavigate('action_tracker');
  };
  const links = places.flatMap((p) => p.tabs).filter((t) => t.view !== 'home' && t.hint);


  const overdueCard = (
    a && (
            <section className="dk-card">
              <h3>Overdue Actions <small>{n(d.actions.overdue?.length || 0)}</small></h3>
              {(d.actions.overdue || []).length === 0 ? (
                <p className="dk-empty">Nothing is overdue.</p>
              ) : (
                <ul className="dk-list">
                  {d.actions.overdue.slice(0, 6).map((t) => (
                    <li key={t.id}>
                      <button type="button" className="dk-row" onClick={() => onOpenLink('action_tracker', t.id)}>
                        <AlertTriangle style={{ color: 'var(--bad)' }} aria-hidden="true" />
                        <div className="grow"><b>{t.name || t.task_code || 'Task'}</b><span>{[t.task_code, t.accountable, t.target_date && `due ${fmtDate(t.target_date)}`].filter(Boolean).join(' · ')}</span></div>
                        <span className="dk-pill red">{t.days_overdue}d late</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
    )
  );
  const workTiles = a && (
    <div className="dk-strip" aria-label="Actions at a glance" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', marginTop: 'var(--s4)' }}>
      {a && <Tile icon={AlertTriangle} label="Delayed" value={n(a.delayed)} tone="bad" detail="Tasks pending beyond their due dates" onClick={() => openTracker('delayed')} />}
      {a && <Tile icon={CalendarClock} label="Due this week" value={n(a.due_this_week)} tone="warn" detail="Tasks scheduled for completion this week" onClick={() => openTracker('week')} />}
    </div>
  );

  return (
    <div className={`dk-page${d.loading ? ' dk-skeleton' : ''}`}>
      {/* DK's Today first, exactly as Genus_dk draws it (./today/DkToday.jsx). Do not replace it. */}
      <DkToday onNavigate={onNavigate} cardsExtra={workTiles} closeExtra={overdueCard} />

      <div className="dk-hero" style={{ marginTop: 'var(--s5)' }}>
        <h2 style={{ fontSize: 'var(--t-heading)' }}>Your Work in This App</h2>
        <p>
          {currentUser?.roleTitle || currentUser?.roleCode}
          {currentUser?.designationName ? ` · ${currentUser.designationName}` : ''}
        </p>
      </div>

      {errors.length > 0 && <div className="dk-err">Some figures could not be loaded: {errors[0]}</div>}

      {/* Open actions and Unread are hidden; each card takes half the row (col-6) */}
      <div className="dk-strip" aria-label="Today at a glance" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
        {c && <Tile icon={CalendarCheck} label="Check-ins for me" value={n(c.counts?.assigned)} tone="warn" detail={`${n(c.summary?.accepting)} accepting answers`} onClick={() => onNavigate('check_in')} />}
        {e && <Tile icon={Users} label="Active employees" value={n(e.active)} detail={`${n(e.inactive)} inactive`} onClick={() => onNavigate('employee_master')} />}
        {e && <Tile icon={UserX} label="Unlinked managers" value={n(e.unlinked_managers)} tone={e.unlinked_managers ? 'warn' : 'good'} detail="Manager code not in master" onClick={() => onNavigate('employee_master')} />}
      </div>

      <div className="dk-cols">
        {/* Overdue Actions and Latest Notifications side by side, half the row each (col-6) */}
        <div style={{ gridColumn: '1 / -1', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))', alignItems: 'start', gap: 'var(--s4)', minWidth: 0 }}>
          {c && (
            <section className="dk-card">
              <h3>Check-ins Waiting for Me <small>{n(c.items?.length || 0)}</small></h3>
              {(c.items || []).length === 0 ? (
                <p className="dk-empty">No check-in is waiting for your answer.</p>
              ) : (
                <ul className="dk-list">
                  {c.items.slice(0, 6).map((ci) => (
                    <li key={ci.id}>
                      <button type="button" className="dk-row" onClick={() => onOpenLink('check_in', ci.id)}>
                        <div className="grow"><b>{ci.name || ci.code}</b><span>{[ci.period_label, ci.created_by?.name && `from ${ci.created_by.name}`].filter(Boolean).join(' · ')}</span></div>
                        <span className={`dk-pill ${ci.my_status === 'SUBMITTED' ? 'green' : ci.status === 'CLOSED' ? 'none' : 'amber'}`}>
                          {ci.my_status === 'SUBMITTED' ? 'Answered' : ci.status === 'CLOSED' ? 'Closed' : 'To answer'}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          {SHOW_NOTIFICATIONS && inbox && (inbox.items || []).length > 0 && (
            <section className="dk-card">
              <h3>Latest Notifications</h3>
              <ul className="dk-list">
                {inbox.items.slice(0, 5).map((it) => (
                  <li key={it.id}>
                    <button type="button" className="dk-row" onClick={() => it.link_view && onOpenLink(it.link_view, it.link_ref, it.category)}>
                      <div className="grow"><b>{it.title}</b><span>{it.body}</span></div>
                      {!it.is_read && <span className="dk-pill amber">New</span>}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--s4)', minWidth: 0 }}>
          {e && designations.length > 0 && (
            <section className="dk-card">
              <h3>People by Designation <small>{n(e.total)} in all</small></h3>
              <div className="dk-chips">
                {designations.map(([code, count]) => (
                  <button key={code} type="button" className="dk-chip" onClick={() => onNavigate('employee_master')}>
                    {code === 'NONE' ? 'No designation' : desigCode(code)} · {n(count)}
                  </button>
                ))}
              </div>
            </section>
          )}
        </div>
      </div>

      {links.length > 0 && (
            <section className="dk-card" style={{ marginTop: 'var(--s4)' }}>
              <h3>Go To <small>{n(links.length)} pages</small></h3>
              {/* Full width and compact: one row per place, its pages as chips (the hint shows on hover). */}
              <div className="dk-goto">
                {places.filter((p) => p.tabs.some((t) => t.view !== 'home' && t.hint)).map((p) => (
                  <div key={p.id} className="dk-goto-group">
                    <h4>{titleCase(p.label)}</h4>
                    <div className="dk-goto-grid">
                      {p.tabs.filter((t) => t.view !== 'home' && t.hint).map((t) => {
                        const Icon = t.icon;
                        return (
                          <button key={t.view} type="button" className="dk-goto-item" title={t.hint} onClick={() => onNavigate(t.view)}>
                            <Icon aria-hidden="true" /><span>{t.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </section>
      )}
    </div>
  );
}
