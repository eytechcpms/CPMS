import React, { Suspense } from 'react';
import { DK_MODULE_BY_VIEW } from './registry';
import { Spinner } from './kit';
import './dkm.css';

/** Opens one DK dashboard module by its view code. */
export default function DkModule({ view, currentUser, onNavigate }) {
  const module = DK_MODULE_BY_VIEW[view];
  if (!module) return null;
  const Comp = module.component;
  return (
    <Suspense fallback={<div className="dkm-page"><Spinner /></div>}>
      <Comp module={module} currentUser={currentUser} onNavigate={onNavigate} />
    </Suspense>
  );
}
