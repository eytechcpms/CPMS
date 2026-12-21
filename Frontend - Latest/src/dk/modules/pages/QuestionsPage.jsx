import React, { useCallback, useMemo } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import { LayoutList, BarChart3 } from 'lucide-react';
import ActionTracker from '../../../components/actions/ActionTracker';
import { Page } from '../kit';

// Today and actions > Questions: the Action Tracker (ATR), as two tabs. It has no side-bar entry of its own any more;
// the old address /action-tracker opens here (App.jsx). Shown to people whose role opens the Action Tracker
// (module action_tracker).
const PARTS = [
  { id: 'tasks', label: 'Tasks', icon: LayoutList, hint: 'Tasks, owners and due dates' },
  { id: 'report', label: 'Action Taken Report', icon: BarChart3, hint: 'What was done on every action, by function and by owner' },
];

export default function QuestionsPage({ module, currentUser }) {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const canTrack = (currentUser?.allowedViews || []).includes('action_tracker');
  const part = params.get('sub') === 'report' ? 'report' : 'tasks';
  const task = params.get('task');

  const setPart = (id) => {
    const next = new URLSearchParams(params);
    if (id === 'tasks') next.delete('sub'); else next.set('sub', id);
    next.delete('task'); next.delete('tab');
    setParams(next, { replace: true });
  };
  const clearTask = useCallback(() => {
    setParams((p) => { const next = new URLSearchParams(p); next.delete('task'); next.delete('tab'); return next; }, { replace: true });
  }, [setParams]);
  const openTask = useMemo(() => (task ? { id: task, tab: params.get('tab') || 'ACTIVITY', n: location.key } : null),
    [task, params, location.key]);

  const current = PARTS.find((p) => p.id === part);
  return (
    <Page title={module?.label || 'Action tracker'} sub={current.hint}>
      {!canTrack ? (
        <div className="dkm-card dkm-empty">The Action Tracker is not open to your role. An administrator gives it in Setup › Module Access Master.</div>
      ) : (
        <>
          <div role="tablist" aria-label="Action Tracker" className="dkm-seg">
            {PARTS.map((p) => (
              <button key={p.id} type="button" role="tab" aria-selected={part === p.id} aria-pressed={part === p.id} onClick={() => setPart(p.id)} title={p.hint}>
                <p.icon size={14} aria-hidden="true" style={{ verticalAlign: '-2px', marginRight: 5 }} />{p.label}
              </button>
            ))}
          </div>
          <p className="dkm-note" style={{ margin: '8px 0' }} title="How the Action tracker works">
            <b>How it works:</b> 1. Raise a task with an owner and a due date. 2. The owner works on it and adds updates. 3. It is closed when done, and the Action Taken Report shows what was done, by function and by owner.
          </p>
          <ActionTracker key={part} fixedTab={part} currentUser={currentUser} openTask={openTask} onOpened={clearTask} />
        </>
      )}
    </Page>
  );
}
