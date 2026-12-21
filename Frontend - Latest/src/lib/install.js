// The installable app (ported from Genus_dk/installer-pulse, docs/mobile-app.md there).
// - Registers /sw.js, which never touches /api/ and stores nothing personal (see public/sw.js).
// - Keeps the browser's install offer (`beforeinstallprompt`) so an "Install app" button can use it.
//   The offer is sent once and can come before React renders, so initInstall() runs from main.jsx.
// - Says whether the page runs as the installed app, where "Get the app" is not shown.

let offer = null;
let installed = false;
const listeners = new Set();
const emit = () => listeners.forEach((fn) => fn());

export function isStandalone() {
  if (typeof window === 'undefined') return false;
  if (window.navigator.standalone === true) return true; // iPhone / iPad home-screen app
  return ['standalone', 'fullscreen', 'minimal-ui', 'window-controls-overlay']
    .some((m) => window.matchMedia && window.matchMedia(`(display-mode: ${m})`).matches);
}

export function initInstall() {
  if (typeof window === 'undefined') return;
  // A service worker runs on https or localhost only; the browser installs only such a site.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    }, { once: true });
  }
  window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); offer = e; emit(); });
  window.addEventListener('appinstalled', () => { offer = null; installed = true; emit(); });
}

/** True when the browser has offered to install right now (Chrome / Edge on Android and laptops). */
export const canPrompt = () => Boolean(offer);
export const wasInstalled = () => installed;

/** Shows the browser's own install dialog. Returns 'accepted', 'dismissed' or 'unavailable'. */
export async function promptInstall() {
  const e = offer;
  offer = null;
  emit();
  if (!e) return 'unavailable';
  try {
    await e.prompt();
    const choice = await e.userChoice;
    return choice?.outcome || 'dismissed';
  } catch {
    return 'unavailable'; // the browser withdrew its offer
  }
}

export function onInstallChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

const LOCAL = /^(localhost|127\.\d+\.\d+\.\d+|\[::1\]|0\.0\.0\.0)$/i;

/**
 * The address the QR code opens on a phone:
 * VITE_PUBLIC_APP_URL when set; else this page's own address, unless that is localhost (a phone
 * cannot reach it), in which case the dev server's network address worked out by vite.config.js.
 * `local` says the code would point at this computer only.
 */
export function appAddress() {
  const configured = (import.meta.env.VITE_PUBLIC_APP_URL || '').trim().replace(/\/+$/, '');
  if (configured) return { url: configured, local: LOCAL.test(new URL(configured).hostname) };
  const here = window.location.origin;
  if (!LOCAL.test(window.location.hostname)) return { url: here, local: false };
  // eslint-disable-next-line no-undef
  const lan = typeof __DEV_LAN_URL__ !== 'undefined' ? __DEV_LAN_URL__ : '';
  return lan ? { url: lan, local: false, lan: true } : { url: here, local: true };
}
