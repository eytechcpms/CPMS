import React from 'react';
import { CountUp, spotlight } from '../../dk/modules/kit';
import { titleCase } from '../../lib/titleCase';

/**
 * The app's status card (same look as the DK KPI cards: tone-coloured glow, rim, foot bar, hover lift + spotlight).
 *   <StatCard label="Active" value={12} icon={UserCheck} tone="good" />
 *   <StatCard label="Never-Comm" value={120} pct="4.2%" code="GEN_004" hint="…" tone="bad" />
 *   <StatCard … onClick={…} active />   // a filter button; `active` marks the filter that is on
 * tone: primary (default) | good | warn | bad | accent | teal | violet
 */
export default function StatCard({ label, value, pct, code, sub, hint, icon: Icon, tone, onClick, active, className = '' }) {
  const Tag = onClick ? 'button' : 'div';
  const text = titleCase(String(label ?? ''));
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      aria-pressed={onClick ? !!active : undefined}
      title={hint || undefined}
      data-tone={tone || undefined}
      onPointerMove={spotlight}
      className={`dk-kpi stat-card${Icon ? ' has-ico' : ''}${active ? ' is-on' : ''} ${className}`}
    >
      {Icon && <span className="ico" aria-hidden="true"><Icon /></span>}
      <div className="l" title={text}><span>{text}</span></div>
      <div className="stat-vrow">
        <div className="v" title={String(value ?? '')}><CountUp value={value ?? '—'} /></div>
        {pct != null && pct !== '' && <span className="stat-pct">{pct}</span>}
      </div>
      {(code || sub) && (
        <div className="stat-meta">
          {code && <span className="stat-code">{code}</span>}
          {sub && <span className="stat-sub">{sub}</span>}
        </div>
      )}
    </Tag>
  );
}
