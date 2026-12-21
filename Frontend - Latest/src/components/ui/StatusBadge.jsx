import React from 'react';
import { CheckCircle2, AlertCircle, AlertTriangle, Clock } from 'lucide-react';
import { titleCase } from '../../lib/titleCase';

export default function StatusBadge({ status = 'on_track', label, className = '' }) {
  const configs = {
    on_track: {
      bg: 'bg-emerald-50 text-emerald-800 border-emerald-200',
      icon: CheckCircle2,
      defaultLabel: 'On Track'
    },
    active: {
      bg: 'bg-emerald-50 text-emerald-800 border-emerald-200',
      icon: CheckCircle2,
      defaultLabel: 'Active'
    },
    completed: {
      bg: 'bg-emerald-50 text-emerald-800 border-emerald-200',
      icon: CheckCircle2,
      defaultLabel: 'Completed'
    },
    pass: {
      bg: 'bg-emerald-100 text-emerald-800 border-emerald-300',
      icon: CheckCircle2,
      defaultLabel: 'Pass'
    },
    warning: {
      bg: 'bg-amber-50 text-amber-800 border-amber-200',
      icon: AlertTriangle,
      defaultLabel: 'Warning'
    },
    critical_lag: {
      bg: 'bg-rose-50 text-rose-800 border-rose-200',
      icon: AlertCircle,
      defaultLabel: 'Critical Lag'
    },
    critical: {
      bg: 'bg-rose-100 text-rose-800 border-rose-300',
      icon: AlertCircle,
      defaultLabel: 'Critical'
    },
    in_progress: {
      bg: 'bg-sky-50 text-sky-800 border-sky-200',
      icon: Clock,
      defaultLabel: 'In Progress'
    }
  };

  const current = configs[status] || {
    bg: 'bg-slate-100 text-slate-700 border-slate-200',
    icon: CheckCircle2,
    defaultLabel: status
  };

  const Icon = current.icon;
  const displayLabel = titleCase(label || current.defaultLabel);

  return (
    <span className={`inline-flex items-center gap-1 max-w-full px-2 py-0.5 rounded text-[10.5px] font-bold border ${current.bg} ${className}`}>
      <Icon className="w-3 h-3 shrink-0" />
      <span className="min-w-0 truncate">{displayLabel}</span>
    </span>
  );
}
