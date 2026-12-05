/*
 * Quasi-Hex service worker.
 *
 * Strategy:
 *  - App shell (/, manifest, map script, icons) is precached on install.
 *  - Navigations use the network first, with the app shell as fallback.
 *  - Same-origin static assets: cache-first, then network (with the
 *    response cached for next time).
 *  - /api/* and cross-origin requests (map tiles): network only —
 *    encoded names and map tiles must always be fresh.
 */

const CACHE_NAME = "quasi-hex-v1.2.1-location-privacy";
const APP_SHELL = [
  "./",
  "./manifest.json",
  "./static/map-grid.js?v=privacy-1",
  "./static/location-privacy.js",
  "./static/icons/icon-192.png",
  "./static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((key) => key.startsWith("quasi-hex-") && key !== CACHE_NAME).map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Never cache the API or cross-origin resources (tiles, CDN scripts).
  if (event.request.method !== "GET" || url.pathname.startsWith("/api/") || url.origin !== self.location.origin) {
    return;
  }

  if (event.request.mode === "navigate") {
    event.respondWith(fetch(event.request).catch(() => caches.match("./")));
    return;
  }

  event.respondWith(
    caches.match(event.request).then((cached) => {
      if (cached) return cached;
      return fetch(event.request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        }
        return response;
      });
    })
  );
});
