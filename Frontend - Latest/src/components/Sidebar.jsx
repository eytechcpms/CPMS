import React, { useEffect, useState } from 'react';
import genusLogoWhite from '../assets/genus-logo-white.png';
import {
  LayoutDashboard,
  TrendingUp,
  Building2,
  Activity,
  AlertTriangle,
  Radio,
  Database,
  Users,
  FileCheck,
  PlusCircle,
  Wifi,
  ShieldCheck,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  GitBranch,
  LogOut,
  UserCog,
  ListChecks,
  CalendarCheck,
  BookOpen,
  Plug,
  KeyRound,
  UserCheck,
  CalendarDays,
  MapPin,
  PlayCircle,
  Network,
  ListTree
} from 'lucide-react';

const ICON_MAP = {
  Network,
  ListTree,
  LayoutDashboard,
  TrendingUp,
  Building2,
  Activity,
  AlertTriangle,
  Radio,
  Database,
  Users,
  FileCheck,
  PlusCircle,
  Wifi,
  ShieldCheck,
  RefreshCw,
  GitBranch,
  UserCog,
  ListChecks,
  CalendarCheck,
  BookOpen,
  Plug,
  KeyRound,
  UserCheck,
  CalendarDays,
  MapPin,
  PlayCircle,
};

export default function Sidebar({
  currentView,
  setCurrentView,
  currentUser,
  onOpenFeedModal,
  onOpenAddModal,
  onLogout,
  mobileOpen = false,
  onCloseMobile
}) {
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    if (mobileOpen) setCollapsed(false);
  }, [mobileOpen]);

  const employeeType = currentUser?.employeeType || 'USER';
  // The DK dashboard modules (view codes dk_*) are drawn only in the DK UI (VITE_USE_DK_UI=true).
  // Daily Feed / Log Installation (action modules) are hidden everywhere for now.
  const userModules = (currentUser?.modules || []).filter((m) => !String(m.view_code || '').startsWith('dk_')
    && !['open_feed_modal', 'open_add_modal'].includes(m.action_type));

  // Group modules by category in sort_order
  const grouped = [];
  const categoryMap = new Map();
  for (const m of userModules) {
    if (!categoryMap.has(m.category)) {
      const grp = { category: m.category, items: [] };
      categoryMap.set(m.category, grp);
      grouped.push(grp);
    }
    categoryMap.get(m.category).items.push(m);
  }

  const handleItemClick = (item) => {
    onCloseMobile?.();
    if (item.action_type === 'open_feed_modal') {
      if (onOpenFeedModal) onOpenFeedModal();
      return;
    }
    if (item.action_type === 'open_add_modal') {
      if (onOpenAddModal) onOpenAddModal();
      return;
    }
    if (item.view_code) {
      setCurrentView(item.view_code);
      if (item.anchor) {
        setTimeout(() => {
          const el = document.getElementById(item.anchor);
          if (el) el.scrollIntoView({ behavior: 'smooth' });
        }, 150);
      }
    }
  };

  return (
    <aside
      className={`classic-sidebar bg-[#061e32] text-slate-200 border-r border-[#0d2a44] transition-all duration-300 flex flex-col z-40 select-none shadow-xl shrink-0 sticky top-16 self-start h-[calc(100vh-4rem)] overflow-y-auto ${
        collapsed ? 'w-[72px]' : 'w-[260px]'
      }${mobileOpen ? ' classic-sidebar-open' : ''}`}
    >
      {!collapsed ? (
        <div className="px-4 py-3 bg-[#051726] border-b border-slate-800/80 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <img
              src={genusLogoWhite}
              alt="Genus Power"
              className="h-6 w-auto object-contain block"
            />
            <div className="h-4 w-[1px] bg-slate-700/80"></div>
            <span className="text-[10px] font-extrabold tracking-wider text-slate-300 uppercase font-brand">
              Modules
            </span>
          </div>
          <button
            onClick={() => setCollapsed(true)}
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-white/10 transition"
            title="Collapse sidebar"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
        </div>
      ) : (
        <div className="py-3 px-2 bg-[#051726] border-b border-slate-800/80 flex flex-col items-center">
          <button
            onClick={() => setCollapsed(false)}
            className="p-1.5 rounded text-slate-400 hover:text-white hover:bg-white/10 transition"
            title="Expand sidebar"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* User Role & Target Progress */}
      <div className="p-3.5 border-b border-slate-800/80 bg-[#07243c]">
        <div className="flex items-center justify-between">
          {!collapsed ? (
            <div className="flex items-center gap-2.5 overflow-hidden">
              <div className={`w-8 h-8 rounded-lg ${currentUser?.badgeColor || 'bg-indigo-600'} text-white flex items-center justify-center font-extrabold text-xs shadow-xs shrink-0`}>
                {currentUser?.avatar || employeeType}
              </div>
              <div className="overflow-hidden">
                <div className="flex items-center gap-1.5">
                  <span className="text-[10px] font-extrabold uppercase bg-amber-400 text-slate-950 px-1.5 py-0.2 rounded font-sans tracking-wide">
                    {employeeType}
                  </span>
                  <p className="text-xs font-bold text-white truncate">{currentUser?.name}</p>
                </div>
                <p className="text-[10px] text-slate-400 truncate mt-0.5">
                  ID: {currentUser?.employeeCode} • {currentUser?.roleTitle}
                </p>
              </div>
            </div>
          ) : (
            <div className="mx-auto">
              <div className={`w-9 h-9 rounded-lg ${currentUser?.badgeColor || 'bg-indigo-600'} text-white flex items-center justify-center font-extrabold text-xs shadow-xs`} title={`${employeeType}: ${currentUser?.name}`}>
                {employeeType}
              </div>
            </div>
          )}
        </div>

      </div>

      {/* Navigation modules are rendered dynamically based on user access */}
      <div className="flex-1 overflow-y-auto px-2 py-4 space-y-5 custom-scrollbar">
        {grouped.map((group) => (
          <div key={group.category} className="space-y-1">
            {!collapsed ? (
              <h4 className="px-3 text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1.5">
                {group.category}
              </h4>
            ) : (
              <div className="w-6 mx-auto border-t border-slate-800 my-2"></div>
            )}

            {group.items.map((item) => {
              const Icon = ICON_MAP[item.icon] || LayoutDashboard;
              const isActive = item.view_code && currentView === item.view_code && !item.anchor;

              return (
                <button
                  key={item.code}
                  onClick={() => handleItemClick(item)}
                  title={collapsed ? item.name : undefined}
                  className={`w-full flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium transition-all group relative ${
                    isActive
                      ? 'bg-[#195584] text-white shadow-sm font-semibold'
                      : 'text-slate-300 hover:bg-white/5 hover:text-white'
                  }`}
                >
                  <Icon className={`w-4 h-4 shrink-0 transition-transform group-hover:scale-110 ${
                    isActive ? 'text-[#f26522]' : 'text-slate-400 group-hover:text-amber-400'
                  }`} />

                  {!collapsed && (
                    <div className="flex items-center justify-between flex-1 overflow-hidden">
                      <span className="truncate text-left">{item.name}</span>
                      {item.badge_text && (
                        <span className={`text-[9px] font-bold px-1.5 py-0.5 rounded ml-1 shrink-0 ${item.badge_color || 'bg-slate-700 text-slate-300'}`}>
                          {item.badge_text}
                        </span>
                      )}
                    </div>
                  )}

                  {isActive && (
                    <span className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-[#f26522] rounded-r"></span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>

      {/* Sidebar Footer */}
      <div className="p-3 border-t border-slate-800/80 bg-[#051726] text-[11px] text-slate-400 space-y-2.5">
        {onLogout && (
          <button
            type="button"
            onClick={onLogout}
            title="Sign out"
            className={`w-full flex items-center justify-center gap-2 rounded-md bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs py-2 transition-colors cursor-pointer ${collapsed ? 'px-0' : 'px-3'}`}
          >
            <LogOut className="w-3.5 h-3.5" />
            {!collapsed && <span>Sign out</span>}
          </button>
        )}
        {!collapsed ? (
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[10px]">
              <span className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                <span>{currentUser?.roleCode || 'RBAC'}</span>
              </span>
              <span className="text-slate-400 font-mono">{userModules.length} modules</span>
            </div>
            <p className="text-[10px] text-slate-400 truncate">
              {currentUser?.stats?.scopeTitle || 'System Active'}
            </p>
          </div>
        ) : (
          <div className="flex justify-center" title="System Active">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse"></span>
          </div>
        )}
      </div>
    </aside>
  );
}
