// Shows a small page when there is no internet, and alerts when Ingazi is closed. It never keeps marks, money or any page of a person in the phone.
const KEEP = "ingazi-offline-2", PAGE = "/static/offline.html";
self.addEventListener("install", (e) => e.waitUntil(caches.open(KEEP).then((c) => c.add(PAGE)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((all) => Promise.all(all.filter((k) => k !== KEEP).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  if (e.request.mode === "navigate" && e.request.method === "GET") e.respondWith(fetch(e.request).catch(() => caches.match(PAGE)));
});

// An alert sent by Ingazi. Only this phone can open it; it holds a short sentence and the page to open.
self.addEventListener("push", (e) => {
  let d = { title: "Ingazi", body: "Something new for you", url: "/alerts" };
  try { d = { ...d, ...e.data.json() }; } catch { /* an empty push: the default words */ }
  e.waitUntil(self.registration.showNotification(d.title, { body: d.body, icon: "/static/img/icon-192.png", badge: "/static/img/icon-192.png", data: { url: d.url }, tag: d.url }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || "/alerts", self.location.origin);
  if (url.origin !== self.location.origin) return; // only pages of Ingazi
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((all) => {
    const open = all.find((c) => new URL(c.url).origin === url.origin);
    return open ? open.navigate(url.href).then((c) => (c || open).focus()) : clients.openWindow(url.href);
  }));
});
