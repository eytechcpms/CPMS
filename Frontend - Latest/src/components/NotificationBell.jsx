import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Bell, CheckCheck, CalendarCheck, ListChecks, MessageSquare, MessagesSquare, BookOpen } from 'lucide-react';
import { api, INBOX_EVENT } from '../services/api';

const ago = (iso) => {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
};

const KIND = {
  CHECKIN: { icon: CalendarCheck, tone: 'bg-sky-50 text-sky-600', label: 'check-in' },
  ACTION: { icon: ListChecks, tone: 'bg-orange-50 text-[#f26522]', label: 'task update' },
  ACTION_COMMENT: { icon: MessageSquare, tone: 'bg-indigo-50 text-indigo-600', label: 'comment' },
  ACTION_CHAT: { icon: MessagesSquare, tone: 'bg-emerald-50 text-emerald-600', label: 'chat message' },
  KPI: { icon: BookOpen, tone: 'bg-violet-50 text-violet-600', label: 'KPI library update' },
};
const FILTERS = [['all', 'All'], ['ACTION', 'Tasks'], ['MESSAGES', 'Messages'], ['CHECKIN', 'Check-ins'], ['KPI', 'KPIs']];
const inFilter = (f, c) => f === 'all' || (f === 'MESSAGES' ? c === 'ACTION_COMMENT' || c === 'ACTION_CHAT' : c === f);

/** In-app notification inbox: Action Tracker activity, unread comments/chat and check-ins. */
export default function NotificationBell({ onOpenLink, variant }) {
  const dk = variant === 'dk'; // the DK shell's glass top bar (styles in dk/dk.css)
  const [data, setData] = useState({ unread: 0, items: [] });
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('all');
  const ref = useRef(null);

  const load = useCallback(() => { api.inbox.list().then(setData).catch(() => {}); }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    let pending;
    const onChange = () => { clearTimeout(pending); pending = setTimeout(load, 400); };
    window.addEventListener(INBOX_EVENT, onChange);
    return () => { clearInterval(t); clearTimeout(pending); window.removeEventListener(INBOX_EVENT, onChange); };
  }, [load]);

  useEffect(() => {
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  const click = async (n) => {
    setOpen(false);
    if (!n.is_read) api.inbox.read(n.id).then(setData).catch(() => {});
    if (n.link_view) onOpenLink(n.link_view, n.link_ref, n.category);
  };

  const unreadBy = data.unread_by || {};
  const summary = Object.entries(unreadBy).map(([c, n]) => `${n} ${KIND[c]?.label || 'update'}${n === 1 ? '' : 's'}`).join(' · ');
  const items = data.items.filter((n) => inFilter(filter, n.category));
  const unreadIn = (k) => Object.entries(unreadBy).filter(([c]) => inFilter(k, c)).reduce((s, [, n]) => s + n, 0);

  return (
    <div ref={ref} className="relative">
      <button onClick={() => { setOpen((o) => !o); if (!open) load(); }} aria-label={`Notifications (${data.unread} unread)`}
              title={summary || 'No unread notifications'}
              className={dk ? 'dk-icon-btn' : 'relative p-2 rounded-lg hover:bg-white/10 text-slate-200 hover:text-white transition'}>
        <Bell className="w-5 h-5" />
        {data.unread > 0 && (
          <span className={dk ? 'dk-bell-badge' : 'absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#f26522] text-white text-[10px] font-extrabold flex items-center justify-center ring-2 ring-[#0b3558]'}>
            {data.unread > 99 ? '99+' : data.unread}
          </span>
        )}
      </button>
      {open && (
        <div className={dk
          ? 'dk-pop absolute right-0 mt-3 w-[380px] max-w-[calc(100vw-1.5rem)] z-50 overflow-hidden'
          : 'absolute right-0 mt-2 w-[360px] max-w-[calc(100vw-1.5rem)] bg-white text-slate-800 rounded-lg shadow-xl border border-slate-200 z-50 overflow-hidden'}>
          <div className="px-3 pt-2.5 pb-2 border-b border-slate-100">
            <div className="flex items-center justify-between">
              <p className="text-sm font-bold text-[#0d2a44]">Notifications {data.unread > 0 && <span className="text-[11px] font-semibold text-[#f26522]">· {data.unread} unread</span>}</p>
              {data.unread > 0 && (
                <button onClick={() => api.inbox.readAll().then(setData).catch(() => {})} className="text-[11px] font-semibold text-[#195584] hover:underline flex items-center gap-1">
                  <CheckCheck className="w-3.5 h-3.5" /> Mark all read
                </button>
              )}
            </div>
            {summary && <p className="text-[11px] text-slate-500 mt-0.5">{summary}</p>}
            <div className="flex gap-1 mt-2" role="tablist">
              {FILTERS.map(([k, l]) => {
                const n = unreadIn(k);
                return (
                  <button key={k} role="tab" aria-selected={filter === k} onClick={() => setFilter(k)}
                          className={`text-[11px] font-semibold rounded-full px-2.5 py-1 border ${filter === k ? 'bg-[#0b3558] text-white border-[#0b3558]' : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'}`}>
                    {l}{n > 0 && <span className={`ml-1 ${filter === k ? 'text-orange-200' : 'text-[#f26522]'}`}>{n}</span>}
                  </button>
                );
              })}
            </div>
          </div>
          <ul className="max-h-[380px] overflow-y-auto divide-y divide-slate-100">
            {items.length === 0 && <li className="px-3 py-6 text-center text-xs text-slate-400">You're all caught up</li>}
            {items.map((n) => {
              const k = KIND[n.category] || KIND.ACTION;
              const Icon = k.icon;
              return (
                <li key={n.id}>
                  <button onClick={() => click(n)} className={`w-full text-left px-3 py-2.5 flex gap-2.5 hover:bg-slate-50 ${n.is_read ? '' : 'bg-orange-50/50'}`}>
                    <span className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${k.tone}`}><Icon className="w-4 h-4" /></span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center justify-between gap-2">
                        <span className={`text-xs ${n.is_read ? 'font-semibold' : 'font-extrabold'} text-slate-800 truncate`}>{n.title}</span>
                        <span className="text-[10px] text-slate-400 whitespace-nowrap">{ago(n.created_at)}</span>
                      </span>
                      {n.body && <span className="block text-[11px] text-slate-500 line-clamp-2">{n.body}</span>}
                    </span>
                    {!n.is_read && <span className="w-2 h-2 rounded-full bg-[#f26522] mt-1.5 shrink-0" />}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
