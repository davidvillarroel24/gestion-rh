const CACHE = "licencias-shell-v1";
const ASSETS = [
  "/static/licencias/movil.css",
  "/static/licencias/movil.js",
  "/licencias/manifest.webmanifest",
  "/static/licencias/icon.svg",
  "/static/licencias/offline.html",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((key) => key.startsWith("licencias-shell-") && key !== CACHE).map((key) => caches.delete(key))
  )).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET" || new URL(request.url).origin !== self.location.origin) return;
  const url = new URL(request.url);
  if (ASSETS.includes(url.pathname)) {
    event.respondWith(caches.match(request).then((cached) => cached || fetch(request)));
    return;
  }
  // Las páginas autenticadas y las respuestas JSON nunca se guardan en caché.
  if (request.mode === "navigate" && url.pathname === "/licencias/movil/") {
    event.respondWith(fetch(request).catch(() => caches.match("/static/licencias/offline.html")));
  }
});
