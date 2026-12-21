// The DK dashboard modules (data from Genus_dk). One entry per page: its view code (the same code the
// backend module master uses, so Module Access Master can grant or remove it), the place it sits in,
// its label, and the page component (code-split: a module's code loads when it is first opened).
import { lazy } from 'react';
import {
  Gauge, LayoutDashboard, Newspaper, Trophy, ClipboardList, Medal, Network, CalendarRange, CalendarDays,
  CalendarClock, OctagonAlert, Inbox, Users, IdCard, Flag, Megaphone, HeartHandshake, Star, Lightbulb,
  Sigma, IndianRupee, Calculator, Lock, HelpCircle, BarChart3, UserRound, Crosshair,
} from 'lucide-react';

const page = (loader) => lazy(loader);

/** place: one of the ids in ../places.js. files: data files a generic page shows, in order. */
export const DK_MODULES = [
  // Performance
  { view: 'dk_centre', place: 'centre', label: 'Command centre', icon: Gauge, hint: 'The period: what went well, what needs improvement', component: page(() => import('./pages/CentrePage')) },
  // My performance (DK place 1): the person's own figures, card and profile. Shown to the designations in
  // MY_PERFORMANCE_ONLY (../places.js), for whom they are the only tabs of the place.
  { view: 'dk_plan_setting', place: 'setting', label: 'Plan and target setting', icon: Crosshair, hint: 'Share your target among the people under you', component: page(() => import('./pages/TargetSettingPage')) },
  { view: 'dk_mine', place: 'performance', label: 'My performance', icon: BarChart3, hint: 'Your own figures for the period', component: page(() => import('./pages/MinePage')) },
  { view: 'dk_mycard', place: 'performance', label: 'My card', icon: ClipboardList, hint: 'Your own scorecard for the month', component: page(() => import('./pages/MyCardPage')) },
  { view: 'dk_profile', place: 'performance', label: 'My profile', icon: UserRound, hint: 'Who you are, your area and your KPIs', component: page(() => import('./pages/ProfilePage')) },
  { view: 'dk_overview', place: 'performance', label: 'Overview', icon: LayoutDashboard, hint: 'Projects, states, circles and agencies', component: page(() => import('./pages/OverviewPage')) },
  { view: 'dk_briefing', place: 'performance', label: 'Briefing', icon: Newspaper, hint: "The MD's briefing for the period", component: page(() => import('./pages/BriefingPage')) },
  { view: 'dk_scoreboard', place: 'performance', label: 'Scoreboard', icon: Trophy, hint: 'Plan against actual for the period', component: page(() => import('./pages/ScoreboardPage')) },
  { view: 'dk_scorecards', place: 'performance', label: 'Scorecards', icon: ClipboardList, hint: 'Monthly KPI cards per seat', component: page(() => import('./pages/ScorecardsPage')) },
  { view: 'dk_league', place: 'performance', label: 'League', icon: Medal, hint: 'Cohort ranking of seats', component: page(() => import('./pages/LeaguePage')) },
  { view: 'dk_kpi_tree', place: 'performance', label: 'KPI tree', icon: Network, hint: 'Every KPI under its parent', component: page(() => import('./pages/KpiTreePage')) },
  // Plan
  { view: 'dk_next_week', place: 'plan', label: 'Next week', icon: CalendarClock, hint: 'Readiness: manpower, material, sites', component: page(() => import('./pages/NextWeekPage')) },
  { view: 'dk_month_plan', place: 'plan', label: 'Month plan', icon: CalendarDays, hint: 'The plan of each project for the month', component: page(() => import('./pages/MonthPlanPage')) },
  { view: 'dk_year', place: 'plan', label: 'Year', icon: CalendarRange, hint: 'The financial year and the annual plan', component: page(() => import('./pages/YearPage')) },
  // Today and actions: Today, Hindrances, Questions (the Action Tracker's Tasks and Action Taken Report), Work queue.
  // The Action Tracker has no side-bar place of its own any more.
  { view: 'dk_hindrances', place: 'today', label: 'Hindrances', icon: OctagonAlert, hint: 'What blocks the work, and who owns it', component: page(() => import('./pages/HindrancesPage')) },
  { view: 'dk_questions', place: 'today', label: 'Action tracker', icon: HelpCircle, hint: 'Workflow: raise a task, the owner acts on it by the due date, then the Action Taken Report records what was done', component: page(() => import('./pages/QuestionsPage')) },
  { view: 'dk_work', place: 'today', label: 'Work queue', icon: Inbox, hint: 'Decisions and tasks from the command centre', component: page(() => import('./pages/WorkPage')) },
  // My team
  { view: 'dk_team', place: 'team', label: 'Team performance', icon: Users, hint: 'The level below and its figures', component: page(() => import('./pages/TeamPage')) },
  { view: 'dk_hierarchy', place: 'team', label: 'Team hierarchy', icon: Network, hint: 'Who reports to whom, with scores', component: page(() => import('./pages/HierarchyPage')) },
  { view: 'dk_people', place: 'team', label: 'People', icon: IdCard, hint: 'Seat holders and the employee master', component: page(() => import('./pages/PeoplePage')) },
  // Engagement
  { view: 'dk_quests', place: 'engage', label: 'Quests', icon: Flag, hint: 'Quests and boost days', component: page(() => import('./pages/QuestsPage')) },
  { view: 'dk_wall', place: 'engage', label: 'Wall', icon: Megaphone, hint: 'The weekly wall: most improved, top teams', component: page(() => import('./pages/WallPage')) },
  { view: 'dk_recognition', place: 'engage', label: 'Recognition', icon: HeartHandshake, hint: 'Recognitions given and received', component: page(() => import('./pages/RecognitionPage')) },
  { view: 'dk_points', place: 'engage', label: 'Points', icon: Star, hint: 'Points, levels and rules', component: page(() => import('./pages/PointsPage')) },
  { view: 'dk_practices', place: 'engage', label: 'Best practices', icon: Lightbulb, hint: 'Practices shared across the line', component: page(() => import('./pages/PracticesPage')) },
  // Month end
  { view: 'dk_figures', place: 'monthend', label: 'Figures', icon: Sigma, hint: 'Reported figures and what is outstanding', component: page(() => import('./pages/FiguresPage')) },
  { view: 'dk_money', place: 'monthend', label: 'Money', icon: IndianRupee, hint: 'Cost, billing and collection by project', component: page(() => import('./pages/MoneyPage')) },
  { view: 'dk_scoring', place: 'monthend', label: 'Scoring', icon: Calculator, hint: 'Score bands and constants', component: page(() => import('./pages/ScoringPage')) },
  { view: 'dk_close', place: 'monthend', label: 'Month close', icon: Lock, hint: 'Checks before a month is closed', component: page(() => import('./pages/ClosePage')) },
];

export const DK_MODULE_BY_VIEW = Object.fromEntries(DK_MODULES.map((m) => [m.view, m]));
export const isDkModule = (view) => Boolean(DK_MODULE_BY_VIEW[view]);

