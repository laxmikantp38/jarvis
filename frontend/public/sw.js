// The installable app's service worker. Network only: nothing is cached, so a rebuilt interface is never
// served stale. Navigations get a short message instead of the browser's error page when the service is down.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(
    fetch(event.request).catch(
      () =>
        new Response(
          '<!doctype html><meta charset="utf-8"><title>Starting…</title><body style="background:#050e1c;color:#bff4ff;font:16px system-ui;display:grid;place-items:center;height:100vh;margin:0"><p>Starting up… this window refreshes by itself.</p><script>setTimeout(()=>location.reload(),5000)</script>',
          { headers: { "Content-Type": "text/html; charset=utf-8" } },
        ),
    ),
  );
});
