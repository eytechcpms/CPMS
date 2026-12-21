import { createPortal } from 'react-dom';

// Floating "unsaved changes" bar pinned to the bottom of the viewport, so Save stays
// reachable without scrolling on phone, tablet and desktop. Rendered into <body> so no
// transformed / filtered ancestor can trap `position: fixed`. Sits above the DK bottom bar.
// `mobileOnly` hides it from the lg breakpoint up (when Save is already on screen).
export default function StickySaveBar({ show, label, mobileOnly = false, children }) {
  if (!show || typeof document === 'undefined') return null;
  return createPortal(
    <div className="dk-skin"><div className={`fixed inset-x-3 lg:left-auto lg:right-6 lg:max-w-md z-40 flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 shadow-lg ${mobileOnly ? 'lg:hidden' : ''}`}
         style={{ bottom: 'calc(var(--bar-h, 0px) + env(safe-area-inset-bottom, 0px) + 12px)' }}
         role="region" aria-label="Unsaved changes">
      <span className="flex-1 min-w-0 truncate text-[11px] font-bold text-amber-700">{label}</span>
      {children}
    </div></div>,
    document.body,
  );
}
