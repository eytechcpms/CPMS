import React, { useState, useEffect } from 'react';
import genusLogo from '../assets/genus-logo.png';
// Imported (not /public) so the built file names carry a content hash: an edited image always reaches
// browsers instead of an old cached copy.
import loginPageBg from '../assets/login/login-page-bg.webp';
import loginMeters from '../assets/login/login-meters.webp';
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  Database,
  Radio,
  TrendingUp,
  Clock,
  ShieldCheck,
  Users,
  KeyRound,
  FileSpreadsheet,
  ChevronRight,
  ExternalLink,
  UserPlus,
  LogIn,
  Check,
  Server,
  QrCode,
  Eye,
  EyeOff,
  Lock,
  User,
  MapPin,
  Camera,
  Gauge
} from 'lucide-react';
import { api } from '../services/api';
import { SortableTable } from './ui/sortable';
import { normalizeServerUser } from '../App';
import GetAppPanel from './GetAppPanel';
import { isStandalone, wasInstalled } from '../lib/install';
import { desigCode } from '../lib/designation';

/** Product line shown on the login hero, white on the dark hero. */
function ProductLine() {
  return (
    <>
      <div className="inline-flex items-center gap-2 rounded-full bg-white/10 backdrop-blur px-3 py-1 border border-white/20 text-[10.5px] font-bold tracking-[0.12em] uppercase text-[#8fe3ea]">
        <Activity className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
        Performance management for meter installation
      </div>
      <h1 className="mt-4 text-[28px] sm:text-4xl xl:text-[clamp(36px,3vw,52px)] font-extrabold tracking-tight leading-[1.08] text-white">
        Every meter, every installer,{' '}
        <span className="bg-gradient-to-r from-[#5cc8ff] via-[#5fe0d0] to-[#a6f08a] bg-clip-text text-transparent">every day</span>{' '}
        on one scorecard.
      </h1>
      <p className="mt-3 max-w-[520px] text-[14px] sm:text-[15px] leading-relaxed text-slate-300">
        Track installations, quality gates and team performance in real time — from HQ down to every station.
      </p>
    </>
  );
}

/** The four contractual quality gates, floating around the meters on wide screens. */
const QUALITY_GATES = [
  { icon: MapPin, label: 'Geotag within 20 m', pos: 'top-[6%] left-[2%]' },
  { icon: Camera, label: 'Tamper seal photo', pos: 'top-[14%] right-[0%]' },
  { icon: Gauge, label: 'Legacy final reading', pos: 'bottom-[18%] left-[0%]' },
  { icon: Radio, label: 'Live MDM packet', pos: 'bottom-[8%] right-[4%]' },
];

function GateChip({ icon: Icon, label, className = '', delay = 0 }) {
  return (
    <div
      className={`flex items-center gap-2 rounded-xl bg-white/10 backdrop-blur-md border border-white/20 shadow-[0_8px_24px_rgba(0,0,0,0.25)] pl-1.5 pr-3 py-1.5 text-[12px] font-semibold text-white animate-[floaty_6s_ease-in-out_infinite] motion-reduce:animate-none ${className}`}
      style={{ animationDelay: `${delay}s` }}
    >
      <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-[#1f9aa8] to-[#0a6cb3] flex items-center justify-center">
        <Icon className="w-3.5 h-3.5" aria-hidden="true" />
      </span>
      {label}
      <CheckCircle2 className="w-3.5 h-3.5 text-[#7ef0b0]" aria-hidden="true" />
    </div>
  );
}

/** Small "Get the app" pill; the QR code and steps open in a popup instead of taking hero space. */
function GetAppPill() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === 'Escape' && setOpen(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);
  if (isStandalone() || wasInstalled()) return null;

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="group inline-flex items-center gap-3 rounded-full bg-white/10 hover:bg-white/15 backdrop-blur-md border border-white/20 pl-1.5 pr-4 py-1.5 text-left transition"
      >
        <span className="w-9 h-9 rounded-full bg-white flex items-center justify-center text-[#0b3a4a]">
          <QrCode className="w-5 h-5" aria-hidden="true" />
        </span>
        <span className="leading-tight">
          <span className="block text-[13px] font-semibold text-white">Get the app</span>
          <span className="block text-[11px] text-slate-300">Scan QR · no app store</span>
        </span>
        <ChevronRight className="w-4 h-4 text-slate-300 group-hover:translate-x-0.5 transition" aria-hidden="true" />
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#04161d]/60 backdrop-blur-sm"
          onClick={() => setOpen(false)}
          role="dialog"
          aria-modal="true"
          aria-label="Get the app"
        >
          <div className="w-full max-w-[440px] text-left" onClick={(e) => e.stopPropagation()}>
            <GetAppPanel showQr="always" onClose={() => setOpen(false)} />
          </div>
        </div>
      )}
    </>
  );
}

