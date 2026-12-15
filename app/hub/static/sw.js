// Pylo Mobile: tiene in memoria l'app per aprirla anche senza rete (i dati restano quelli dell'ultima apertura).
const CACHE = "pylo-v6";
const SHELL = ["/", "/style.css?v=6", "/app.js?v=6", "/manifest.webmanifest", "/icon-192.png", "/icon-180.png", "/logo-ausl.svg"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.pathname.startsWith("/m/") || u.pathname.startsWith("/cal/") || u.pathname.startsWith("/hub/")) return;
  e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; })
    .catch(() => caches.match(e.request).then(r => r || caches.match("/"))));
});
