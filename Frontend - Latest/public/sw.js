// Installer Pulse service worker (ported from Genus_dk/installer-pulse/public/sw.js). It lets a phone or a
// laptop install the site as an app, and shows a plain offline page when a page cannot be reached.
// It keeps nothing personal:
// - Nothing under /api/ is ever handled or stored: every figure, name and account comes from the network.
// - Only GET requests to this site are handled. Sign-in, uploads and requests to other sites (fonts)
//   are left to the browser untouched.
// - The only files stored are those in PRECACHE (offline page, manifest, icons), the same for everyone.
//   Pages and scripts always come from the network, so after sign-out nothing of the person stays here.
// Change VERSION whenever PRECACHE or the offline page changes; the new worker takes over at once and
// deletes the old cache.
"use strict";
const VERSION = "1";
const PREFIX = "genus-installer-pulse-";
const CACHE = PREFIX + "v" + VERSION;
const OFFLINE = "/offline.html";
const PRECACHE = [
  OFFLINE,
  "/manifest.webmanifest",
  "/icons/icon-180.png",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: "reload" }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith(PREFIX) && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  // A page: from the network; with no network, the offline page.
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE).then((r) => r || Response.error())));
    return;
  }
  // A stored file: network first, the stored copy when the network fails. Everything else is untouched.
  if (!PRECACHE.includes(url.pathname)) return;
  event.respondWith(fetch(req).catch(() => caches.match(url.pathname).then((r) => r || Response.error())));
});
