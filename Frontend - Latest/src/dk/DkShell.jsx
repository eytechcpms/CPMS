import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Activity, Sun, Moon, Monitor, LogOut, MoreHorizontal, Database, PlusCircle, Smartphone,
  Search, ChevronDown, ChevronLeft, ChevronRight, CornerDownLeft, ArrowUp, ArrowDown,
} from 'lucide-react';
import NotificationBell from '../components/NotificationBell';
import LangToggle from '../i18n/LangToggle';
import GetAppPanel from '../components/GetAppPanel';
import { usePageMeta } from '../components/common/PageMeta';
import { isStandalone } from '../lib/install';
import { titleCase } from '../lib/titleCase';
import { desigCode } from '../lib/designation';
import { placesFor, placeOf, actionsFor, viewMeta } from './places';

const SHOW_QUICK_ACTIONS = false;   // Daily Feed / Log Installation buttons in the top bar
import genusLogo from '../assets/genus-logo.webp';
import './dk.css';

const store = {
  get: (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: keep it for this visit only */ } },
};
const THEMES = [{ id: 'auto', label: 'Auto', icon: Monitor }, { id: 'light', label: 'Light', icon: Sun }, { id: 'dark', label: 'Dark', icon: Moon }];
const BAR_PLACES = 4; // the phone's bottom bar: four places, then More
const IS_MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');

const greeting = () => {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
};

function useDkDocument(themePref, rail) {
  // The DK skin applies only while this shell is mounted (signed in with VITE_USE_DK_UI=true).
  useLayoutEffect(() => {
    const html = document.documentElement;
    html.classList.add('dk-ui');
    return () => { html.classList.remove('dk-ui', 'dk-rail'); html.removeAttribute('data-dk-theme'); html.style.removeProperty('--dk-head-h'); };
  }, []);
  useEffect(() => {
    const html = document.documentElement;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => html.setAttribute('data-dk-theme', themePref === 'auto' ? (mq.matches ? 'dark' : 'light') : themePref);
    apply();
    if (themePref !== 'auto') return undefined;
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, [themePref]);
  useEffect(() => { document.documentElement.classList.toggle('dk-rail', rail); }, [rail]);
}

/** Closes a popover on a click outside `ref` or on Escape. */
function useDismiss(open, ref, close) {
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) close(); };
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); window.removeEventListener('keydown', onKey); };
  }, [open, ref, close]);
}

/** Avatar with the person's initials and an online dot. */
const Avatar = ({ user, large }) => (
  <span className={`dk-av${large ? ' lg' : ''}`} aria-hidden="true">
    {user?.avatar || 'U'}
    <i className="dk-online" />
  </span>
);

