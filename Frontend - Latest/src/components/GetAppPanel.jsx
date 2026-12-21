import React, { useEffect, useMemo, useState } from 'react';
import { Download, Smartphone, X } from 'lucide-react';
import QR from '../lib/qr';
import { appAddress, canPrompt, isStandalone, onInstallChange, promptInstall, wasInstalled } from '../lib/install';

/** The QR code as one SVG path, always black on white (a camera cannot read light-on-dark). */
function QrCode({ text, className = '' }) {
  const drawing = useMemo(() => {
    try {
      const qr = QR.make(text);
      return { side: qr.size + 8, d: QR.path(qr, 4) };
    } catch {
      return null; // an address too long for a code: the steps still stand
    }
  }, [text]);
  if (!drawing) return null;
  return (
    <svg
      viewBox={`0 0 ${drawing.side} ${drawing.side}`}
      role="img"
      aria-label={`QR code that opens ${text.replace(/^https?:\/\//, '')}`}
      shapeRendering="crispEdges"
      className={`block w-full h-full ${className}`}
      style={{ forcedColorAdjust: 'none' }}
    >
      {/* the white is drawn, not a background, so a contrast theme cannot repaint it */}
      <rect width={drawing.side} height={drawing.side} fill="#fff" />
      <path d={drawing.d} fill="#000" />
    </svg>
  );
}

/**
 * Get the app: put Installer Pulse on a phone or a laptop (ported from the Genus_dk home page card).
 * Steps per device, a QR code that opens the app's address on a phone, and Install app when the
 * browser offers it. Hidden inside the installed app.
 *  - `showQr`: 'wide' (default) shows the code from 1024 px only (on a phone the page is already open),
 *    'always' shows it on every size.
 */
