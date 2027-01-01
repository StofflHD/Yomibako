// Macht Yomibako ohne Verbindung nutzbar: die Oberfläche und gespeicherte Bücher.
// Gespeichert wird in src/lib/offline.svelte.js, je Buch ein eigener Cache.
const SHELL = 'yomibako-shell';
const BOOK = 'yomibako-book-';

self.addEventListener('install', (event) => {
  self.skipWaiting();
  // Speichern am Service Worker vorbei: Sonst geht der Lesestand verloren, wenn die
  // Seite im selben Moment geschlossen wird. Wo das fehlt, hilft src/lib/places.js.
  for (const requestMethod of ['PUT', 'POST', 'PATCH', 'DELETE']) {
    event.addRoutes?.({ condition: { requestMethod }, source: 'network' })?.catch(() => {});
  }
  event.waitUntil(fetch('/', { cache: 'no-cache' }).then(keepShell));
});
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== location.origin) return;
  if (request.mode === 'navigate') {
    if (url.pathname === '/') event.respondWith(page(event));
  } else if (url.pathname.startsWith('/api/')) {
    const book = url.pathname.match(/^\/api\/books\/(\d+)(?:\/(pages|thumbs|cover)(?:\/\d+)?)?$/);
    if (book) event.respondWith(book[2] ? picture(request, url, book[2]) : detail(event, book[1]));
  } else {
    event.respondWith(caches.match(request, { cacheName: SHELL }).then((hit) => hit ?? fetch(request)));
  }
});

/** Ohne Netz soll niemand warten, bis das Gerät aufgibt. */
const quick = (request) => fetch(request, { signal: AbortSignal.timeout(2500) });

async function page(event) {
  const saved = await caches.match('/', { cacheName: SHELL });
  try {
    const response = await (saved ? quick('/') : fetch(event.request));
    if (response.ok) event.waitUntil(keepShell(response.clone()));
    // 502 und Ähnliches meldet der Proxy, wenn Yomibako selbst aus ist.
    return response.status >= 500 && saved ? saved : response;
  } catch (error) {
    if (saved) return saved;
    throw error;
  }
}

/** Hält immer eine Startseite mit genau den Dateien vor, die dazugehören. */
async function keepShell(response) {
  if (!response.ok || response.redirected) return;
  const html = await response.clone().text();
  const files = [...html.matchAll(/(?:href|src)="(\/[^"]+)"/g)].map((match) => match[1]);
  const cache = await caches.open(SHELL);
  const missing = [];
  for (const file of files) if (!file.startsWith('/assets/') || !(await cache.match(file))) missing.push(file);
  await cache.addAll(missing);
  await cache.put('/', response);
  for (const { url } of await cache.keys()) {
    const { pathname } = new URL(url);
    if (pathname !== '/' && !files.includes(pathname)) await cache.delete(url);
  }
}

async function picture(request, url, kind) {
  const saved = await caches.match(url.href, { ignoreVary: true });
  if (saved || kind === 'cover') return saved ?? fetch(request);
  // Vorschaubilder werden nicht mitgespeichert; die ganze Seite tut es auch.
  const original = url.href.replace('/thumbs/', '/pages/').replace('&small=true', '');
  const full = await caches.match(original, { ignoreVary: true });
  const small = full ? null : await caches.match(`${original}&small=true`, { ignoreVary: true });
  if (full || (small && kind === 'thumbs')) return full ?? small;
  if (!small) return fetch(request);
  // Gespeichert ist nur die kleine Fassung, gewünscht das Original.
  const response = await quick(request).catch(() => null);
  return response?.ok ? response : small;
}

async function detail(event, id) {
  const { request } = event;
  if (!(await caches.has(BOOK + id))) return fetch(request);
  const cache = await caches.open(BOOK + id);
  const path = `/api/books/${id}`;
  const saved = await cache.match(path);
  if (!saved) return fetch(request);
  let response = null;
  try {
    response = await quick(request);
  } catch {
    // keine Verbindung
  }
  if (!response || response.status >= 500) {
    const headers = new Headers(saved.headers);
    headers.set('X-Yomibako-Offline', '1');
    return new Response(saved.body, { headers });
  }
  // Mit ?list= stehen dort die Nachbarn aus der Leseliste statt aus der Serie.
  if (response.ok && !new URL(request.url).search) event.waitUntil(refresh(cache, path, saved.clone(), response.clone()));
  return response;
}

/** Einstellungen und Lesezeichen mitnehmen, solange die gespeicherten Seiten noch passen. */
async function refresh(cache, path, saved, response) {
  const [before, now] = [await saved.json(), await response.clone().json()];
  if (before.version === now.version) await cache.put(path, response);
}
