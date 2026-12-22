// The citizen app's service worker. It keeps exactly one thing on the phone: the
// "no connection" page. Nothing else is cached: no report, no photo, no API answer,
// and no officer page, so a shared or lost phone gives nothing away.
const CACHE = "offline-v1";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/offline.html", "/icon-192.png"])));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return; // everything else goes to the network as usual
  e.respondWith(fetch(e.request).catch(() => caches.match("/offline.html")));
});
