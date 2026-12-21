import React from 'react';

/**
 * A page that fails to draw (an error while rendering, or a page file that no longer exists after an update) used to
 * leave a blank white screen. This shows what happened and a way out instead; a page file missing after an update
 * reloads once by itself to pick up the new version.
 */
const STALE = /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|ChunkLoadError|Loading chunk .* failed/i;
const KEY = 'cpms.reloaded-for-update';

export function reloadForUpdate() {
  try {
    if (sessionStorage.getItem(KEY)) return false;   // once only, so a real fault cannot loop
    sessionStorage.setItem(KEY, String(Date.now()));
  } catch { /* storage blocked: still reload once */ }
  window.location.reload();
  return true;
}

export const isStaleChunk = (err) => STALE.test(String(err?.message || err || ''));

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error) {
    // eslint-disable-next-line no-console
    console.error('Page failed to draw:', error);
    if (isStaleChunk(error)) reloadForUpdate();
  }

  componentDidUpdate(prev) {
    // moving to another page clears the error
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = isStaleChunk(error);
    return (
      <div role="alert" style={{ maxWidth: 560, margin: '12vh auto', padding: 28, textAlign: 'center', background: '#fff', borderRadius: 16, boxShadow: '0 10px 30px -12px rgba(13,42,68,.3)', fontFamily: 'inherit', color: '#0d2a44' }}>
        <h2 style={{ fontSize: 20, fontWeight: 800, margin: '0 0 8px' }}>{stale ? 'The app was just updated' : 'This page could not be shown'}</h2>
        <p style={{ margin: '0 0 18px', fontSize: 14, lineHeight: 1.5, color: '#475569' }}>
          {stale ? 'A newer version is available. Reload to continue.' : 'Something went wrong while drawing this page. Your data is safe. Reload the page, or go back to Today.'}
        </p>
        <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
          <button type="button" onClick={() => { try { sessionStorage.removeItem(KEY); } catch { /* ignore */ } window.location.reload(); }}
            style={{ border: 0, borderRadius: 10, padding: '10px 20px', fontWeight: 700, color: '#fff', cursor: 'pointer', background: 'linear-gradient(135deg,#0051ac,#1f7ae0)' }}>Reload</button>
          <button type="button" onClick={() => { window.location.assign('/'); }}
            style={{ border: '1px solid #cbd5e1', borderRadius: 10, padding: '10px 20px', fontWeight: 700, color: '#0d2a44', cursor: 'pointer', background: '#fff' }}>Go to Today</button>
        </div>
        {!stale && <p style={{ margin: '16px 0 0', fontSize: 11, color: '#94a3b8', wordBreak: 'break-word' }}>{String(error?.message || error).slice(0, 200)}</p>}
      </div>
    );
  }
}