export default function GetAppPanel({ className = '', showQr = 'wide', compact = false, onClose }) {
  const [, force] = useState(0);
  useEffect(() => onInstallChange(() => force((n) => n + 1)), []);
  const address = useMemo(() => appAddress(), []);
  if (isStandalone() || wasInstalled()) return null;

  const host = address.url.replace(/^https?:\/\//, '');
  const qrBox = showQr === 'always' ? 'flex' : 'hidden lg:flex';

  // Hero (login page, large screens, under the product line beside the artwork): the code on the left,
  // a short line beside it; the per-device steps show only when the column is wide enough for them.
  if (compact === 'hero') {
    return (
      <div className={`[container-type:inline-size] ${className}`}>
        {/* Narrow column: the title and line across the top, the code and the address below them.
            Wider: the code on the left, everything else beside it. */}
        <div className="rounded-2xl bg-white/85 backdrop-blur-md border border-white/70 ring-1 ring-[#0a6cb3]/10 shadow-[0_12px_36px_rgba(11,58,74,0.12)] p-3 grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-2 items-center [grid-template-areas:'t_t'_'q_a'] [@container(min-width:300px)]:grid-cols-[96px_minmax(0,1fr)] [@container(min-width:300px)]:gap-y-1 [@container(min-width:300px)]:items-start [@container(min-width:300px)]:[grid-template-areas:'q_t'_'q_a'] text-[11.5px] leading-snug text-slate-600">
          <span className="[grid-area:q] block w-full aspect-square self-center rounded-lg border border-slate-200 bg-white overflow-hidden">
            <QrCode text={address.url} />
          </span>
          <div className="[grid-area:t] min-w-0">
            <h3 className="flex items-center gap-1.5 text-[14px] font-bold text-[#0b3a4a]">
              <Smartphone className="w-4 h-4 text-[#1f9aa8]" aria-hidden="true" />
              Get the app
            </h3>
            <p className="mt-0.5">Scan with your phone camera to open Installer Pulse, then add it to the phone. No app store.</p>
          </div>
          <div className="[grid-area:a] min-w-0">
            <p className="hidden [@media(min-height:740px)]:[@container(min-width:360px)]:block"><b className="text-[#0b3a4a] font-semibold">Android:</b> Chrome menu, Install app. <b className="text-[#0b3a4a] font-semibold">iPhone:</b> Safari Share, Add to Home Screen. <b className="text-[#0b3a4a] font-semibold">Laptop:</b> install icon in the address bar.</p>
            <p className="[@media(min-height:740px)]:[@container(min-width:360px)]:mt-1 [overflow-wrap:anywhere]">Or type on the phone: <b className="block text-[#0b3a4a] font-semibold [@container(min-width:300px)]:inline">{host}</b></p>
            {address.local && <p className="mt-0.5 text-[10.5px] text-amber-700">This address is this computer only. Set VITE_PUBLIC_APP_URL in Frontend/.env.</p>}
            {canPrompt() && (
              <button type="button" onClick={() => promptInstall()} className="mt-1.5 inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[12px] font-semibold text-[#0b3a4a] hover:bg-slate-50">
                <Download className="w-3.5 h-3.5" aria-hidden="true" />
                Install app
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  // Compact (login page below 1280 px, under the sign-in card): the code on the left, the steps
  // beside it, so the card and this still fit one screen.
  if (compact) {
    return (
      <div className={`rounded-2xl bg-white/90 backdrop-blur-md border border-white/70 ring-1 ring-[#0a6cb3]/5 shadow-[0_12px_36px_rgba(11,58,74,0.14)] p-3.5 sm:p-4 text-[#0b3a4a] flex gap-3.5 items-start ${className}`}>
        <span className="hidden lg:block shrink-0 w-[104px] h-[104px] rounded-lg border border-slate-200 bg-white overflow-hidden">
          <QrCode text={address.url} />
        </span>
        <div className="min-w-0 text-[11.5px] leading-snug text-slate-600">
          <h3 className="flex items-center gap-1.5 text-[14px] font-bold text-[#0b3a4a]">
            <Smartphone className="w-4 h-4 text-[#1f9aa8]" aria-hidden="true" />
            Get the app
          </h3>
          <p className="mt-0.5">
            <span className="hidden lg:inline">Scan with your phone camera to open Installer Pulse, then add it to the phone. </span>
            Opens from its own icon, full screen. No app store.
          </p>
          <p className="mt-1"><b className="text-[#0b3a4a] font-semibold">Android:</b> Chrome menu, Install app. <b className="text-[#0b3a4a] font-semibold">iPhone:</b> Safari Share, Add to Home Screen. <b className="text-[#0b3a4a] font-semibold">Laptop:</b> install icon in the address bar.</p>
          <p className="hidden lg:block mt-1 [overflow-wrap:anywhere]">Or type: <b className="text-[#0b3a4a] font-semibold">{host}</b></p>
          {address.local && <p className="hidden lg:block mt-0.5 text-[10.5px] text-amber-700">This address is this computer only. Set VITE_PUBLIC_APP_URL in Frontend/.env.</p>}
          {canPrompt() && (
            <button type="button" onClick={() => promptInstall()} className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#0b3a4a] hover:bg-slate-50">
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              Install app
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className={`relative rounded-2xl bg-white/95 backdrop-blur border border-slate-200 shadow-[0_10px_30px_rgba(11,58,74,0.10)] p-4 sm:p-5 text-[#0b3a4a] ${className}`}>
      {onClose && (
        <button type="button" onClick={onClose} aria-label="Close" className="absolute top-3 right-3 p-1.5 rounded-md text-slate-500 hover:bg-slate-100">
          <X className="w-4 h-4" />
        </button>
      )}
      <h3 className="flex items-center gap-2 text-[15px] font-bold">
        <Smartphone className="w-4 h-4 text-[#1f9aa8]" aria-hidden="true" />
        Get the app
      </h3>
      <p className="mt-1 text-[12.5px] leading-snug text-slate-600">
        Put Installer Pulse on your phone or laptop. It opens from its own icon, full screen, and you sign in the same way. There is nothing to get from an app store.
      </p>
      <ul className="mt-2 space-y-1 pl-4 list-disc text-[12.5px] leading-snug text-slate-600 marker:text-slate-400">
        <li><b className="text-[#0b3a4a] font-semibold">Android:</b> in Chrome, open the menu and tap Install app.</li>
        <li><b className="text-[#0b3a4a] font-semibold">iPhone or iPad:</b> in Safari, tap Share, then Add to Home Screen.</li>
        <li><b className="text-[#0b3a4a] font-semibold">Laptop:</b> in Chrome or Edge, click the install icon at the right of the address bar.</li>
      </ul>

      <div className={`${qrBox} items-center gap-3.5 mt-3`}>
        <span className="shrink-0 w-[112px] h-[112px] rounded-xl border border-slate-200 bg-white overflow-hidden">
          <QrCode text={address.url} />
        </span>
        <p className="text-[12px] leading-snug text-slate-600 min-w-0">
          <b className="block text-[#0b3a4a] font-semibold">On a laptop?</b>
          Point your phone camera at this code to open Installer Pulse on the phone. Then follow the step above for your phone.
          <span className="block mt-1.5">Or type this address on the phone:</span>
          <span className="block font-semibold text-[#0b3a4a] [overflow-wrap:anywhere]">{host}</span>
          {address.lan && <span className="block mt-1 text-[11px] text-slate-500">Phone and laptop must be on the same Wi-Fi.</span>}
          {address.local && <span className="block mt-1 text-[11px] text-amber-700">This address is this computer only; a phone cannot open it. Set VITE_PUBLIC_APP_URL in Frontend/.env.</span>}
        </p>
      </div>

      {canPrompt() && (
        <button
          type="button"
          onClick={() => promptInstall()}
          className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-[13px] font-semibold text-[#0b3a4a] hover:bg-slate-50"
        >
          <Download className="w-4 h-4" aria-hidden="true" />
          Install app
        </button>
      )}
    </div>
  );
}