export default function LandingLoginPage({ onLoginSuccess }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [signInError, setSignInError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [backendStatus, setBackendStatus] = useState(null);

  // Load live backend health on mount
  useEffect(() => {
    api.checkHealth().then(ok => setBackendStatus(ok)).catch(() => setBackendStatus(false));
  }, []);

  const handleSignInSubmit = async (e) => {
    e.preventDefault();
    const cleanUser = username.trim();
    if (!cleanUser) {
      setSignInError('Please enter your username or Employee ID');
      return;
    }
    if (!password) {
      setSignInError('Please enter your password');
      return;
    }

    setIsSubmitting(true);
    setSignInError('');

    try {
      const res = await api.login(cleanUser, password);
      const normalized = normalizeServerUser(res.user, res.access_token);
      onLoginSuccess(normalized);
    } catch (err) {
      setSignInError(err.message || 'Invalid credentials. Please verify your username/ID and password.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="relative bg-white text-[#0b3a4a]">

      {/* HERO. Two images made from the login art: the background (teal network and circuit lines, meters
          removed) covers the whole page from lg; the meters with the supply arc (transparent) sit in the left
          column above the text and Get the app. Left: 8 of 12. Right (4 of 12): the sign-in form alone, full
          height, on a frosted panel so the circuit lines show faintly behind it. On a phone the form comes first,
          then the meters, then the text and Get the app. */}
      <section className="relative min-h-[calc(100svh-64px)] bg-[#072a36] overflow-hidden">
        {/* Dark hero backdrop: the network/circuit art, tinted navy-to-teal, with two soft colour glows. */}
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-cover bg-center opacity-40 mix-blend-screen"
          style={{ backgroundImage: `url(${loginPageBg})` }}
        />
        <div aria-hidden="true" className="absolute inset-0 bg-gradient-to-br from-[#061f2a]/95 via-[#0a3a4f]/85 to-[#0b5a6e]/70" />
        <div aria-hidden="true" className="absolute -top-32 -left-24 w-[520px] h-[520px] rounded-full bg-[#0a6cb3]/30 blur-[120px]" />
        <div aria-hidden="true" className="absolute bottom-[-160px] left-[35%] w-[560px] h-[560px] rounded-full bg-[#1f9aa8]/25 blur-[130px]" />

        <div className="relative grid grid-cols-1 lg:grid-cols-12 min-h-[calc(100svh-64px)]">

          {/* Left: headline, the meters with the four quality gates around them, Get the app */}
          <div className="order-2 lg:order-1 lg:col-span-8 flex flex-col justify-center gap-6 px-5 sm:px-10 lg:pl-14 lg:pr-10 py-10 lg:py-10">
            <div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] items-center gap-8">
              <div className="text-center xl:text-left">
                <ProductLine />
                <div className="mt-6 flex flex-wrap justify-center xl:justify-start items-center gap-3">
                  <GetAppPill />
                  <span className="inline-flex items-center gap-1.5 text-[12px] text-slate-300">
                    <ShieldCheck className="w-4 h-4 text-[#7ef0b0]" aria-hidden="true" />
                    Role-scoped, secure access
                  </span>
                </div>
              </div>

              <div className="relative mx-auto w-full max-w-[560px] aspect-[5/4]">
                {/* glow + rings behind the meters */}
                <div aria-hidden="true" className="absolute inset-[12%] rounded-full bg-[radial-gradient(circle,rgba(143,227,234,0.35),rgba(143,227,234,0)_70%)]" />
                <div aria-hidden="true" className="absolute inset-[6%] rounded-full border border-white/10" />
                <div aria-hidden="true" className="absolute inset-[18%] rounded-full border border-dashed border-white/15" />
                <img
                  src={loginMeters}
                  alt=""
                  aria-hidden="true"
                  fetchpriority="high"
                  decoding="async"
                  className="absolute inset-0 m-auto w-[88%] h-[88%] object-contain select-none pointer-events-none drop-shadow-[0_24px_40px_rgba(0,0,0,0.45)]"
                />
                {QUALITY_GATES.map((g, i) => (
                  <GateChip key={g.label} icon={g.icon} label={g.label} delay={i * 0.8} className={`hidden sm:flex absolute ${g.pos}`} />
                ))}
              </div>
            </div>
          </div>

          {/* Right: the sign-in form alone, the full height of the screen */}
          <div className="order-1 lg:order-2 lg:col-span-4 flex bg-gradient-to-b from-[#f3f8fc] to-[#e9f3f7] lg:bg-none">
            <div
              id="signin-card"
              className="w-full flex flex-col justify-center px-6 sm:px-10 lg:px-10 xl:px-12 py-10 lg:py-14 bg-white lg:rounded-l-[32px] lg:shadow-[-20px_0_60px_rgba(0,0,0,0.35)]"
            >
              <div className="w-full max-w-[420px] mx-auto">
                {/* Card header */}
                <div className="flex items-center justify-between mb-8 pb-4 border-b border-slate-100">
                  <img src={genusLogo} alt="Genus - energizing lives" className="h-9 w-auto object-contain block" />
                  <span className="text-[10px] font-bold uppercase tracking-wider text-[#0a6cb3] bg-[#e8f3fb] px-2.5 py-1 rounded-full border border-[#cfe5f5] font-brand">
                    CPMS Secure Access
                  </span>
                </div>

                {/* Accounts are created by an administrator (Employee Master); there is no self-registration. */}
                <div className="mb-6">
                  <p className="text-[12px] font-bold uppercase tracking-[0.14em] text-[#1f9aa8]">Welcome back</p>
                  <h2 className="mt-1 text-[30px] font-bold text-[#0d2a44] tracking-tight">Sign in</h2>
                  <p className="text-sm text-slate-500 mt-1">
                    Enter your account credentials to access your role-scoped dashboard.
                  </p>
                </div>

                <form onSubmit={handleSignInSubmit} className="space-y-5">
                  {signInError && (
                    <div className="bg-rose-50 border border-rose-200 text-rose-700 text-sm p-3 rounded-md">
                      {signInError}
                    </div>
                  )}

                  <div>
                    <label htmlFor="username-input" className="block text-sm font-medium text-[#2d4053] mb-1.5">
                      Username
                    </label>
                    <div className="relative">
                      <User className="absolute left-3.5 top-1/2 -translate-y-1/2 w-[18px] h-[18px] text-slate-400 pointer-events-none" aria-hidden="true" />
                      <input
                        id="username-input"
                        type="text"
                        autoComplete="username"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder="e.g. region_north"
                        className="w-full h-12 rounded-xl border border-[#d8e2ec] pl-11 pr-4 text-[15px] text-[#0d2a44] bg-[#f8fbfd] placeholder-slate-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#1f9aa8] focus:border-transparent transition"
                        required
                      />
                    </div>
                  </div>

                  <div>
                    <label htmlFor="password-input" className="block text-sm font-medium text-[#2d4053] mb-1.5">
                      Password
                    </label>
                    <div className="relative">
                      <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 w-[18px] h-[18px] text-slate-400 pointer-events-none" aria-hidden="true" />
                      <input
                        id="password-input"
                        type={showPassword ? 'text' : 'password'}
                        autoComplete="current-password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="••••••••"
                        className="w-full h-12 rounded-xl border border-[#d8e2ec] pl-11 pr-12 text-[15px] text-[#0d2a44] bg-[#f8fbfd] placeholder-slate-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#1f9aa8] focus:border-transparent transition"
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((v) => !v)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        className="absolute right-2 top-1/2 -translate-y-1/2 p-2 rounded-lg text-slate-400 hover:text-[#0b3a4a] hover:bg-slate-100 transition"
                      >
                        {showPassword ? <EyeOff className="w-[18px] h-[18px]" /> : <Eye className="w-[18px] h-[18px]" />}
                      </button>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="w-full h-12 bg-gradient-to-r from-[#0a6cb3] to-[#1f9aa8] hover:from-[#085a96] hover:to-[#17808c] disabled:opacity-75 text-white font-semibold rounded-xl transition-colors shadow-[0_6px_18px_rgba(10,108,179,0.28)] flex items-center justify-center gap-2 text-base !mt-7"
                  >
                    {isSubmitting ? (
                      <>
                        <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></span>
                        <span>Verifying Credentials...</span>
                      </>
                    ) : (
                      <span>Sign in</span>
                    )}
                  </button>
                </form>

                <p className="mt-8 pt-4 border-t border-slate-100 text-xs text-slate-500">
                  Genus Power Infrastructures Ltd. · Installer Pulse. No account yet? Ask your administrator.
                </p>
              </div>
            </div>
          </div>

        </div>
      </section>

      {/* Employee directory and persona details are intentionally hidden from the public landing page. */}
      {false && (
      < section id="what-it-does" className="py-20 bg-white border-t border-slate-200" >
        <div className="max-w-[1240px] mx-auto px-6 sm:px-8 lg:px-12">
          <div className="text-center max-w-3xl mx-auto mb-14">
            <span className="text-[12px] font-bold text-[#f26522] tracking-wider uppercase">
              OPERATIONAL FLOW & ACCESS MATRIX
            </span>
            <h2 className="text-3xl sm:text-4xl font-extrabold text-[#0d2a44] tracking-tight mt-2 mb-3">
              Role-Based Architecture: CPM &gt; CI
            </h2>
            <p className="text-slate-600 text-sm sm:text-base">
              Each employee logs in with their dedicated credentials and accesses role-scoped views, modules, and KPIs.
            </p>
          </div>

          {/* 3 Hierarchy Tiers Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-12">
            {/* Tier 1: CPM */}
            <div className="bg-[#fbfcfd] border-2 border-indigo-200 rounded-xl p-6 hover:shadow-md transition shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-3">
                  <span className="text-[10px] font-extrabold bg-indigo-600 text-white px-2 py-0.5 rounded uppercase">
                    Level 0 • CPM
                  </span>
                  <span className="text-xs font-mono text-indigo-800 font-bold">106034</span>
                </div>
                <h3 className="text-xl font-bold text-[#0d2a44] mb-1">1. Kapil Kulhari (CPM)</h3>
                <p className="text-xs text-slate-500 font-semibold mb-3">Chief Project Manager • HEAD OFFICE - Rajasthan</p>
                <div className="bg-indigo-50/70 p-3 rounded-lg border border-indigo-100 mb-4 space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="text-slate-600">Assigned KPIs:</span>
                    <span className="font-extrabold text-slate-900">17 KPIs</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Direct Reports:</span>
                    <span className="font-semibold text-slate-800">Pankaj Pathak, Sampat Ram</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Allowed Views:</span>
                    <span className="font-bold text-indigo-900">HQ → Circle → Station</span>
                  </div>
                </div>
                <div className="text-xs text-slate-600 space-y-1 mb-4">
                  <p className="font-bold text-slate-800">Role Modules:</p>
                  <p className="text-[11px] text-slate-500">• 12-Month HQ Executive Overview</p>
                  <p className="text-[11px] text-slate-500">• CPM &gt; CI Organization Hierarchy</p>
                  <p className="text-[11px] text-slate-500">• Executive Red Escalations &amp; Daily Feed</p>
                </div>
              </div>
              <button
                onClick={() => handleQuickRoleSelect('106034')}
                className="w-full py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold rounded-md transition shadow-xs flex items-center justify-center gap-1.5"
              >
                <span>Fill Kapil Kulhari (CPM)</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            {/* Tier 2: CI */}
            <div className="bg-[#fbfcfd] border-2 border-sky-200 rounded-xl p-6 hover:shadow-md transition shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-3">
                  <span className="text-[10px] font-extrabold bg-sky-600 text-white px-2 py-0.5 rounded uppercase">
                    Level 1 • CI
                  </span>
                  <span className="text-xs font-mono text-sky-800 font-bold">109339 / 108987</span>
                </div>
                <h3 className="text-xl font-bold text-[#0d2a44] mb-1">2. Pankaj Pathak &amp; Sampat Ram</h3>
                <p className="text-xs text-slate-500 font-semibold mb-3">Circle In-Charge Leads • Circle 01 &amp; Circle 02</p>
                <div className="bg-sky-50/70 p-3 rounded-lg border border-sky-100 mb-4 space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="text-slate-600">Assigned KPIs:</span>
                    <span className="font-extrabold text-slate-900">15 KPIs</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Reports To:</span>
                    <span className="font-semibold text-slate-800">Kapil Kulhari (CPM)</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Allowed Views:</span>
                    <span className="font-bold text-sky-900">Circle → Station</span>
                  </div>
                </div>
                <div className="text-xs text-slate-600 space-y-1 mb-4">
                  <p className="font-bold text-slate-800">Role Modules:</p>
                  <p className="text-[11px] text-slate-500">• Circle Scorecard &amp; Sub-Division Drilldown</p>
                  <p className="text-[11px] text-slate-500">• O&amp;M / Non-Comm / SAT &amp; Devolution KPIs</p>
                  <p className="text-[11px] text-slate-500">• Circle 01 Operations &amp; KPI Oversight</p>
                </div>
              </div>
              <button
                onClick={() => handleQuickRoleSelect('109339')}
                className="w-full py-2 bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold rounded-md transition shadow-xs flex items-center justify-center gap-1.5"
              >
                <span>Fill Pankaj Pathak (CI)</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            {/* Third CI */}
            <div className="bg-[#fbfcfd] border-2 border-emerald-200 rounded-xl p-6 hover:shadow-md transition shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-3">
                  <span className="text-[10px] font-extrabold bg-emerald-600 text-white px-2 py-0.5 rounded uppercase">
                    Level 1 • CI
                  </span>
                  <span className="text-xs font-mono text-emerald-800 font-bold">109103</span>
                </div>
                <h3 className="text-xl font-bold text-[#0d2a44] mb-1">3. Dhan Singh Rajput (CI)</h3>
                <p className="text-xs text-slate-500 font-semibold mb-3">Circle In-Charge • Circle 03 Metro North</p>
                <div className="bg-emerald-50/70 p-3 rounded-lg border border-emerald-100 mb-4 space-y-1 text-xs">
                  <div className="flex justify-between">
                    <span className="text-slate-600">Assigned KPIs:</span>
                    <span className="font-extrabold text-slate-900">15 KPIs</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Reports To:</span>
                    <span className="font-semibold text-slate-800">Kapil Kulhari (CPM)</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-600">Allowed Views:</span>
                    <span className="font-bold text-emerald-900">Circle → Station</span>
                  </div>
                </div>
                <div className="text-xs text-slate-600 space-y-1 mb-4">
                  <p className="font-bold text-slate-800">Role Modules:</p>
                  <p className="text-[11px] text-slate-500">• Circle 03 Scorecard &amp; Operations</p>
                  <p className="text-[11px] text-slate-500">• KPI Oversight &amp; Red Item Follow-up</p>
                  <p className="text-[11px] text-slate-500">• Station 04 Operational Drilldown</p>
                </div>
              </div>
              <button
                onClick={() => handleQuickRoleSelect('109103')}
                className="w-full py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold rounded-md transition shadow-xs flex items-center justify-center gap-1.5"
              >
                <span>Fill Dhan Singh Rajput (CI)</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Employee Access Matrix Table */}
          <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
            <div className="px-6 py-4 bg-[#0b3558] text-white flex items-center justify-between">
              <div>
                <h4 className="font-bold text-sm">Employee, Role, KPI &amp; Module Directory</h4>
                <p className="text-xs text-slate-300">Live employee directory with role-scoped access details</p>
              </div>
              <span className="text-xs bg-orange-500 text-white font-bold px-2.5 py-1 rounded">
                {directory.length} Active Users
              </span>
            </div>
            <div className="overflow-x-auto">
              <SortableTable rows={directory} rowKey={(emp) => emp.id} className="w-full text-xs text-left"
                headClass="bg-slate-50 text-slate-700 font-bold border-b border-slate-200" thClass="p-3"
                accessors={{ full_name: (e) => e.full_name, reports_to: (e) => e.reporting_manager_name, modules: (e) => e.modules?.length || null }}
                rowProps={(emp) => ({
                  className: 'hover:bg-slate-50/80 cursor-pointer text-slate-600',
                  onClick: () => {
                    handleQuickRoleSelect(emp.employee_code);
                    const card = document.getElementById('signin-card');
                    if (card) card.scrollIntoView({ behavior: 'smooth' });
                  },
                })}
                cols={[['full_name', 'Employee & Role'], ['employee_code', 'Emp ID'], ['username', 'Username'], ['reports_to', 'Reports To'], ['kpi_count', 'KPIs Assigned'], ['modules', 'Modules']]}
                render={(emp) => <>
                      <td className="p-3 font-bold text-[#0d2a44]">
                        {emp.full_name} ({desigCode(emp.employee_type)})<br />
                        <span className="text-[10px] font-normal text-slate-500">Level {emp.hierarchy_level} • {emp.role_title}</span>
                      </td>
                      <td className="p-3 font-mono font-bold text-slate-900">{emp.employee_code}</td>
                      <td className="p-3 font-mono font-semibold text-indigo-700">{emp.username}</td>
                      <td className="p-3">{emp.reporting_manager_name ? `${emp.reporting_manager_name} (${emp.reporting_manager_id})` : 'Top Level (HQ)'}</td>
                      <td className="p-3 font-mono font-semibold text-[#f26522]">
                        {emp.kpi_count ? `${emp.kpi_count} KPIs` : '0'}
                      </td>
                      <td className="p-3 text-slate-700 font-medium">
                        {emp.modules?.map(m => m.name).join(', ')}
                      </td>
                </>} />
            </div>
          </div>
        </div>
      </section >
      )}


      {/* SECTION: WHO IT IS FOR & RULES */}
      < section id="rules-and-limits" className="py-4 sm:py-5 bg-gradient-to-r from-[#0b3a4a] to-[#0a4f6e] text-white" >
        <div className="max-w-[1240px] mx-auto px-4 sm:px-8 lg:px-12 flex flex-col md:flex-row items-start md:items-center justify-between gap-3 md:gap-6">
          <div className="max-w-2xl">
            <span className="text-[11px] font-bold text-[#7fd3dc] tracking-wider uppercase">
              ZERO-TOLERANCE AUDIT CRITERIA
            </span>
            <h3 className="text-base sm:text-lg font-bold mt-0.5 mb-1">Contractual Quality Gates</h3>
            <p className="text-[11.5px] text-slate-300 leading-snug">
              Every smart meter installation must satisfy four strict verification thresholds: (1) Geotag within 20m of premise, (2) Tamper seal barcode photograph, (3) Verified final reading of legacy meter, and (4) Live packet received by central MDM.
            </p>
          </div>

          <button
            onClick={() => {
              const card = document.getElementById('signin-card');
              if (card) card.scrollIntoView({ behavior: 'smooth' });
            }}
            className="bg-white text-[#0a6cb3] hover:bg-[#e8f3fb] font-semibold px-4 py-2 rounded-lg text-xs transition shadow whitespace-nowrap"
          >
            Sign In to Cockpit
          </button>
        </div>
      </section >

      {/* FOOTER */}
      < footer className="bg-[#072a36] py-2.5 border-t border-[#0b3a4a] text-slate-400 text-[11px]" >
        <div className="max-w-[1240px] mx-auto px-4 sm:px-8 lg:px-12 flex flex-col sm:flex-row items-center justify-between gap-1.5 sm:gap-4">
          <div className="flex items-center gap-2">
            <div className="w-5 h-5 rounded bg-gradient-to-br from-[#0a6cb3] to-[#1f9aa8] flex items-center justify-center text-white">
              <Activity className="w-3.5 h-3.5" />
            </div>
            <span className="font-bold text-white text-sm">Installer Pulse</span>
            <span>&copy; {new Date().getFullYear()} Central Project Management System</span>
          </div>

          <div className="flex items-center gap-5 text-[11px]">
            <span className="text-emerald-400 flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
              All 19 KPIs Active • Daily 06:15 AM Synced
            </span>
          </div>
        </div>
      </footer >

    </div >
  );
}
