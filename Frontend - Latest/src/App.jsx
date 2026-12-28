import ErrorBoundary from './components/ErrorBoundary';
import React, { useState, useEffect, useCallback, useRef, lazy, Suspense } from 'react';
import { Routes, Route, Navigate, Outlet, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import Navbar from './components/Navbar';
import LandingLoginPage from './components/LandingLoginPage';
import Sidebar from './components/Sidebar';
import NotFound from './components/NotFound';
import { PageMetaProvider, usePageMeta } from './components/common/PageMeta';
import DkShell from './dk/DkShell';
import DkHome from './dk/DkHome';
import { DK_UI, DK_HOME, viewMeta, viewsFor, MY_PERFORMANCE_ONLY, isInstaller } from './dk/places';
import TechPage from './dk/modules/pages/TechPage';
import { isDkModule } from './dk/modules/registry';
import { api, SESSION_EXPIRED_EVENT } from './services/api';
import { ROUTES, PLACE_ROOTS, LOGIN_PATH, pathOf, viewOf, homePathOf } from './routes';
import { titleCase } from './lib/titleCase';
import { desigCode } from './lib/designation';

// Module pages load on first open (own code chunks), so the first screen only downloads what it shows.
const RegionDashboard = lazy(() => import('./components/RegionDashboard'));
const StationPage = lazy(() => import('./components/StationPage'));
const ExecutiveDashboard = lazy(() => import('./components/ExecutiveDashboard'));
const DailyFeedModal = lazy(() => import('./components/DailyFeedModal'));
const EmployeeMaster = lazy(() => import('./components/admin/EmployeeMaster'));
const ActionTracker = lazy(() => import('./components/actions/ActionTracker'));
const CheckinModule = lazy(() => import('./components/checkins/CheckinModule'));
const KpiLibrary = lazy(() => import('./components/kpilib/KpiLibrary'));
const DataApis = lazy(() => import('./components/kpilib/DataApis'));
const KpiAccessMaster = lazy(() => import('./components/kpiaccess/KpiAccessMaster'));
const ModuleAccessMaster = lazy(() => import('./components/admin/ModuleAccessMaster'));
const WeekCalendar = lazy(() => import('./components/admin/WeekCalendar'));
const MonthCalendar = lazy(() => import('./components/admin/MonthCalendar'));
const LeagueSettings = lazy(() => import('./components/admin/LeagueSettings'));
const InstallationData = lazy(() => import('./components/admin/InstallationData'));
const CallKpi = lazy(() => import('./components/admin/CallKpi'));
const RoleMaster = lazy(() => import('./components/admin/RoleMaster'));
const RoleAssignment = lazy(() => import('./components/admin/RoleAssignment'));
const Approvals = lazy(() => import('./components/approvals/Approvals'));
const LocationMaster = lazy(() => import('./components/admin/LocationMaster'));
const MasterData = lazy(() => import('./components/admin/MasterData'));
const PageData = lazy(() => import('./components/admin/PageData'));
const TeamTargets = lazy(() => import('./components/targets/TeamTargets'));
const TeamTree = lazy(() => import('./components/team/TeamTree'));
const MyPlan = lazy(() => import('./components/targets/MyPlan'));
// The DK dashboard modules (data from Genus_dk JSON for now): src/dk/modules/registry.js.
const DkModule = lazy(() => import('./dk/modules/DkModule'));

const PageLoading = () => (
  <div className="dkm-loading" role="status" aria-busy="true" aria-label="Loading"><span className="dkm-spinner" /></div>
);

export function normalizeServerUser(serverUser, token) {
  const targetVal = Number(serverUser.target_summary?.total_target_meters || 0);
  const installedVal = Number(serverUser.target_summary?.total_installed_meters || 0);
  const pctNum = Number(serverUser.target_summary?.completion_percent || 0);
  const initials = (serverUser.full_name || 'U')
    .split(' ')
    .map((p) => p[0])
    .join('')
    .substring(0, 2)
    .toUpperCase();

  return {
    dbId: serverUser.id,
    id: serverUser.employee_code || serverUser.username,
    employeeCode: serverUser.employee_code,
    username: serverUser.username,
    name: serverUser.full_name,
    email: serverUser.email,
    roleCode: serverUser.role_code,
    roles: serverUser.roles || [],
    designationCode: serverUser.designation_code,
    designationName: serverUser.designation_name,
    roleTitle: serverUser.role_title,
    label: serverUser.role_title,
    level: serverUser.section || 'Rajasthan Rollout',
    employeeType: desigCode(serverUser.employee_type), // shown only; EH is displayed as SH
    hierarchyLevel: serverUser.hierarchy_level,
    badgeColor: serverUser.badge_color || 'bg-indigo-600',
    avatar: initials,
    defaultView: serverUser.default_view,
    // My performance, My card and My profile only for the designations in places.js MY_PERFORMANCE_ONLY (CPM)
    allowedViews: viewsFor(serverUser.allowed_views || [], serverUser.designation_code, serverUser.hierarchy_level),
    allowedModules: serverUser.allowed_modules || [],
    modules: serverUser.modules || [],
    permissions: serverUser.permissions || [],
    directReports: serverUser.direct_reports || [],
    reportingManagerId: serverUser.reporting_manager_id,
    reportingManagerName: serverUser.reporting_manager_name,
    section: serverUser.section,
    department: serverUser.department,
    stats: {
      scopeTitle: serverUser.target_summary?.scope || serverUser.section || 'Rajasthan Rollout',
      targetMeters: targetVal.toLocaleString(),
      installedMeters: installedVal.toLocaleString(),
      completionPercent: `${pctNum.toFixed(1)}%`,
      kpiCount: serverUser.target_summary?.kpi_count || 0,
    },
    token: token || api.getToken(),
  };
}

/** May this person open this page? Today (DK home) is open to everyone signed in, in DK mode only. */
export const canOpen = (user, view) => (view === DK_HOME ? DK_UI && Boolean(user) : Boolean(user?.allowedViews?.includes(view)));

const sameAccess = (a, b) => a.allowedViews.join() === b.allowedViews.join()
  && a.allowedModules.join() === b.allowedModules.join()
  && a.permissions.join() === b.permissions.join();

/* ------------------------------------------------------------------ session */

/** The signed-in person, kept in step with the server. `checking` is true while a saved token is confirmed. */
function useSession() {
  const startToken = api.getToken();
  const [currentUser, setCurrentUser] = useState(() => {
    // Instant start: draw the app from the profile saved at sign-in (no wait for the network).
    const exp = startToken ? api.tokenExpiryMs(startToken) : 0;
    // An expired access token is fine while a refresh token is there: the first request renews it.
    const stored = (exp && exp > Date.now()) || api.getRefreshToken() ? api.getStoredUser() : null;
    try { return stored ? normalizeServerUser(stored, startToken) : null; } catch { return null; }
  });
  const [checking, setChecking] = useState(() => Boolean(startToken) && !currentUser);

  const signOut = useCallback(() => {
    api.logout();
    api.clearToken();
    api.clearStoredUser();
    setCurrentUser(null);
    setChecking(false);
  }, []);

  // Confirm the saved token with /auth/me and apply any access change made since.
  useEffect(() => {
    if (!startToken) return;
    api.getMe()
      .then((me) => {
        if (!me) { signOut(); return; }
        api.setStoredUser(me);
        const fresh = normalizeServerUser(me, startToken);
        setCurrentUser((cur) => (cur && JSON.stringify(cur) === JSON.stringify(fresh) ? cur : fresh));
      })
      .catch(() => {})
      .finally(() => setChecking(false));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Pick up access changes made by the administrator when the person comes back to the tab.
  useEffect(() => {
    if (!currentUser) return undefined;
    const onFocus = () => {
      api.getMe().then((me) => {
        if (!me) return;
        api.setStoredUser(me);
        const fresh = normalizeServerUser(me, api.getToken());
        if (!sameAccess(fresh, currentUser)) setCurrentUser(fresh);
      }).catch(() => {});
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [currentUser]);

  // Renew the access token 5 minutes before it ends (refresh token); sign out only when the server says the session
  // is over (refresh token expired / revoked) or there is no token at all. A busy server just means "try again".
  useEffect(() => {
    if (!currentUser) return undefined;
    window.addEventListener(SESSION_EXPIRED_EVENT, signOut);
    const check = async () => {
      const token = api.getToken();
      if (!token) { signOut(); return; }
      const exp = api.tokenExpiryMs(token);
      if (!exp || Date.now() < exp - 5 * 60 * 1000) return;
      const ok = await api.refreshSession();
      if (ok === false && Date.now() >= exp) signOut();
    };
    const timer = setInterval(check, 30000);
    check();
    return () => { window.removeEventListener(SESSION_EXPIRED_EVENT, signOut); clearInterval(timer); };
  }, [currentUser, signOut]);

  return { currentUser, setCurrentUser, checking, signOut };
}

/* ------------------------------------------------------------------ guards */

/** Auth guard: pages behind it need a signed-in person; anyone else goes to /login and comes back after. */
function RequireAuth({ session, children }) {
  const location = useLocation();
  if (session.checking) return <PageLoading />;
  if (!session.currentUser) {
    return <Navigate to={LOGIN_PATH} replace state={{ from: `${location.pathname}${location.search}` }} />;
  }
  return children;
}

/** Access guard: a page the person's role does not open shows the not-found page at its own address. */
function RequireView({ user, view, children }) {
  const navigate = useNavigate();
  if (!canOpen(user, view)) {
    return <NotFound attempted={titleCase(viewMeta(view).label)} onHome={() => navigate(homePathOf(user, DK_UI))} />;
  }
  return children;
}

/** /performance, /plan…: the first page of that place the person may open. */
function PlaceIndex({ user, views }) {
  const navigate = useNavigate();
  const first = views.find((v) => canOpen(user, v));
  if (first) return <Navigate to={pathOf(first)} replace />;
  return <NotFound onHome={() => navigate(homePathOf(user, DK_UI))} />;
}

/** "/": old e-mail links (/?view=check_in&checkin=<id>) go to the page's address; otherwise home or sign-in. */
function RootRedirect({ user }) {
  const [params] = useSearchParams();
  const view = params.get('view');
  if (view) {
    const rest = new URLSearchParams(params);
    rest.delete('view');
    const q = rest.toString();
    return <Navigate to={`${pathOf(view)}${q ? `?${q}` : ''}`} replace />;
  }
  return <Navigate to={user ? homePathOf(user, DK_UI) : LOGIN_PATH} replace />;
}

/* ------------------------------------------------------------------ pages */

/** One page of the app. Open-state that used to live in memory is in the address now, so it can be linked:
 *  /check-in?checkin=<id>, /setup/kpi-library?kpi=<code>, /action-tracker?task=<id>&tab=CHAT,
 *  /performance/station-cockpit?station=<id>. */
function ViewPage({ view, ctx }) {
  const { currentUser, go, openFeed, addSignal } = ctx;
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const clear = (...keys) => {
    const next = new URLSearchParams(params);
    keys.forEach((k) => next.delete(k));
    setParams(next, { replace: true });
  };
  const task = params.get('task');

  switch (view) {
    case DK_HOME: if (isInstaller(currentUser)) return <TechPage />;
      return <DkHome currentUser={currentUser} onNavigate={go} onOpenLink={ctx.openLink} />;
    case 'region': return <RegionDashboard currentUser={currentUser} onLogout={ctx.logout} onOpenFeedModal={openFeed}
      onSelectStation={(id) => go('station', { station: id })} />;
    case 'station': return <StationPage currentUser={currentUser} onLogout={ctx.logout} stationId={params.get('station') || 'st-04'}
      openAddSignal={addSignal} onBackToRegion={() => { if (canOpen(currentUser, 'region')) go('region'); }} />;
    case 'executive': return <ExecutiveDashboard currentUser={currentUser} onLogout={ctx.logout} onNavigateView={(v) => go(v)} />;
    // DK UI: the Action Tracker lives in Today and actions > Questions (Tasks / Action Taken Report); its old
    // address and every link to it (bell, e-mails, Today) go there with the task to open.
    case 'action_tracker': if (DK_UI) {
      const next = new URLSearchParams(params);
      if (next.get('sub') !== 'report') next.set('sub', 'tasks');
      return <Navigate to={`${pathOf('dk_questions')}?${next.toString()}`} replace />;
    }
    return <ActionTracker currentUser={currentUser}
      openTask={task ? { id: task, tab: params.get('tab') || 'ACTIVITY', n: location.key } : null} onOpened={() => clear('task', 'tab')} />;
    case 'check_in': return <CheckinModule currentUser={currentUser} openId={params.get('checkin')} onOpened={() => clear('checkin')} />;
    case 'kpi_library': return <KpiLibrary openCode={params.get('kpi')} onOpened={() => clear('kpi')} />;
    case 'data_apis': return <DataApis />;
    case 'kpi_access': return <KpiAccessMaster key="admin" mode="admin" />;
    case 'team_kpi_access': return <KpiAccessMaster key="manager" mode="manager" />;
    case 'week_calendar': return <WeekCalendar />;
    case 'month_calendar': return <MonthCalendar />;
    case 'league_settings': return <LeagueSettings />;
    case 'install_data': return <InstallationData currentUser={currentUser} />;
    case 'kpi_call': return <CallKpi />;
    case 'role_master': return <RoleMaster />;
    case 'role_assignment': return <RoleAssignment />;
    case 'approvals': return <Approvals />;
    case 'location_master': return <LocationMaster currentUser={currentUser} />;
    case 'master_data': return <MasterData />;
    case 'page_data': return <PageData />;
    case 'team_targets': return <TeamTargets />;
    case 'team_tree': return <TeamTree />;
    case 'my_plan': return <MyPlan summaryOnly={MY_PERFORMANCE_ONLY.includes(String(currentUser?.designationCode || '').toUpperCase())} />;
    case 'module_access': return <ModuleAccessMaster />;
    case 'employee_master': return <EmployeeMaster currentUser={currentUser} />;
    default:
      if (DK_UI && isDkModule(view)) return <DkModule view={view} currentUser={currentUser} onNavigate={go} />;
      return <NotFound attempted={view} onHome={() => go(null)} />;
  }
}

/** The default (non-DK) UI's page title, now that pages no longer draw their own. */
function ClassicTitle({ view }) {
  const { sub } = usePageMeta();
  if (!view) return null;
  const meta = viewMeta(view);
  return (
    <div className="px-4 sm:px-6 pt-5">
      <h1 className="text-2xl font-extrabold text-[#0d2a44]">{titleCase(meta.label)}</h1>
      {(sub || meta.hint) && <p className="text-sm text-slate-500">{sub || meta.hint}</p>}
    </div>
  );
}

/** The signed-in frame: the DK shell (VITE_USE_DK_UI=true) or the default Genus UI, around the routed page. */
function AppLayout({ ctx }) {
  const location = useLocation();
  const view = viewOf(location.pathname);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  useEffect(() => { window.scrollTo({ top: 0 }); }, [location.pathname]);
  useEffect(() => { setMobileSidebarOpen(false); }, [location.pathname]);

  // a page that fails to draw shows a message with Reload / Go to Today (the frame stays), not a blank screen
  const page =<ErrorBoundary resetKey={location.pathname}><Suspense fallback={<PageLoading />}><Outlet /></Suspense></ErrorBoundary>;
  const feedModal = ctx.feedOpen && (
    <Suspense fallback={null}><DailyFeedModal isOpen onClose={() => ctx.setFeedOpen(false)} /></Suspense>
  );

  if (DK_UI) {
    return (
      <>
        <DkShell currentUser={ctx.currentUser} currentView={view} onNavigate={ctx.go} onLogout={ctx.logout}
          onOpenLink={ctx.openLink} onOpenFeedModal={ctx.openFeed} onOpenAddModal={ctx.openAddInstallation}>
          {page}
        </DkShell>
        {feedModal}
      </>
    );
  }
  return (
    <div className="classic-app-shell min-h-screen bg-[#f8fafd] flex flex-col selection:bg-orange-100 selection:text-orange-900 font-sans">
      <Navbar currentView={view} setCurrentView={ctx.go} currentUser={ctx.currentUser} onLogout={ctx.logout}
        onToggleSidebar={() => setMobileSidebarOpen((open) => !open)} mobileSidebarOpen={mobileSidebarOpen}
        onOpenFeedModal={ctx.openFeed} onOpenLink={ctx.openLink} />
      <div className="flex-1 flex items-start">
        {mobileSidebarOpen && (
          <button
            type="button"
            className="classic-sidebar-backdrop"
            aria-label="Close module navigation"
            onClick={() => setMobileSidebarOpen(false)}
          />
        )}
        <Sidebar currentView={view} setCurrentView={ctx.go} currentUser={ctx.currentUser} onLogout={ctx.logout}
          mobileOpen={mobileSidebarOpen} onCloseMobile={() => setMobileSidebarOpen(false)}
          onOpenFeedModal={ctx.openFeed} onOpenAddModal={ctx.openAddInstallation} />
        <main className="classic-app-main flex-1 overflow-y-auto min-w-0">
          <ClassicTitle view={view} />
          {page}
        </main>
      </div>
      {feedModal}
    </div>
  );
}

/** /login: the landing page with the sign-in card. A signed-in person is sent on to where they were going. */
function LoginRoute({ session }) {
  const navigate = useNavigate();
  const location = useLocation();
  const from = typeof location.state?.from === 'string' && location.state.from !== LOGIN_PATH ? location.state.from : null;
  if (session.currentUser) return <Navigate to={from || homePathOf(session.currentUser, DK_UI)} replace />;
  const onLoginSuccess = (user) => {
    session.setCurrentUser(user);
    navigate(from || homePathOf(user, DK_UI), { replace: true });
  };
  return (
    <div className="min-h-screen bg-[#f8fafd] flex flex-col selection:bg-orange-100 selection:text-orange-900 font-sans">
      <Navbar currentView="landing" setCurrentView={() => {}} currentUser={null} onLogout={() => {}} onOpenFeedModal={() => {}} onOpenLink={() => {}} />
      <main className="flex-1 min-w-0"><LandingLoginPage onLoginSuccess={onLoginSuccess} /></main>
    </div>
  );
}

/* ------------------------------------------------------------------ app */

export default function App() {
  const session = useSession();
  const { currentUser } = session;
  const navigate = useNavigate();
  const [feedOpen, setFeedOpen] = useState(false);
  const [addSignal, setAddSignal] = useState(0);
  const userRef = useRef(currentUser);
  userRef.current = currentUser;

  /** Open a page by its view code, with optional address parameters. A page the role cannot open shows not-found. */
  const go = useCallback((view, params) => {
    const target = view ? pathOf(view) : homePathOf(userRef.current, DK_UI);
    const q = params ? new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== '')).toString() : '';
    navigate(`${target}${q ? `?${q}` : ''}`);
  }, [navigate]);

  /** Notification links: the page plus the record to open on it. */
  const openLink = useCallback((view, ref, category) => {
    if (!canOpen(userRef.current, view)) return;
    if (view === 'check_in') return go(view, { checkin: ref });
    if (view === 'kpi_library') return go(view, { kpi: ref });
    if (view === 'action_tracker' && ref) {
      const tab = category === 'ACTION_CHAT' ? 'CHAT' : category === 'ACTION_COMMENT' ? 'COMMENT' : 'ACTIVITY';
      return go(view, { task: ref, tab });
    }
    return go(view);
  }, [go]);

  const logout = useCallback(() => {
    session.signOut();
    navigate(LOGIN_PATH, { replace: true });
  }, [session, navigate]);

  const ctx = {
    currentUser, go, openLink, logout, feedOpen, setFeedOpen, addSignal,
    openFeed: () => setFeedOpen(true),
    openAddInstallation: () => { go('station'); setAddSignal((n) => n + 1); },
  };

  return (
    <PageMetaProvider>
      <Routes>
        <Route path={LOGIN_PATH} element={<LoginRoute session={session} />} />
        <Route path="/" element={session.checking ? <PageLoading /> : <RootRedirect user={currentUser} />} />
        <Route element={<RequireAuth session={session}><AppLayout ctx={ctx} /></RequireAuth>}>
          {ROUTES.map(({ view, path }) => (
            <Route key={view} path={path} element={<RequireView user={currentUser} view={view}><ViewPage view={view} ctx={ctx} /></RequireView>} />
          ))}
          {PLACE_ROOTS.map(({ path, views }) => (
            <Route key={path} path={path} element={<PlaceIndex user={currentUser} views={views} />} />
          ))}
          <Route path="*" element={<NotFound onHome={() => go(null)} />} />
        </Route>
      </Routes>
    </PageMetaProvider>
  );
}


