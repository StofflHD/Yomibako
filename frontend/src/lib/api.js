import { app } from './state.svelte.js';

// Lesezugriffe warten auf laufende Änderungen. So zeigt die Übersicht direkt
// nach dem Reader schon den neuen Fortschritt.
const writes = new Set();

async function read(path) {
  await Promise.allSettled(writes);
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
      headers: { 'X-Yomibako': '1', ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body),
      ...options,
    });
  } catch {
    throw new Error('Der Server ist nicht erreichbar.');
  }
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
    throw new Error(typeof detail === 'string' ? detail : 'Das hat nicht geklappt.');
  }
  return data;
}

export async function loadUser() {
  app.user = await request('GET', '/me'); // nicht auf Änderungen warten: eine davon ruft das hier auf
  return app.user;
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
  patch: (path, body) => write('PATCH', path, body),
  delete: (path) => write('DELETE', path),
};

export const coverUrl = (id, version) => `/api/books/${id}/cover?v=${version}`;
export const pageUrl = (book, page) => `/api/books/${book.id}/pages/${page}?v=${book.version}`;
