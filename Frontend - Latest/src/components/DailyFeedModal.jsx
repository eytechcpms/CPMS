import React, { useState } from 'react';
import { Database, CheckCircle2, RefreshCw, X, FileText, AlertCircle, Cpu } from 'lucide-react';
import Portal from './common/Portal';

export default function DailyFeedModal({ isOpen, onClose }) {
  const [syncing, setSyncing] = useState(false);
  const [lastSync, setLastSync] = useState('Today at 06:15:32 AM');
  const [recordsCount, setRecordsCount] = useState(18420);

  if (!isOpen) return null;

  const handleSimulateSync = () => {
    setSyncing(true);
    setTimeout(() => {
      setSyncing(false);
      setLastSync('Just now (06:22 AM feed batch)');
      setRecordsCount(recordsCount + 14);
    }, 1200);
  };

  return (
    <Portal>
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl border border-slate-200 max-w-lg w-full p-4 sm:p-6 animate-scaleIn">
        
        <div className="flex items-center justify-between gap-3 pb-4 border-b border-slate-200">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-8 h-8 shrink-0 rounded-lg bg-sky-100 text-[#195584] flex items-center justify-center">
              <Database className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <h3 className="font-bold text-sm text-[#0d2a44]">Central Daily Feed File Engine</h3>
              <p className="text-[11px] text-slate-500">"Built from one daily feed file" - 06:00 AM Sync Cadence</p>
            </div>
          </div>
          <button onClick={onClose} aria-label="Close" className="shrink-0 text-slate-400 hover:text-slate-600">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="space-y-4 my-4 text-xs">
          
          <div className="bg-slate-50 p-3.5 rounded-lg border border-slate-200 space-y-2">
            <div className="flex flex-wrap justify-between gap-x-2">
              <span className="text-slate-500">Current Ingested File:</span>
              <strong className="min-w-0 text-slate-800 font-mono [overflow-wrap:anywhere]">PULSE_FEED_20261124_0600.DAT</strong>
            </div>
            <div className="flex flex-wrap justify-between gap-x-2">
              <span className="text-slate-500">Last Successful Sync:</span>
              <strong className="text-emerald-700">{lastSync}</strong>
            </div>
            <div className="flex flex-wrap justify-between gap-x-2">
              <span className="text-slate-500">Total Meter Records Ingested:</span>
              <strong className="text-[#0d2a44]">{recordsCount.toLocaleString()}</strong>
            </div>
          </div>

          <div className="space-y-2">
            <div className="font-semibold text-slate-700">Feed Data Ingestion Sources:</div>
            
            <div className="flex items-center justify-between gap-2 p-2 rounded bg-emerald-50 text-emerald-900 border border-emerald-200">
              <div className="flex items-center gap-2 min-w-0">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                <span className="min-w-0">AMI Head-End System (HES) Push Gateway</span>
              </div>
              <span className="shrink-0 font-mono text-[11px]">99.8% Parsed</span>
            </div>

            <div className="flex items-center justify-between gap-2 p-2 rounded bg-emerald-50 text-emerald-900 border border-emerald-200">
              <div className="flex items-center gap-2 min-w-0">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                <span className="min-w-0">Installer Pulse Mobile Field APK Sync</span>
              </div>
              <span className="shrink-0 font-mono text-[11px]">100% Photos Synced</span>
            </div>

            <div className="flex items-center justify-between gap-2 p-2 rounded bg-emerald-50 text-emerald-900 border border-emerald-200">
              <div className="flex items-center gap-2 min-w-0">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                <span className="min-w-0">Discom MDM Billing Handshake File</span>
              </div>
              <span className="shrink-0 font-mono text-[11px]">Valid</span>
            </div>
          </div>

          <p className="text-[11px] text-slate-500 leading-relaxed">
            All 19 KPIs in seven result areas are recomputed deterministically upon daily feed file receipt. Red exceptions are flagged automatically to respective station engineers.
          </p>

        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-4 border-t border-slate-200">
          <button
            onClick={handleSimulateSync}
            disabled={syncing}
            className="flex items-center gap-1.5 text-xs font-semibold bg-[#195584] hover:bg-[#0b3558] text-white px-3.5 py-2 rounded-lg transition disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
            <span>{syncing ? 'Ingesting Batch...' : 'Simulate Feed Re-Sync'}</span>
          </button>

          <button
            onClick={onClose}
            className="text-xs font-semibold text-slate-600 hover:text-slate-800 px-4 py-2"
          >
            Close
          </button>
        </div>

      </div>
    </div>
    </Portal>
  );
}
