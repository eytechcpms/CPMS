import {
  Home, LayoutDashboard, ListChecks, CalendarCheck, UserCheck, Settings, Building2, Radio,
  UserCog, Shield, BookOpen, Plug, KeyRound, ShieldCheck, Target, PartyPopper, Landmark, CalendarDays, Database, Crosshair,
  ClipboardList, MapPin, Upload, PlayCircle, Network, Gauge, ListTree, Medal,
} from 'lucide-react';
import { DK_MODULES } from './modules/registry';

/** Read from Frontend/.env: VITE_USE_DK_UI=true switches to the DK interface after sign-in. */
export const DK_UI = String(import.meta.env.VITE_USE_DK_UI || '').toLowerCase() === 'true';

/** The DK home page; always open in DK mode, never in the default UI. */
export const DK_HOME = 'home';

const VIEW_META = {
  home: { label: 'Today', icon: Home },
  executive: { label: 'HQ overview', icon: LayoutDashboard },
  region: { label: 'Circle scorecard', icon: Building2 },
  station: { label: 'Station cockpit', icon: Radio },
  action_tracker: { label: 'Action tracker', icon: ListChecks, hint: 'Tasks, owners and due dates' },
  check_in: { label: 'Check-in', icon: CalendarCheck, hint: 'Weekly and monthly reviews' },
  team_kpi_access: { label: 'Team KPI access', icon: UserCheck, hint: 'Share KPIs with your team' },
  team_targets: { label: 'Team targets', icon: Crosshair, hint: 'Set monthly KPI targets for your team' },
  team_tree: { label: 'Team tree', icon: Network, hint: 'Who works under whom, with each person\'s KPI scores' },
  my_plan: { label: 'My plan', icon: ClipboardList, hint: 'Workflow: your manager gives you a target, you plan against it, the plan goes for approval, then actuals are tracked against it' },
  employee_master: { label: 'Employee Master', icon: UserCog, hint: 'People, designations and reporting lines' },
  kpi_library: { label: 'KPI Library', icon: BookOpen, hint: 'Definitions, versions and approvals' },
  data_apis: { label: 'Data APIs & Formulas', icon: Plug, hint: 'Sources the KPI engine reads' },
  kpi_access: { label: 'KPI Access Master', icon: KeyRound, hint: 'Who sees which KPI' },
  location_master: { label: 'Location Master', icon: MapPin, hint: 'State › Project › Circle › Division › Sub-division' },
  master_data: { label: 'Master Data', icon: ListTree, hint: 'Departments, sub-departments, job roles, grades and the other HR lists' },
  install_data: { label: 'Installation Data', icon: Database, hint: 'WFM installations and MI KPIs by area' },
  kpi_call: { label: 'Call KPI', icon: PlayCircle, hint: 'Get any KPI for a place and a period' },
  week_calendar: { label: 'Week Calendar', icon: CalendarDays, hint: 'How each month splits into weeks' },
  month_calendar: { label: 'Month Calendar', icon: CalendarCheck, hint: 'Holidays and working days of each month' },
  league_settings: { label: 'League Settings', icon: Medal, hint: 'Leading / Steady / Lagging limits of the Meter Installation league' },
  module_access: { label: 'Module Access Master', icon: ShieldCheck, hint: 'Which role opens which module' },
  approvals: { label: 'Approvals', icon: UserCheck, hint: 'Requests to your manager, and their life cycle' },
  role_assignment: { label: 'Role Assignment', icon: UserCheck, hint: 'Who holds which role' },
  role_master: { label: 'Role Master', icon: Shield, hint: 'Create and manage access roles' },
  page_data: { label: 'Page data', icon: Upload, hint: 'Upload the data a page shows; sample data until then' },
  // The DK dashboard modules (data from Genus_dk): see ./modules/registry.js.
  ...Object.fromEntries(DK_MODULES.map((m) => [m.view, { label: m.label, icon: m.icon, hint: m.hint }])),
};

/** A field installer: designation INSTALLER (see Backend/scripts/create_installer_logins.py). */
export const isInstaller = (user) => String(user?.designationCode || '').toUpperCase() === 'INSTALLER';

const dkViews = (place) => DK_MODULES.filter((m) => m.place === place).map((m) => m.view);

