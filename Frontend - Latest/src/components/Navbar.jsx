import React, { useState } from 'react';
import genusLogo from '../assets/genus-logo.png';
import NotificationBell from './NotificationBell';
import LangToggle from '../i18n/LangToggle';
import { 
  Activity, 
  ChevronDown, 
  User, 
  LogOut, 
  RefreshCw, 
  ArrowLeft,
  LayoutDashboard,
  Building2,
  Radio,
  MapPin,
  ExternalLink,
  Menu,
  X
} from 'lucide-react';

export default function Navbar({
  currentView, 
  setCurrentView, 
  currentUser, 
  onLogout,
  onOpenFeedModal,
  onOpenLink,
  onToggleSidebar,
  mobileSidebarOpen = false
}) {
  const [userDropdownOpen, setUserDropdownOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const scrollToSection = (id) => {
    setMobileMenuOpen(false);
    if (currentView !== 'landing') {
      setCurrentView('landing');
      setTimeout(() => {
        const el = document.getElementById(id);
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }, 100);
    } else {
      const el = document.getElementById(id);
      if (el) el.scrollIntoView({ behavior: 'smooth' });
    }
  };

  return (
    <header className="classic-navbar bg-[#0b3558] text-white sticky top-0 z-50 shadow-md select-none">
      <div className="w-full px-3 sm:px-4">
        <div className="classic-navbar-inner flex items-center justify-between h-16">
          
          {/* Logo & Brand */}
          <div 
            className="classic-navbar-brand flex items-center gap-2.5 sm:gap-3.5 cursor-pointer group"
            onClick={() => {
              setCurrentView('landing');
              setMobileMenuOpen(false);
            }}
          >
            {/* Genus Official Logo Badge (Cropped with transparent background) */}
            <div className="h-10 px-2.5 sm:px-3 bg-white rounded-lg shadow-sm border border-white/40 flex items-center justify-center shrink-0 group-hover:scale-105 transition-transform">
              <img 
                src={genusLogo} 
                alt="Genus - energizing lives" 
                className="h-7 w-auto object-contain block"
              />
            </div>
            
            <div className="flex flex-col">
              <div className="flex items-center gap-2">
                <span className="text-[18px] sm:text-[20px] font-extrabold tracking-tight text-white font-brand whitespace-nowrap leading-tight">
                  Installer Pulse
                </span>
                <span className="text-[9px] font-extrabold bg-[#f37d32] text-white px-2 py-0.5 rounded-full uppercase tracking-wider shadow-xs">
                  CPMS
                </span>
              </div>
              <span className="text-[10px] text-sky-200 font-medium tracking-wide hidden sm:inline font-brand">
                Genus Power Infrastructures Ltd.
              </span>
            </div>
          </div>

          {/* MODE 1: When on Landing Page */}
          {currentView === 'landing' ? (
            <>
              {/* Desktop Marketing Nav Links */}
              <nav className="hidden lg:flex items-center space-x-6 xl:space-x-8 text-[14px] font-medium text-slate-100">
                <button
                  onClick={() => scrollToSection('why-it-exists')}
                  className="hover:text-white transition-colors"
                >
                  Why
                </button>
                <button
                  onClick={() => scrollToSection('what-it-does')}
                  className="hover:text-white transition-colors"
                >
                  What it does
                </button>
                <button
                  onClick={() => scrollToSection('how-month-runs')}
                  className="hover:text-white transition-colors"
                >
                  How the month runs
                </button>
                <button
                  onClick={() => scrollToSection('rules-and-limits')}
                  className="hover:text-white transition-colors"
                >
                  Who it is for
                </button>
                <button
                  onClick={() => scrollToSection('rules-and-limits')}
                  className="hover:text-white transition-colors"
                >
                  Rules and limits
                </button>
              </nav>

              {/* Desktop Right Action */}
              <div className="hidden sm:flex items-center gap-3">
                {currentUser ? (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setCurrentView(currentUser.defaultView || 'region')}
                      className="flex items-center gap-2 bg-[#195584] hover:bg-[#15466e] text-white text-xs font-semibold px-4 py-2 rounded-md transition shadow-xs"
                    >
                      <LayoutDashboard className="w-3.5 h-3.5" />
                      <span>Dashboard ({currentUser.name})</span>
                    </button>
                    {/* Always-visible Logout button on Landing when logged in */}
                    <button
                      onClick={onLogout}
                      className="flex items-center gap-1.5 text-xs font-semibold bg-rose-600/25 hover:bg-rose-600 text-rose-200 hover:text-white px-3 py-2 rounded-md border border-rose-400/40 transition shadow-xs cursor-pointer"
                      title="Sign out"
                    >
                      <LogOut className="w-3.5 h-3.5" />
                      <span>Logout</span>
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => {
                        const card = document.getElementById('signin-card');
                        if (card) {
                          card.scrollIntoView({ behavior: 'smooth' });
                          const input = document.getElementById('username-input');
                          if (input) input.focus();
                        }
                      }}
                      className="bg-gradient-to-r from-[#0a6cb3] to-[#1f9aa8] hover:from-[#085a96] hover:to-[#17808c] text-white font-semibold text-[14px] px-5 sm:px-6 py-2 rounded-md transition-all shadow-xs active:scale-95"
                    >
                      Sign in
                    </button>
                  </div>
                )}
              </div>

              {/* Mobile Hamburger Button */}
              <div className="flex lg:hidden items-center gap-2">
                {currentUser ? (
                  <button
                    onClick={onLogout}
                    className="flex items-center gap-1 bg-rose-600 text-white text-xs font-bold px-2.5 py-1.5 rounded-md"
                  >
                    <LogOut className="w-3.5 h-3.5" />
                    <span>Logout</span>
                  </button>
                ) : (
                  <button
                    onClick={() => {
                      const card = document.getElementById('signin-card');
                      if (card) card.scrollIntoView({ behavior: 'smooth' });
                    }}
                    className="bg-gradient-to-r from-[#0a6cb3] to-[#1f9aa8] text-white text-xs font-bold px-3 py-1.5 rounded-md whitespace-nowrap shrink-0 sm:hidden"
                  >
                    Sign in
                  </button>
                )}
                <button
                  onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
                  className="text-slate-200 hover:text-white p-1.5 focus:outline-none"
                  aria-label="Toggle menu"
                >
                  {mobileMenuOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
                </button>
              </div>
            </>
          ) : (
            /* MODE 2: When on Dashboard / App View */
            <>
              {/* App Navigation Tabs (Desktop & Tablet) - Filtered by Persona Role Scope */}
              <div className="hidden lg:flex items-center bg-[#07243c] rounded-lg p-1 text-xs">
                {(currentUser?.allowedViews ? currentUser.allowedViews.includes('executive') : true) && (
                  <button
                    onClick={() => setCurrentView('executive')}
                    className={`px-3 py-1.5 rounded-md font-medium transition-all ${
                      currentView === 'executive' ? 'bg-[#195584] text-white shadow-xs' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    12-Month HQ (CPM)
                  </button>
                )}
                {(currentUser?.allowedViews ? currentUser.allowedViews.includes('region') : true) && (
                  <button
                    onClick={() => setCurrentView('region')}
                    className={`px-3 py-1.5 rounded-md font-medium transition-all ${
                      currentView === 'region' ? 'bg-[#195584] text-white shadow-xs' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    Circle Scorecard (CI)
                  </button>
                )}
                {(currentUser?.allowedViews ? currentUser.allowedViews.includes('station') : true) && (
                  <button
                    onClick={() => setCurrentView('station')}
                    className={`px-3 py-1.5 rounded-md font-medium transition-all ${
                      currentView === 'station' ? 'bg-[#195584] text-white shadow-xs' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    Station Page (DI)
                  </button>
                )}
              </div>

              {/* Right Side Tools */}
              <div className="classic-navbar-tools flex items-center gap-2 sm:gap-3">
                {/* Persona Target vs Installed Meter Pill */}
                {currentUser?.stats && (
                  <div className="hidden xl:flex items-center gap-2 bg-[#082742] px-3 py-1.5 rounded-lg border border-slate-700/80 text-[11px]">
                    <span className="text-slate-300 font-semibold">{currentUser.employeeType || 'ROLE'}:</span>
                    <span className="text-amber-400 font-bold">{currentUser.stats.targetMeters} Plan</span>
                    <span className="text-slate-500">/</span>
                    <span className="text-emerald-400 font-bold">{currentUser.stats.installedMeters} Installed</span>
                  </div>
                )}

                <LangToggle className="classic-language-toggle" />

                {/* Daily Feed Status pill: hidden everywhere for now */}
                <button
                  onClick={onOpenFeedModal}
                  className="hidden items-center gap-1.5 bg-[#0e4470] hover:bg-[#155386] text-[11px] px-2.5 py-1.5 rounded text-sky-200 border border-sky-600/30 transition"
                  title="Daily feed sync status"
                >
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                  <span className="hidden xl:inline">Daily Feed: Today 06:15 AM</span>
                  <span className="xl:hidden">06:15 AM</span>
                </button>

                {/* Back to Home / Landing link */}
                <button
                  onClick={() => setCurrentView('landing')}
                  className="hidden sm:block text-slate-300 hover:text-white text-xs font-medium px-2 py-1.5 rounded hover:bg-white/10 transition"
                >
                  Home
                </button>

                {/* In-app notifications */}
                {currentUser && <div className="classic-nav-notifications"><NotificationBell onOpenLink={onOpenLink} /></div>}

                {/* User badge with dropdown */}
                {currentUser && (
                  <div className="classic-nav-user relative">
                    <button
                      onClick={() => setUserDropdownOpen(!userDropdownOpen)}
                      className="flex items-center gap-1.5 sm:gap-2 bg-[#082742] hover:bg-[#0c3355] py-1 px-2 sm:px-2.5 rounded-lg border border-slate-700/60 transition"
                    >
                      <div className={`w-6 h-6 rounded-full ${currentUser.badgeColor || 'bg-[#f26522]'} flex items-center justify-center text-[10px] font-extrabold text-white`}>
                        {currentUser.avatar || currentUser.employeeType || currentUser.name.charAt(0)}
                      </div>
                      <div className="text-left hidden sm:block max-w-[140px] truncate">
                        <p className="text-xs font-semibold text-white leading-tight truncate">{currentUser.name}</p>
                        <p className="text-[10px] text-amber-300 leading-none truncate font-semibold">{currentUser.label || currentUser.roleTitle}</p>
                      </div>
                      <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                    </button>

                    {userDropdownOpen && (
                      <div className="absolute right-0 mt-2 w-56 bg-white text-slate-800 rounded-lg shadow-xl border border-slate-200 py-1.5 z-50 text-xs animate-scaleIn">
                        <div className="px-3 py-2 border-b border-slate-100 bg-slate-50/50">
                          <div className="flex items-center justify-between">
                            <p className="font-bold text-slate-900 truncate">{currentUser.name}</p>
                            <span className="text-[10px] font-extrabold bg-[#0b3558] text-white px-1.5 py-0.5 rounded">
                              {currentUser.employeeType || 'USER'}
                            </span>
                          </div>
                          <p className="text-[11px] text-slate-500 truncate mt-0.5">{currentUser.roleTitle || currentUser.level}</p>
                          {currentUser.stats && (
                            <p className="text-[10px] text-emerald-700 font-semibold mt-1">
                              {currentUser.stats.installedMeters} of {currentUser.stats.targetMeters} Installed
                            </p>
                          )}
                        </div>
                        
                        {/* Only allowed views are clickable */}
                        {(!currentUser.allowedViews || currentUser.allowedViews.includes('executive')) && (
                          <button
                            onClick={() => {
                              setUserDropdownOpen(false);
                              setCurrentView('executive');
                            }}
                            className="w-full text-left px-3 py-2 hover:bg-slate-50 text-slate-700 font-medium flex items-center justify-between"
                          >
                            <span>12-Month HQ (CPM)</span>
                            <span className="text-[10px] text-slate-400">Executive</span>
                          </button>
                        )}
                        {(!currentUser.allowedViews || currentUser.allowedViews.includes('region')) && (
                          <button
                            onClick={() => {
                              setUserDropdownOpen(false);
                              setCurrentView('region');
                            }}
                            className="w-full text-left px-3 py-2 hover:bg-slate-50 text-slate-700 font-medium flex items-center justify-between"
                          >
                            <span>Circle Scorecard (CI)</span>
                            <span className="text-[10px] text-slate-400">Circle</span>
                          </button>
                        )}
                        {(!currentUser.allowedViews || currentUser.allowedViews.includes('station')) && (
                          <button
                            onClick={() => {
                              setUserDropdownOpen(false);
                              setCurrentView('station');
                            }}
                            className="w-full text-left px-3 py-2 hover:bg-slate-50 text-slate-700 font-medium flex items-center justify-between"
                          >
                            <span>Station Cockpit (DI)</span>
                            <span className="text-[10px] text-slate-400">Sub-Div</span>
                          </button>
                        )}
                        <button
                          onClick={() => {
                            setUserDropdownOpen(false);
                            setCurrentView('landing');
                          }}
                          className="w-full text-left px-3 py-2 hover:bg-slate-50 text-slate-700"
                        >
                          Return to Home
                        </button>
                        <div className="border-t border-slate-100 my-1"></div>
                        <button
                          onClick={() => {
                            setUserDropdownOpen(false);
                            onLogout();
                          }}
                          className="w-full text-left px-3 py-2 text-rose-600 hover:bg-rose-50 font-bold flex items-center gap-1.5"
                        >
                          <LogOut className="w-3.5 h-3.5" />
                          <span>Sign out / Logout</span>
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {/* Mobile hamburger for dashboard view */}
                <button
                  type="button"
                  onClick={onToggleSidebar}
                  aria-label={mobileSidebarOpen ? 'Close module navigation' : 'Open module navigation'}
                  aria-expanded={mobileSidebarOpen}
                  className="lg:hidden text-slate-200 hover:text-white p-1"
                >
                  {mobileSidebarOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
                </button>
              </div>
            </>
          )}

        </div>
      </div>

      {/* MOBILE COLLAPSIBLE DRAWER */}
      {mobileMenuOpen && (
        <div className="lg:hidden bg-[#07243c] border-t border-slate-800 px-4 py-3 space-y-2 text-xs">
          {currentView === 'landing' ? (
            <div className="space-y-1">
              <button
                onClick={() => scrollToSection('why-it-exists')}
                className="w-full text-left py-2 px-3 rounded hover:bg-white/10 text-slate-200"
              >
                Why
              </button>
              <button
                onClick={() => scrollToSection('what-it-does')}
                className="w-full text-left py-2 px-3 rounded hover:bg-white/10 text-slate-200"
              >
                What it does
              </button>
              <button
                onClick={() => scrollToSection('how-month-runs')}
                className="w-full text-left py-2 px-3 rounded hover:bg-white/10 text-slate-200"
              >
                How the month runs
              </button>
              <button
                onClick={() => scrollToSection('rules-and-limits')}
                className="w-full text-left py-2 px-3 rounded hover:bg-white/10 text-slate-200"
              >
                Who it is for
              </button>
              <button
                onClick={() => scrollToSection('rules-and-limits')}
                className="w-full text-left py-2 px-3 rounded hover:bg-white/10 text-slate-200"
              >
                Rules and limits
              </button>
              <div className="pt-2 border-t border-slate-700/60 flex flex-col gap-2">
                {currentUser ? (
                  <button
                    onClick={() => {
                      setMobileMenuOpen(false);
                      onLogout();
                    }}
                    className="w-full bg-rose-600 text-white font-bold py-2.5 rounded flex items-center justify-center gap-1.5"
                  >
                    <LogOut className="w-4 h-4" />
                    <span>Sign Out / Logout ({currentUser.name})</span>
                  </button>
                ) : (
                  <div className="flex gap-2">
                    <button
                      onClick={() => {
                        setMobileMenuOpen(false);
                        const card = document.getElementById('signin-card');
                        if (card) card.scrollIntoView({ behavior: 'smooth' });
                      }}
                      className="flex-1 bg-gradient-to-r from-[#0a6cb3] to-[#1f9aa8] text-white py-2 rounded text-center font-bold"
                    >
                      Sign in
                    </button>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="space-y-1">
              <div className="text-[10px] text-slate-400 uppercase font-bold tracking-wider px-3 py-1">
                Dashboard Navigation
              </div>
              <button
                onClick={() => {
                  setMobileMenuOpen(false);
                  setCurrentView('region');
                }}
                className={`w-full text-left py-2 px-3 rounded ${currentView === 'region' ? 'bg-[#195584] text-white' : 'text-slate-300 hover:bg-white/10'}`}
              >
                Region Scorecard
              </button>
              <button
                onClick={() => {
                  setMobileMenuOpen(false);
                  setCurrentView('station');
                }}
                className={`w-full text-left py-2 px-3 rounded ${currentView === 'station' ? 'bg-[#195584] text-white' : 'text-slate-300 hover:bg-white/10'}`}
              >
                Station Page (Station 04)
              </button>
              <button
                onClick={() => {
                  setMobileMenuOpen(false);
                  setCurrentView('executive');
                }}
                className={`w-full text-left py-2 px-3 rounded ${currentView === 'executive' ? 'bg-[#195584] text-white' : 'text-slate-300 hover:bg-white/10'}`}
              >
                12-Month HQ View
              </button>
              <button
                onClick={() => {
                  setMobileMenuOpen(false);
                  setCurrentView('landing');
                }}
                className="w-full text-left py-2 px-3 rounded text-slate-300 hover:bg-white/10"
              >
                Return to Landing Page
              </button>

              {/* Dedicated Mobile Logout Button */}
              {currentUser && (
                <div className="pt-2 border-t border-slate-700/60 mt-2">
                  <button
                    onClick={() => {
                      setMobileMenuOpen(false);
                      onLogout();
                    }}
                    className="w-full bg-rose-600 hover:bg-rose-700 text-white font-bold py-2.5 rounded flex items-center justify-center gap-1.5 shadow-sm"
                  >
                    <LogOut className="w-4 h-4" />
                    <span>Sign Out / Logout ({currentUser.name})</span>
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* DASHBOARD MOBILE SUB-NAV */}
      {currentView !== 'landing' && (
        <div className="md:hidden flex items-center justify-around bg-[#07243c] border-t border-slate-800 text-[11px] py-1.5 px-2">
          <button
            onClick={() => setCurrentView('region')}
            className={`px-2 py-1 rounded font-medium ${currentView === 'region' ? 'bg-[#195584] text-white' : 'text-slate-400'}`}
          >
            Region
          </button>
          <button
            onClick={() => setCurrentView('station')}
            className={`px-2 py-1 rounded font-medium ${currentView === 'station' ? 'bg-[#195584] text-white' : 'text-slate-400'}`}
          >
            Station 04
          </button>
          <button
            onClick={() => setCurrentView('executive')}
            className={`px-2 py-1 rounded font-medium ${currentView === 'executive' ? 'bg-[#195584] text-white' : 'text-slate-400'}`}
          >
            12-Month HQ
          </button>
          {currentUser && (
            <button
              onClick={onLogout}
              className="px-2 py-1 rounded font-bold text-rose-400 hover:text-white"
            >
              Logout
            </button>
          )}
        </div>
      )}

    </header>
  );
}
