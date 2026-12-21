// The app's address book: one URL per page, built from the places in dk/places.js so the menu and the
// addresses can never disagree.
//   /today                          a place with one page lives at the place's own address
//   /performance/kpi-tree           a page inside a place with several pages
//   /performance                    opens the first page of that place the person may see
// Pages are keyed by their view code (the code the backend module master uses for access).
import { PLACES, UNLISTED, viewMeta, DK_HOME } from './dk/places';

export const LOGIN_PATH = '/login';

const slug = (s) => String(s).toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');

const byView = new Map();
const byPath = new Map();
export const PLACE_ROOTS = []; // places with several pages: { path, views }

for (const place of PLACES) {
  const base = `/${slug(place.label)}`;
  const own = place.views.find((v) => slug(viewMeta(v).label) === slug(place.label)) || (place.views.length === 1 ? place.views[0] : null);
  for (const view of place.views) {
    if (byView.has(view)) continue;
    const path = view === own ? base : `${base}/${slug(viewMeta(view).label) || slug(view)}`;
    byView.set(view, path);
    byPath.set(path, view);
  }
  if (!own) PLACE_ROOTS.push({ path: base, views: place.views });
}
// Pages that keep an address without a side-bar place (e.g. /action-tracker, now opened from Questions).
for (const { view, path } of UNLISTED) {
  if (byView.has(view)) continue;
  byView.set(view, path);
  byPath.set(path, view);
}

/** Every page with its address: [{ view, path }]. */
export const ROUTES = [...byView.entries()].map(([view, path]) => ({ view, path }));

/** The address of a page (view code). Unknown codes get an address of their own so a link never breaks. */
export const pathOf = (view) => byView.get(view) || `/${slug(view || '')}`;

/** The page (view code) at an address, or null. Trailing slashes are ignored. */
export const viewOf = (pathname) => byPath.get((pathname || '/').replace(/\/+$/, '') || '/') || null;

/** Where a person starts after signing in. */
export const homePathOf = (user, dkUi) => pathOf(dkUi ? DK_HOME : user?.defaultView || 'station');
