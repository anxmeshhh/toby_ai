// Keeps the page's own files, so that it opens without internet and can say what is wrong. Always the newest when there is
// internet. Only the files in this list: never an address you opened, and nothing that Toby says.
const KEPT = 'toby-page', FILES = ['./', 'app.css', 'app.js', 'ask.js', 'beetle.js', 'boot.js', 'code.js', 'files.js', 'fonts.css', 'icon-180.png', 'icon-512.png', 'line.js', 'live.js', 'lock.js', 'manifest.webmanifest', 'mic.js', 'pages.js', 'parts.js', 'talk.js'];
const known = new Map(FILES.map(f => [new URL(f, self.registration.scope).pathname, f])); known.set(new URL('index.html', self.registration.scope).pathname, './');
addEventListener('install', e => { skipWaiting(); e.waitUntil(caches.open(KEPT).then(c => c.addAll(FILES.map(f => new Request(f, {cache: 'reload'}))))); });
addEventListener('activate', e => e.waitUntil(clients.claim()));
addEventListener('fetch', e => {
  const file = known.get(new URL(e.request.url).pathname);
  if (e.request.method !== 'GET' || !file) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const copy = r.clone(); e.waitUntil(caches.open(KEPT).then(c => c.put(file, copy))); } return r; }, async () => await caches.match(file) || Response.error()));
});
