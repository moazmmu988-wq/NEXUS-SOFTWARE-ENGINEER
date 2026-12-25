// Offline shell for NEXUS. The app's own data lives on the phone; this only makes
// the interface open without a network. API calls are never cached with fake data:
// when offline they fail, and the page says so.
const CACHE = "nexus-shell-__VERSION__";
const SHELL = ["/", "/static/styles.css", "/static/app.js", "/manifest.webmanifest",
               "/static/icon-192.png", "/static/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) {
    event.respondWith(fetch(event.request).catch(() =>
      new Response(JSON.stringify({detail: "offline"}), {
        status: 503, headers: {"Content-Type": "application/json"}})));
    return;
  }
  // Network first for the shell: a new build must win over a cached page.
  event.respondWith(
    fetch(event.request).then((response) => {
      const copy = response.clone();
      caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => {});
      return response;
    }).catch(() => caches.match(event.request).then((hit) => hit || caches.match("/")))
  );
});
