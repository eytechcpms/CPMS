// Where the DK dashboard modules get their data: the backend only (GET /api/v1/dk/<name>), built from this
// database for the signed-in person's areas (Backend/app/management/dk_live). Nothing is read from sample files.
// A page the backend has no source for answers 404 "NOT_CONNECTED: ..."; useDk then reports notConnected and the
// page says it has no data in the system yet.
import { useEffect, useState } from 'react';
import { api } from '../../services/api';

const cache = new Map(); // name -> Promise<data>, for one page visit
const NOT_CONNECTED = 'NOT_CONNECTED:';
const TIME_LIMIT_MS = 15000; // pages answer in milliseconds; a request this old was dropped (e.g. a server restart)

function once(name) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(Object.assign(new Error('The server did not answer in time.'), { late: true })), TIME_LIMIT_MS);
  });
  return Promise.race([api.req('GET', `/dk/${name}`, undefined, `Could not load "${name}"`), late])
    .finally(() => clearTimeout(timer));
}

/** One try, and one more after a second when the first was dropped or failed on the server's side. */
function fetchDk(name) {
  return once(name).catch((e) => {
    const msg = String(e?.message || '');
    const status = e?.status || 0;
    if (msg.startsWith(NOT_CONNECTED) || (status >= 400 && status < 500)) throw e;
    return new Promise((r) => setTimeout(r, 1000)).then(() => once(name));
  });
}

/** Loads one page's data once per visit; the same name is not fetched twice at the same time. */
export function loadDk(name) {
  if (!cache.has(name)) {
    const p = fetchDk(name).catch((e) => {
      const msg = String(e?.message || '');
      if (msg.startsWith(NOT_CONNECTED)) {
        const err = new Error(msg.slice(NOT_CONNECTED.length).trim());
        err.notConnected = true;
        throw err;
      }
      throw e;
    });
    // fresh figures on the next visit; a failure is forgotten at once so opening the page again tries again
    p.then(() => setTimeout(() => cache.delete(name), 30000), () => cache.delete(name));
    cache.set(name, p);
  }
  return cache.get(name);
}

/** Forget what was loaded, so the next read asks the server again (after a save). */
export const clearDk = () => cache.clear();

/** { data, error, notConnected, loading } for one page's data. `name` may be null to load nothing yet. */
export function useDk(name) {
  const [state, setState] = useState({ data: null, error: null, notConnected: false, loading: Boolean(name) });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!name) { setState({ data: null, error: null, notConnected: false, loading: false }); return undefined; }
    let live = true;
    setState((s) => ({ data: s.data, error: null, notConnected: false, loading: true }));
    loadDk(name).then(
      (data) => live && setState({ data, error: null, notConnected: false, loading: false }),
      (e) => live && setState({ data: null, error: e.message, notConnected: Boolean(e.notConnected), loading: false }),
    );
    return () => { live = false; };
  }, [name, attempt]);
  return { ...state, retry: () => setAttempt((n) => n + 1) };
}

/** Several at once: { data: {key: value}, error, notConnected, loading }. */
export function useDkMany(map) {
  const key = JSON.stringify(map);
  const [state, setState] = useState({ data: {}, error: null, notConnected: false, loading: true });
  useEffect(() => {
    let live = true;
    const entries = Object.entries(JSON.parse(key));
    setState((s) => ({ ...s, loading: true }));
    Promise.allSettled(entries.map(([, n]) => loadDk(n))).then((res) => {
      if (!live) return;
      const data = {};
      let error = null;
      let notConnected = false;
      res.forEach((r, i) => {
        if (r.status === 'fulfilled') data[entries[i][0]] = r.value;
        else { error = error || r.reason.message; notConnected = notConnected || Boolean(r.reason.notConnected); }
      });
      setState({ data, error, notConnected, loading: false });
    });
    return () => { live = false; };
  }, [key]);
  return state;
}

/** Name part for an area ("Uttar Pradesh" -> "uttar-pradesh"). */
export const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