function UserMenu({ user, roleWord, themePref, setTheme, showGetApp, onGetApp, onLogout, currentView }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = React.useCallback(() => setOpen(false), []);
  useDismiss(open, ref, close);
  useEffect(() => { setOpen(false); }, [currentView]);

  const details = [
    ['Employee Code', user?.employeeCode],
    ['Designation', user?.designationName || desigCode(user?.designationCode)],
    ['Reports To', user?.reportingManagerName],
    ['Area', user?.stats?.scopeTitle || user?.section],
    ['Department', user?.department],
  ].filter(([, v]) => v);

  return (
    <div className="dk-user-w" ref={ref}>
      <button type="button" className="dk-user" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        title={`${user?.name || ''} · ${roleWord}`}>
        <Avatar user={user} />
        <span className="dk-user-t"><b>{user?.name}</b><small>{user?.designationName || roleWord}</small></span>
        <ChevronDown aria-hidden="true" />
      </button>
      {open && (
        <div className="dk-pop dk-menu" role="menu" aria-label="Your account">
          <div className="dk-menu-head">
            <Avatar user={user} large />
            <div style={{ minWidth: 0 }}>
              <b>{user?.name}</b>
              {user?.email && <small>{user.email}</small>}
              <div className="dk-menu-chips">
                <span>{roleWord}</span>
                {user?.employeeType && user.employeeType !== roleWord && <span className="acc">{user.employeeType}</span>}
              </div>
            </div>
          </div>
          {details.length > 0 && (
            <dl className="dk-menu-dl">
              {details.map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd>{v}</dd></React.Fragment>)}
            </dl>
          )}
          <div className="dk-menu-sec">Appearance</div>
          <div className="dk-menu-seg" role="group" aria-label="Appearance">
            {THEMES.map((t) => {
              const Icon = t.icon;
              return (
                <button key={t.id} type="button" aria-pressed={themePref === t.id} onClick={() => setTheme(t.id)}>
                  <Icon aria-hidden="true" />{t.label}
                </button>
              );
            })}
          </div>
          <div className="dk-menu-list">
            {showGetApp && (
              <button type="button" role="menuitem" className="dk-menu-item" onClick={() => { setOpen(false); onGetApp(); }}>
                <Smartphone aria-hidden="true" />Get the app
              </button>
            )}
            <button type="button" role="menuitem" className="dk-menu-item danger" onClick={onLogout}>
              <LogOut aria-hidden="true" />Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Ctrl / Cmd + K: jump to any page the person may open. */
function PagePalette({ places, onGo, onClose }) {
  const [q, setQ] = useState('');
  const [at, setAt] = useState(0);
  const listRef = useRef(null);
  const all = useMemo(() => places.flatMap((p) => p.tabs.map((t) => ({ ...t, place: p.label }))), [places]);
  const hits = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return all;
    return all.filter((t) => {
      const hay = `${t.label} ${t.place} ${t.hint || ''}`.toLowerCase();
      return words.every((w) => hay.includes(w));
    });
  }, [all, q]);
  useEffect(() => { setAt(0); }, [q]);
  useEffect(() => {
    listRef.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [at]);

  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setAt((i) => Math.min(hits.length - 1, i + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setAt((i) => Math.max(0, i - 1)); }
    else if (e.key === 'Enter' && hits[at]) { e.preventDefault(); onGo(hits[at].view); }
    else if (e.key === 'Escape') { e.preventDefault(); onClose(); }
  };

  return createPortal(
    <div className="dk-pal-scrim" onMouseDown={onClose}>
      <div className="dk-pop dk-pal" role="dialog" aria-modal="true" aria-label="Go to a page" onMouseDown={(e) => e.stopPropagation()}>
        <div className="dk-pal-in">
          <Search aria-hidden="true" />
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Search pages…"
            role="combobox" aria-expanded="true" aria-controls="dk-pal-list" aria-activedescendant={hits[at] ? `dk-pal-${hits[at].view}` : undefined} />
          <span className="dk-kbd">Esc</span>
        </div>
        {hits.length === 0 ? (
          <div className="dk-pal-empty">No page matches “{q}”.</div>
        ) : (
          <ul className="dk-pal-list" id="dk-pal-list" role="listbox" ref={listRef}>
            {hits.map((t, i) => {
              const Icon = t.icon;
              return (
                <li key={t.view}>
                  <button type="button" id={`dk-pal-${t.view}`} role="option" aria-selected={i === at} className="dk-pal-item"
                    onMouseMove={() => setAt(i)} onClick={() => onGo(t.view)}>
                    <span className="dk-nv-ico"><Icon aria-hidden="true" /></span>
                    <span className="grow"><b>{t.label}</b>{t.hint && <small>{t.hint}</small>}</span>
                    <span className="dk-tag plain">{t.place}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        <div className="dk-pal-foot">
          <span><span className="dk-kbd"><ArrowUp size={10} /><ArrowDown size={10} /></span>Move</span>
          <span><span className="dk-kbd"><CornerDownLeft size={10} /></span>Open</span>
        </div>
      </div>
    </div>,
    document.body,
  );
}

/** The pages of the current place, a row under the top bar. Arrows appear on a side that has more tabs to scroll to. */
function PlaceTabs({ place, currentView, onGo }) {
  const ref = useRef(null);
  const [edge, setEdge] = useState({ left: false, right: false });
  const measure = React.useCallback(() => {
    const el = ref.current;
    if (!el) return;
    setEdge({ left: el.scrollLeft > 2, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 2 });
  }, []);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    measure();
    el.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : null;
    ro?.observe(el);
    el.addEventListener('scroll', measure, { passive: true });
    return () => { ro?.disconnect(); el.removeEventListener('scroll', measure); };
  }, [measure, place, currentView]);
  const scroll = (dir) => ref.current?.scrollBy({ left: dir * Math.max(160, ref.current.clientWidth * 0.6), behavior: 'smooth' });

  return (
    <div className={`dk-tabbar${edge.left ? ' at-l' : ''}${edge.right ? ' at-r' : ''}`}>
      {edge.left && (
        <button type="button" className="dk-tab-arrow l" onClick={() => scroll(-1)} aria-label="Scroll tabs left" tabIndex={-1}><ChevronLeft /></button>
      )}
      <div className="dk-tabs" ref={ref} role="navigation" aria-label={`${place.label} pages`}>
        {place.tabs.map((t) => {
          const Icon = t.icon;
          return (
            <button key={t.view} type="button" className="dk-tab" aria-current={t.view === currentView ? 'page' : undefined} onClick={() => onGo(t.view)} title={t.hint}>
              {Icon && <Icon aria-hidden="true" />}<span>{t.label}</span>
            </button>
          );
        })}
      </div>
      {edge.right && (
        <button type="button" className="dk-tab-arrow r" onClick={() => scroll(1)} aria-label="Scroll tabs right" tabIndex={-1}><ChevronRight /></button>
      )}
    </div>
  );
}

export default function DkShell({
  currentUser, currentView, onNavigate, onLogout, onOpenLink, onOpenFeedModal, onOpenAddModal, children,
}) {
  const [themePref, setThemePref] = useState(() => store.get('dk-theme', 'auto'));
  const [rail, setRail] = useState(() => store.get('dk-rail', '0') === '1');
  const [moreOpen, setMoreOpen] = useState(false);
  const [appOpen, setAppOpen] = useState(false);
  const [palOpen, setPalOpen] = useState(false);
  const [showGetApp] = useState(() => !isStandalone()); // inside the installed app there is nothing to get
  const headRef = useRef(null);
  useDkDocument(themePref, rail);

  // Every place and page name is shown in Title Case, whatever the module master spells it.
  const places = useMemo(() => placesFor(currentUser).map((p) => ({
    ...p, label: titleCase(p.label), tabs: p.tabs.map((t) => ({ ...t, label: titleCase(t.label) })),
  })), [currentUser]);
  // A Performance page opened from the Command centre tab strip stays under Command centre (sidebar, title, tabs);
  // opening Performance from the sidebar (or anywhere else) shows it under Performance again.
  const [via, setViaState] = useState(() => { try { return sessionStorage.getItem('dk-via') || null; } catch { return null; } });
  const setVia = (v) => { setViaState(v); try { if (v) sessionStorage.setItem('dk-via', v); else sessionStorage.removeItem('dk-via'); } catch { /* ignore */ } };
  const ownPlace = placeOf(places, currentView);
  const viaPlace = via ? places.find((p) => p.id === via) : null;
  const place = viaPlace && ownPlace && viaPlace.tabsAlso === ownPlace.id ? viaPlace : ownPlace;
  // Command centre and Performance share one tab strip (Command centre first), though each keeps its own sidebar entry.
  const stripPlace = useMemo(() => {
    if (!place) return null;
    const linked = places.find((p) => p.tabsAlso === place.id) || places.find((p) => p.id === place.tabsAlso);
    if (!linked) return place;
    const [first, second] = place.tabsAlso ? [place, linked] : [linked, place];
    return { ...place, tabs: [...first.tabs, ...second.tabs] };
  }, [place, places]);
  // Daily Feed and Log Installation are hidden everywhere for now (the module rows stay; re-enable by removing the [] ).
  const actions = SHOW_QUICK_ACTIONS ? actionsFor(currentUser) : [];
  const tab = (stripPlace || place)?.tabs.find((t) => t.view === currentView);
  const meta = viewMeta(currentView);
  const { sub } = usePageMeta();
  const isToday = currentView === 'home';
  const firstName = (currentUser?.name || '').split(' ')[0];
  const title = isToday ? `${greeting()}${firstName ? `, ${firstName}` : ''}` : titleCase(tab?.label || meta.label || 'Page Not Found');
  const definition = isToday
    ? `Your day at a glance · ${new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}`
    : (/[\p{L}\p{N}]/u.test(sub || '') ? sub : '') || meta.hint ||(currentView ? '' : 'The page you tried to open does not exist.');
  const PageIcon = (isToday ? place?.icon : tab?.icon || meta.icon) || place?.icon;
  const roleWord = currentUser?.roleTitle || currentUser?.roleCode || 'User';

  useEffect(() => {
    document.title = `${isToday ? 'Today' : title} · Installer Pulse`;
  }, [title, isToday]);

  // Keep --dk-head-h in step with the header height (some pages read it for their own sticky rows).
  useEffect(() => {
    const el = headRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver(() => document.documentElement.style.setProperty('--dk-head-h', `${el.offsetHeight}px`));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => { setMoreOpen(false); setPalOpen(false); }, [currentView]);
  useEffect(() => {
    if (!moreOpen && !appOpen) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') { setMoreOpen(false); setAppOpen(false); } };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [moreOpen, appOpen]);
  // "[" folds the side bar to a rail on a desktop; Ctrl/Cmd + K opens the page search.
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalOpen((o) => !o); return; }
      if (e.key !== '[' || e.ctrlKey || e.metaKey || e.altKey) return;
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target?.tagName) || e.target?.isContentEditable) return;
      toggleRail();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const toggleRail = () => setRail((r) => { store.set('dk-rail', r ? '0' : '1'); return !r; });
  const setTheme = (id) => { store.set('dk-theme', id); setThemePref(id); };
  const cycleTheme = () => setTheme(THEMES[(THEMES.findIndex((t) => t.id === themePref) + 1) % THEMES.length].id);
  const theme = THEMES.find((t) => t.id === themePref) || THEMES[0];
  const ThemeIcon = theme.icon;
  const go = (view) => { setVia(null); onNavigate(view); };
  // a tab of the shared strip keeps the place the strip belongs to (Command centre stays Command centre)
  const goFromStrip = (view) => { const keep = place?.tabsAlso ? place.id : null; onNavigate(view); setVia(keep); };
  const openPlace = (p) => go(p.tabs.some((t) => t.view === currentView) ? currentView : p.tabs[0].view);

  const barPlaces = places.slice(0, BAR_PLACES);
  const sheetPlaces = places.slice(BAR_PLACES);
  const moreCurrent = sheetPlaces.some((p) => p === place);
  const workPlaces = places.filter((p) => !p.office);
  const officePlaces = places.filter((p) => p.office);

  const navItem = (p) => {
    const Icon = p.icon;
    return (
      <button key={p.id} type="button" className="dk-nv" aria-current={p === place ? 'page' : undefined} onClick={() => openPlace(p)} title={p.label}>
        <span className="dk-nv-ico"><Icon aria-hidden="true" /></span><span className="dk-l">{p.label}</span>
      </button>
    );
  };

  return (
    <div className="dk-app">
      <nav className="dk-nav" aria-label="Places">
        <div className="dk-nav-top">
          <button type="button" className="dk-brand" onClick={() => go('home')} title="Genus · Installer Pulse" aria-label="Genus Installer Pulse, go to Today">
            <i className="dk-mark" aria-hidden="true" />
            <span className="dk-brand-t">
              <span className="dk-logo-plate"><img className="dk-logo" src={genusLogo} alt="Genus · energizing lives" /></span>
              <span className="dk-brand-n">
                <span className="dk-brand-ico" aria-hidden="true"><Activity /></span>
                <span>Installer <b>Pulse</b></span>
              </span>
            </span>
          </button>
        </div>
        <div className="dk-places">
          {/* {workPlaces.length > 0 && <div className="dk-nav-sec">Workspace</div>} */}
          {workPlaces.map(navItem)}
          {/* {officePlaces.length > 0 && <div className="dk-nav-sec">Back Office</div>} */}
          {officePlaces.map(navItem)}
        </div>
        <div className="dk-nav-foot">
          {showGetApp && (
            <button type="button" className="dk-nv" onClick={() => setAppOpen(true)} title="Get the App">
              <span className="dk-nv-ico"><Smartphone aria-hidden="true" /></span><span className="dk-l">Get the App</span>
            </button>
          )}
        </div>
      </nav>
      {/* Fold / unfold: a round handle sitting on the panel's edge, halfway down. */}
      <button type="button" className="dk-fold" onClick={toggleRail} title={rail ? 'Expand menu ( [ )' : 'Collapse menu ( [ )'} aria-label={rail ? 'Expand menu' : 'Collapse menu'} aria-expanded={!rail}>
        {rail ? <ChevronRight /> : <ChevronLeft />}
      </button>

      <div className="dk-body">
        <div className="dk-topwrap" ref={headRef}>
          <header className="dk-top">
            <div className="dk-title">
              <i className="dk-mark dk-phone-brand" aria-hidden="true" />
              {PageIcon && <span className="dk-title-ico" aria-hidden="true"><PageIcon /></span>}
              <div className="dk-title-t">
                <h1 title={title} className={isToday ? 'dk-greeting' : undefined}>{title}</h1>
                {definition && <p className="dk-def" title={definition}>{definition}</p>}
              </div>
            </div>
            <button type="button" className="dk-search" onClick={() => setPalOpen(true)} aria-label="Search pages" title="Search pages">
              <Search aria-hidden="true" /><span>Search pages…</span><kbd className="dk-kbd">{IS_MAC ? '⌘' : 'Ctrl'} K</kbd>
            </button>
            <div className="dk-top-acts dk-skin">
              {actions.some((a) => a.action_type === 'open_feed_modal') && (
                <button type="button" className="dk-btn" onClick={onOpenFeedModal} title="Daily Feed"><Database /><span className="hidden lg:inline">Daily Feed</span></button>
              )}
              {actions.some((a) => a.action_type === 'open_add_modal') && (
                <button type="button" className="dk-btn primary" onClick={onOpenAddModal} title="Log Installation"><PlusCircle /><span className="hidden lg:inline">Log Installation</span></button>
              )}
              <LangToggle />
              <NotificationBell onOpenLink={onOpenLink} variant="dk" />
              <span className="dk-sep" aria-hidden="true" />
              <UserMenu user={currentUser} roleWord={roleWord} themePref={themePref} setTheme={setTheme} showGetApp={showGetApp}
                onGetApp={() => setAppOpen(true)} onLogout={onLogout} currentView={currentView} />
            </div>
          </header>

        </div>

        {stripPlace && stripPlace.tabs.length > 1 && <PlaceTabs place={stripPlace} currentView={currentView} onGo={goFromStrip} />}

        {/* One frame for every page: the gutter, the top and bottom space and the page width live here
            (dk.css .dk-frame), so no page sets its own and every dashboard lines up with the top bar and tabs. */}
        <main className="dk-main dk-skin"><div className="dk-frame">{children}</div></main>
        <footer className="dk-foot">Genus Power Infrastructures Ltd. · Installer Pulse</footer>
      </div>

      <nav className="dk-bar" aria-label="Places">
        {barPlaces.map((p) => {
          const Icon = p.icon;
          return (
            <button key={p.id} type="button" className="dk-bar-i" aria-current={p === place ? 'page' : undefined} onClick={() => openPlace(p)}>
              <span className="dk-bar-ico"><Icon aria-hidden="true" /></span><span className="dk-bar-l">{p.label}</span>
            </button>
          );
        })}
        <button type="button" className="dk-bar-i" aria-current={moreCurrent ? 'page' : undefined} aria-expanded={moreOpen} onClick={() => setMoreOpen(true)}>
          <span className="dk-bar-ico"><MoreHorizontal aria-hidden="true" /></span><span className="dk-bar-l">More</span>
        </button>
      </nav>
      <div className={`dk-scrim${moreOpen ? ' open' : ''}`} onClick={() => setMoreOpen(false)} />
      <div className={`dk-sheet${moreOpen ? ' open' : ''}`} role="dialog" aria-label="More" aria-hidden={!moreOpen}>
        <div className="dk-grab" />
        <div className="dk-me">
          <Avatar user={currentUser} />
          <div><b>{currentUser?.name}</b><small>{roleWord}{currentUser?.employeeCode ? ` · ${currentUser.employeeCode}` : ''}</small></div>
        </div>
        {sheetPlaces.length > 0 && <h3>Places</h3>}
        {sheetPlaces.map((p) => (
          <React.Fragment key={p.id}>
            {p.tabs.map((t) => {
              const Icon = t.icon;
              return (
                <button key={t.view} type="button" className="dk-nv" aria-current={t.view === currentView ? 'page' : undefined} onClick={() => go(t.view)}>
                  <span className="dk-nv-ico"><Icon aria-hidden="true" /></span><span className="dk-l">{t.label}</span>
                </button>
              );
            })}
          </React.Fragment>
        ))}
        <h3>Account</h3>
        {showGetApp && (
          <button type="button" className="dk-nv" onClick={() => { setMoreOpen(false); setAppOpen(true); }}><span className="dk-nv-ico"><Smartphone aria-hidden="true" /></span><span className="dk-l">Get the App</span></button>
        )}
        <button type="button" className="dk-nv" onClick={cycleTheme}><span className="dk-nv-ico"><ThemeIcon aria-hidden="true" /></span><span className="dk-l">Appearance: {theme.label}</span></button>
        <button type="button" className="dk-nv" onClick={onLogout}><span className="dk-nv-ico"><LogOut aria-hidden="true" /></span><span className="dk-l">Sign Out</span></button>
      </div>

      {palOpen && <PagePalette places={places} onGo={(v) => { setPalOpen(false); go(v); }} onClose={() => setPalOpen(false)} />}

      {appOpen && createPortal(
        <div className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center p-3 sm:p-6 bg-slate-900/50" onClick={() => setAppOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Get the app" className="w-full max-w-[440px] max-h-[calc(100svh-24px)] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <GetAppPanel onClose={() => setAppOpen(false)} />
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}
