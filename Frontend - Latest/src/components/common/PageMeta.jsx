// The page header lives in the app's top bar, not in each page. The top bar shows the page title and its
// definition (from dk/places.js). A page that has a better, live definition (for example "Every KPI in the
// KPI Library · Dec 2026") hands it up with <PageMeta sub="…" />; it renders nothing where it stands.
import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';

const ReadCtx = createContext({});
const WriteCtx = createContext(null);

export function PageMetaProvider({ children }) {
  const [meta, setMeta] = useState({});
  return (
    <WriteCtx.Provider value={setMeta}>
      <ReadCtx.Provider value={meta}>{children}</ReadCtx.Provider>
    </WriteCtx.Provider>
  );
}

/** What the open page told the top bar: { sub }. */
export const usePageMeta = () => useContext(ReadCtx);

/** Sets the definition line under the title in the top bar while this page is open. */
export function PageMeta({ sub }) {
  const set = useContext(WriteCtx);
  const value = typeof sub === 'string' || typeof sub === 'number' ? String(sub) : '';
  useEffect(() => {
    if (!set) return undefined;
    set({ sub: value });
    return () => set({});
  }, [set, value]);
  return null;
}

/** The current definition, falling back to the page's static hint. */
export function usePageSub(fallback) {
  const { sub } = usePageMeta();
  return useMemo(() => sub || fallback || '', [sub, fallback]);
}

export default PageMeta;