/* Places of work, in DK order: the person's own work first, back office (Month end, Setup) last under a rule. */
export const PLACES = [
  // As DK: the side bar says "Today and actions" when the place holds more than the Today page (navLabel); the
  // addresses keep the short label (/today, /today/job-card ...), so old links to /today still open.
  // Work queue (dk_work) is hidden from Today and actions for now; its page stays (re-enable by removing the filter).
  { id: 'today', label: 'Today', navLabel: 'Today and actions', icon: Home, views: ['home', ...dkViews('today').filter((v) => v !== 'dk_work')] },
  // Own sidebar entry; its tab strip also shows the Performance tabs (tabsAlso), so they stay one click away.
  { id: 'centre', label: 'Command centre', icon: Gauge, tabsAlso: 'performance', views: dkViews('centre') },
  { id: 'performance', label: 'Performance', icon: LayoutDashboard, views: [...dkViews('performance'), 'executive', 'region', 'station'] },
  // Next week, Month plan and Year are hidden for now (their pages stay; re-enable with ...dkViews('plan') in views).
  { id: 'plan', label: 'Plan', icon: Target, views: ['my_plan'] },
  // Plan and target setting: the manager shares their target among the people under them (a CPM: among the CIs).
  { id: 'setting', label: 'Plan and target setting', icon: Crosshair, views: dkViews('setting') },
  // No "Action tracker" place: its Tasks and Action Taken Report are tabs of Today and actions > Questions, and the
  // old address /action-tracker (UNLISTED below) sends there.
  { id: 'checkin', label: 'Check-in', icon: CalendarCheck, views: ['check_in'] },
  { id: 'approvals', label: 'Approvals', icon: UserCheck, views: ['approvals'] },
  // Team targets (team_targets) is no longer a tab of My team: the target given to the team is not shown there.
  { id: 'team', label: 'My team', icon: UserCheck, views: ['team_tree', ...dkViews('team'), 'team_kpi_access'] },
  { id: 'engage', label: 'Engagement', icon: PartyPopper, views: dkViews('engage') },
  { id: 'monthend', label: 'Month end', icon: Landmark, office: true, views: dkViews('monthend') },
  { id: 'setup', label: 'Setup', icon: Settings, office: true,
    views: ['employee_master', 'master_data', 'location_master', 'kpi_library', 'data_apis', 'kpi_access', 'install_data', 'kpi_call', 'week_calendar', 'month_calendar', 'league_settings', 'role_master', 'role_assignment', 'module_access', 'page_data'] },
];

/* My performance, as DK lays it out for a seat of the line: the place holds only the person's own pages (My
 * performance, My card, My profile), and the area's pages move to "My team performance". For now only the
 * designations listed here get it; for everyone else the three pages stay closed and nothing moves. */
export const MY_PERFORMANCE_ONLY = ['EH', 'CPM', 'CI', 'DI', 'SDI']; // EH = SH
const MINE_VIEWS = ['dk_mine', 'dk_mycard', 'dk_profile'];
// Pages My performance replaces for those designations: the scoreboard (the same figures) and the MD's briefing.
const REPLACED_BY_MINE = ['dk_scoreboard', 'dk_briefing'];
// Performance pages whose tab takes the module master's name (wherever the layout puts them); not the three own pages.
const PERF_NAMED = new Set([...dkViews('performance'), 'executive', 'region', 'station'].filter((v) => !MINE_VIEWS.includes(v)));
// My team (dk_team) is hidden from this list and KPI tree moved to My performance (see layoutFor).
// Team KPI access (which KPIs the people below get, and their weightage) is the last tab.
const TEAM_TABS = ['dk_overview', 'dk_scorecards', 'dk_league', 'dk_hierarchy', 'team_kpi_access'];
const minePerson = (designation) => MY_PERFORMANCE_ONLY.includes(String(designation || '').toUpperCase());
// Top management (JMD > MD > COO, above the State Head): Today and actions, Command Centre (the Briefing only), then
// My performance and My team performance as the line has them. Their Briefing and Scoreboard pages stay open.
export const TOP_MANAGEMENT = ['JMD', 'MD', 'COO'];
const topPerson = (designation) => TOP_MANAGEMENT.includes(String(designation || '').toUpperCase());
// CGM and above: every designation above the State Head (hierarchy level below 0: JMD, MD, COO, CGM, VP, CFO ...).
// They see only Today and actions, Command Centre, My performance and My team performance (see layoutFor).
export const isCgmAbove = (user) => !!user && String(user.roleCode || '').toUpperCase() !== 'ADMIN'
  && (Number(user.hierarchyLevel) < 0 || topPerson(user.designationCode));

