// Minimal service worker: makes the app installable and shows an offline page.
// Data (orders, status) always comes live from the server.
const CACHE = "scribe-v1";
const SHELL = ["/static/icon-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if (e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><body dir="rtl" style="font-family:Arial;padding:2em">' +
    '<h2>אין חיבור לאינטרנט</h2><p>מתמלל הישיבות צריך חיבור לרשת. נסו שוב כשהחיבור יחזור.</p></body>',
    { headers: { "Content-Type": "text/html; charset=utf-8" } })));
});
