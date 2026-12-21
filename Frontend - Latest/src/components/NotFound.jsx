import React from 'react';
import { Compass, Home, ArrowLeft, ShieldAlert } from 'lucide-react';

export default function NotFound({ attempted, onHome }) {
  return (
    <div className="min-h-[calc(100vh-180px)] flex items-center justify-center p-6">
      <div className="max-w-lg w-full text-center">
        <div className="relative inline-flex items-center justify-center mb-6">
          <span className="text-[120px] leading-none font-black tracking-tighter bg-gradient-to-br from-[#0d2a44] via-[#1d4f7a] to-[#f26522] bg-clip-text text-transparent select-none">404</span>
          <span className="absolute -right-6 -top-2 w-12 h-12 rounded-2xl bg-orange-50 border border-orange-200 flex items-center justify-center shadow-sm">
            <Compass className="w-6 h-6 text-[#f26522]" />
          </span>
        </div>
        <h1 className="text-2xl font-extrabold text-[#0d2a44]">Page Not Found</h1>
        <p className="mt-2 text-sm text-slate-500">
          The page you tried to open doesn&apos;t exist, or your role doesn&apos;t have access to it.
        </p>
        {attempted && (
          <p className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-500">
            <ShieldAlert className="w-3.5 h-3.5 text-slate-400" /> Requested: <span className="font-mono font-bold text-slate-700">{attempted}</span>
          </p>
        )}
        <div className="mt-6 flex justify-center gap-2">
          <button onClick={() => window.history.back()}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-bold text-slate-700 hover:bg-slate-50">
            <ArrowLeft className="w-4 h-4" /> Go Back
          </button>
          <button onClick={onHome}
                  className="inline-flex items-center gap-2 rounded-lg bg-[#f26522] px-4 py-2 text-sm font-bold text-white hover:bg-[#d9551a]">
            <Home className="w-4 h-4" /> Go to My Home Page
          </button>
        </div>
        <p className="mt-6 text-[11px] text-slate-400">If you think you should have access, ask your administrator to update your module access.</p>
      </div>
    </div>
  );
}
