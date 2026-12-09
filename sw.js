/* Survey app – service worker: keeps the app on the phone so it opens without signal.
   VERSION is stamped by tools/build.py (app version + hash of index.html), so every change
   to the app gives a new service worker. A new version waits until the user taps "Reload"
   in the app – it never takes over by itself (a reload would drop the meter connection).
   Only the app's own files and the Google font are handled; nothing else is intercepted. */
const VERSION = '0.4.0+53d36c9f21';
const CACHE = 'survey-app-' + VERSION;
const FONTS = 'survey-fonts';
const SHELL = ['./', './manifest.webmanifest', './icon-192.png', './icon-512.png'];
const FONT_CSS = 'https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@100..125,400..800&display=swap';
const SCOPE = new URL('./', self.location).pathname;

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(SHELL.map(u => new Request(u, { cache: 'reload' })));
    try { await cacheFonts(); } catch (err) { /* fonts are optional: the CSS falls back to system fonts */ }
  })());
});

async function cacheFonts() {
  const fc = await caches.open(FONTS);
  if (await fc.match(FONT_CSS)) return;
  const css = await fetch(FONT_CSS);
  if (!css.ok) return;
  const text = await css.clone().text();
  const urls = [...text.matchAll(/url\((https:\/\/fonts\.gstatic\.com\/[^)]+)\)/g)].map(m => m[1]);
  for (const u of urls) { const r = await fetch(u); if (r.ok) await fc.put(u, r); }
  await fc.put(FONT_CSS, css);
}

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('survey-app-') && k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('message', e => {
  if (e.data === 'skipWaiting') self.skipWaiting();
  else if (e.data === 'version' && e.source) e.source.postMessage({ type: 'version', version: VERSION });
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin === self.location.origin) {
    // the app page itself: scope root or index.html (other paths on the site are not the app)
    if (req.mode === 'navigate' && (url.pathname === SCOPE || url.pathname === SCOPE + 'index.html')) {
      e.respondWith(caches.open(CACHE).then(c => c.match('./')).then(r => r || fetch(req)));
      return;
    }
    const rel = './' + url.pathname.slice(SCOPE.length);
    if (url.pathname.startsWith(SCOPE) && SHELL.includes(rel) && rel !== './') {
      e.respondWith(caches.open(CACHE).then(c => c.match(rel)).then(r => r || fetch(req)));
    }
    return;
  }
  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    e.respondWith((async () => {
      const fc = await caches.open(FONTS);
      const hit = await fc.match(req.url);
      if (hit) return hit;
      const r = await fetch(req);
      if (r.ok) fc.put(req.url, r.clone());
      return r;
    })());
  }
});
