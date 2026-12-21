import React from 'react';
import { ShieldAlert } from 'lucide-react';
import Button from './Button';

export default function RedItemBanner({
  title,
  owner,
  deadline = '24 Hours',
  zone,
  actionText = 'Dispatch Lineman',
  onAction,
  secondaryActionText,
  onSecondaryAction,
  className = ''
}) {
  return (
    <div className={`bg-gradient-to-r from-rose-50/90 to-orange-50/90 border-l-4 border-rose-500 rounded-xl p-4 sm:p-5 shadow-xs ${className}`}>
      <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <ShieldAlert className="w-5 h-5 text-rose-600 mt-0.5 shrink-0" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="min-w-0 text-xs sm:text-sm font-bold text-slate-900 [overflow-wrap:anywhere]">
                {title}
              </h4>
              <span className="bg-rose-100 text-rose-800 text-[10px] font-bold px-2 py-0.5 rounded whitespace-nowrap">
                High Priority
              </span>
            </div>
            <p className="text-xs text-slate-600 mt-0.5 [overflow-wrap:anywhere]">
              Assigned Owner: <strong className="text-slate-800">{owner}</strong> • SLA Deadline: {deadline} {zone && `• Zone: ${zone}`}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
          {onAction && (
            <Button
              variant="secondary"
              size="sm"
              onClick={onAction}
              className="text-rose-700 border-rose-300 hover:bg-rose-50 flex-1 md:flex-initial"
            >
              {actionText}
            </Button>
          )}
          {onSecondaryAction && (
            <Button
              variant="navy"
              size="sm"
              onClick={onSecondaryAction}
              className="flex-1 md:flex-initial"
            >
              {secondaryActionText}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