/** The pages a person may open, after the module access: the My performance layout above, by designation. */
export function viewsFor(views, designation, hierarchyLevel) {
  const top = topPerson(designation) || Number(hierarchyLevel) < 0;
  const mine = minePerson(designation) || top;
  return (views || []).filter((v) => (mine ? (top || !REPLACED_BY_MINE.includes(v)) : !MINE_VIEWS.includes(v)));
}

/** The places in the order and grouping this person gets (see MY_PERFORMANCE_ONLY). */
function layoutFor(user) {
  const top = isCgmAbove(user) || topPerson(user?.designationCode);
  if (!minePerson(user?.designationCode) && !top) return PLACES;
  const byId = Object.fromEntries(PLACES.map((p) => [p.id, p]));
  const perf = byId.performance, team = byId.team;
  // My plan (the plan against the target the manager gave) is the fourth tab here for a CPM; there is no Plan place of its own.
  // My card is hidden (its scorecard now sits on the My scorecard tab). Tabs: My profile, My scorecard, My plan, KPI tree.
  const mine = { ...perf, label: 'My performance', views: ['dk_profile', 'dk_mine', 'my_plan', 'dk_kpi_tree'], labels: { dk_mine: 'My scorecard', my_plan: 'My plan' } };
  // My team performance, as DK lists it for a CPM: My team, Overview, Scorecards, League, Org chart, KPI tree - and
  // nothing else (no People, Team KPI access, HQ overview, Circle scorecard or Station cockpit).
  const teamPerf = { ...team, label: 'My team performance', views: TEAM_TABS,
    labels: { dk_team: 'My team', dk_scorecards: 'Team scorecard', dk_hierarchy: 'Org chart', team_kpi_access: 'Team KPI access' } };
  // CGM and above: only these four places, nothing else in the side bar
  const keep = (p) => !top || ['today', 'centre', 'performance'].includes(p.id);
  return PLACES.filter((p) => p.id !== 'team' && p.id !== 'plan' && keep(p)).map((p) => {
    if (p.id === 'performance') return [mine, teamPerf];
    // Command Centre sits right below Today and actions; for top management it holds the Briefing only (no other tab)
    if (p.id === 'centre') return top ? { ...p, label: 'Command Centre', tabsAlso: undefined, views: ['dk_briefing'] } : { ...p, tabsAlso: undefined }; // My performance keeps its own three tabs
    return p;
  }).flat();
}

/** Pages with an address but no place in the side bar: { view, path }. */
export const UNLISTED = [{ view: 'action_tracker', path: '/action-tracker' }];

export function viewMeta(view) {
  return VIEW_META[view] || { label: view, icon: LayoutDashboard };
}

/** Places the user may open, each with only the pages (tabs) their access allows. */
export function placesFor(user) {
  // A field installer (login made from the WFM installer id) gets one page: their own installations.
  if (isInstaller(user)) {
    return [{ id: 'today', label: 'My installations', icon: Home, views: [DK_HOME],
      tabs: [{ view: DK_HOME, label: 'My installations', icon: Home }] }];
  }
  const allowed = new Set([DK_HOME, ...(user?.allowedViews || [])]);
  // The Action Tracker tab (page dk_questions) follows the Action Tracker module in the Module Access Master
  if (allowed.has('action_tracker')) allowed.add('dk_questions');
  // A dashboard's own name from the module master, when the backend sends one.
  const names = {};
  for (const m of user?.modules || []) {
    if (m.view_code && !m.anchor && !m.action_type && !names[m.view_code]) names[m.view_code] = m.name;
  }
  return layoutFor(user).map((p) => {
    const tabs = p.views.filter((v) => allowed.has(v)).map((v) => ({
      view: v,
      label: p.labels?.[v] || (names[v] && PERF_NAMED.has(v) ? names[v] : viewMeta(v).label),
      icon: viewMeta(v).icon,
      hint: viewMeta(v).hint,
    }));
    return { ...p, label: p.navLabel && tabs.length > 1 ? p.navLabel : p.label, tabs };
  }).filter((p) => p.tabs.length);
}

export function placeOf(places, view) {
  return places.find((p) => p.tabs.some((t) => t.view === view)) || null;
}

/** Quick actions the module master gives the user (daily feed, log an installation). */
export function actionsFor(user) {
  return (user?.modules || []).filter((m) => m.action_type);
}




