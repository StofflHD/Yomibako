import { t, tr } from './i18n.svelte.js';
import { app } from './state.svelte.js';

// Lesezugriffe warten auf laufende Änderungen. So zeigt die Übersicht direkt
// nach dem Reader schon den neuen Fortschritt.
const writes = new Set();

async function read(path) {
  // Höchstens kurz: Eine hängende Verbindung soll nicht alles aufhalten.
  if (writes.size) await Promise.race([Promise.allSettled(writes), new Promise((done) => setTimeout(done, 3000))]);
  return request('GET', path);
}

function write(...args) {
  const promise = request(...args);
  writes.add(promise);
  const done = () => writes.delete(promise);
  promise.then(done, done);
  return promise;
}

// Lesen geht ohne Profil. Erst wenn es etwas zu merken gibt, legt der Server
// eins für diesen Browser an; gleichzeitige Änderungen teilen sich die Anfrage.
let profile = null;
function openProfile() {
  profile ??= fetch('/api/profile', { method: 'POST', headers: { 'X-Yomibako': '1' } }).finally(() => (profile = null));
  return profile;
}

async function request(method, path, body, options = {}, retry = true) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { 'X-Yomibako': '1', ...(body && !(body instanceof Blob) && { 'Content-Type': 'application/json' }) },
      body: body instanceof Blob ? body : body && JSON.stringify(body),
      ...options,
    });
  } catch {
    return unreachable();
  }
  // So antwortet der Reverse Proxy, wenn Yomibako selbst aus ist.
  const json = response.headers.get('content-type')?.includes('json');
  if (response.status >= 502 && response.status <= 504 && !json) return unreachable();
  // Diese Antwort stammt aus dem Speicher des Geräts (public/sw.js).
  const stored = response.headers.has('X-Yomibako-Offline');
  app.offline = stored;
  if (response.status === 401 && path !== '/login') {
    if (/^\/(admin|me|logout)/.test(path) || response.headers.has('X-Yomibako-Login')) {
      await loadUser().catch(() => {}); // Anmeldung abgelaufen oder neuerdings nötig
    } else if (retry) {
      await openProfile().catch(() => {});
      return request(method, path, body, options, false);
    }
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const error = new Error(typeof detail === 'string' ? tr(detail) : t('Das hat nicht geklappt.'));
    throw Object.assign(error, { status: response.status });
  }
  return stored ? { ...data, offline: true } : data;
}

function unreachable() {
  app.offline = true;
  throw new Error(t('Der Server ist nicht erreichbar.'));
}

const USER = 'yomibako-user';

export async function loadUser() {
  // Im VPN antwortet ein ferner Server manchmal gar nicht, statt abzulehnen.
  app.user = await request('GET', '/me', undefined, { signal: AbortSignal.timeout(4000) }); // nicht auf Änderungen warten: eine davon ruft das hier auf
  localStorage.setItem(USER, JSON.stringify(app.user));
  return app.user;
}

/** Wer zuletzt hier war, für den Start ohne Verbindung. */
export function rememberedUser() {
  try {
    return JSON.parse(localStorage.getItem(USER));
  } catch {
    return null;
  }
}

/** Fragt neu ab, was sich dieser Browser ohne Anmeldung gemerkt hat. */
export async function refreshBrowser() {
  const { id, browser } = await read('/me');
  if (id === app.user.id) app.user.browser = browser;
}

export const api = {
  get: read,
  post: (path, body) => write('POST', path, body),
  put: (path, body, options) => write('PUT', path, body, options),
  upload: (path, file) => write('PUT', path, file),
  patch: (path, body) => write('PATCH', path, body),
  delete: (path) => write('DELETE', path),
};

export const coverUrl = (id, version) => `/api/books/${id}/cover?v=${version}`;
export const seriesCoverUrl = (id, art) => `/api/series/${id}/cover?v=${art}`;
export const pageUrl = (book, page, small) => `/api/books/${book.id}/pages/${page}?v=${book.version}${small ? '&small=true' : ''}`;
