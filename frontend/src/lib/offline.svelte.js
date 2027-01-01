import { locale, t, tr } from './i18n.svelte.js';
import { api, coverUrl, pageUrl } from './api.js';
import { loadDisplay } from './display.js';
import { forgetPlaces, pendingPlaces, placeSent } from './places.js';
import { app, owner } from './state.svelte.js';

const BOOK = 'yomibako-book-'; // so auch in public/sw.js
const META = '/offline/meta';

export const offline = $state({
  // Browser erlauben das nur über HTTPS (oder localhost).
  supported: window.isSecureContext && 'serviceWorker' in navigator && 'caches' in window,
  books: {}, // gespeicherte Bücher nach id
  jobs: {}, // laufende Downloads: Anteil von 0 bis 1
});
const controllers = {};

export async function loadSaved() {
  if (!offline.supported) return;
  const books = {};
  for (const name of await caches.keys()) {
    if (!name.startsWith(BOOK)) continue;
    const meta = await (await caches.open(name)).match(META);
    if (meta) books[name.slice(BOOK.length)] = await meta.json();
    else await caches.delete(name);
  }
  offline.books = books;
}

export const isSaved = (book) => offline.books[book.id]?.complete && offline.books[book.id].version === book.version;

export async function saveBook({ id }) {
  if (offline.jobs[id] !== undefined) return;
  offline.jobs[id] = 0;
  const { signal } = (controllers[id] = new AbortController());
  try {
    navigator.storage?.persist?.().catch(() => {}); // sonst räumt der Browser bei wenig Platz auf
    const book = await api.get(`/books/${id}`);
    if (book.offline) throw new Error(t('Der Server ist nicht erreichbar.'));
    // Eine ältere Fassung der Datei ganz ersetzen, einen abgebrochenen Download fortsetzen.
    if (offline.books[id] && offline.books[id].version !== book.version) await caches.delete(BOOK + id);
    const cache = await caches.open(BOOK + id);
    const meta = {
      id, version: book.version, title: book.title, series_title: book.series_title, series_id: book.series_id,
      page_count: book.page_count, size: 0, saved_at: Date.now(), complete: false,
    };
    const note = async () => {
      await cache.put(META, Response.json(meta));
      offline.books[id] = { ...meta };
    };
    await note();
    const { small } = loadDisplay(); // gespeichert wird in der Größe, in der hier gelesen wird
    const waiting = [coverUrl(id, book.version), ...book.dimensions.map((_, page) => pageUrl(book, page, small))];
    const total = waiting.length;
    let done = 0;
    const worker = async () => {
      for (let url; (url = waiting.shift()); ) {
        signal.throwIfAborted();
        let response = await cache.match(url);
        if (!response) {
          response = await fetch(url, { signal });
          if (response.status === 422) {
            done++; // einzelne kaputte Seite
            continue;
          }
          if (!response.ok) throw new Error(tr((await response.json().catch(() => null))?.detail) ?? t('Das Buch ließ sich nicht laden.'));
        }
        const blob = await response.blob();
        await cache.put(url, new Response(blob, { headers: { 'Content-Type': blob.type } }));
        meta.size += blob.size;
        offline.jobs[id] = ++done / total;
      }
    };
    const results = await Promise.allSettled([worker(), worker(), worker()].map((run) => run.catch((e) => {
      controllers[id].abort(e);
      throw e;
    })));
    const failed = results.find((r) => r.status === 'rejected');
    if (failed) throw signal.reason ?? failed.reason;
    await cache.put(`/api/books/${id}`, Response.json(book));
    meta.complete = true;
    await note();
  } catch (error) {
    if (error === 'removed') {
      await removeBooks([id]);
      return;
    }
    if (error?.name === 'QuotaExceededError') throw new Error(t('Auf diesem Gerät ist nicht genug Platz.'));
    if (error instanceof TypeError) throw new Error(t('Die Verbindung ist abgebrochen. Tippe noch einmal, um weiterzumachen.'));
    throw error;
  } finally {
    delete offline.jobs[id];
    delete controllers[id];
  }
}

export async function removeBooks(ids) {
  for (const id of ids) {
    if (controllers[id] && !controllers[id].signal.aborted) controllers[id].abort('removed'); // räumt selbst auf
    else await caches.delete(BOOK + id);
    delete offline.books[id];
  }
  forgetPlaces(ids);
}

/** Beim Abmelden: Der nächste an diesem Gerät soll nichts davon sehen. */
export async function clearDevice() {
  await sendPlaces();
  const ids = Object.keys(offline.books);
  await removeBooks(ids);
  forgetPlaces(ids, true);
}

/** Trägt nach, was ohne Verbindung gelesen wurde. Ein neuerer Stand auf dem Server bleibt. */
let sending = null;
export function sendPlaces() {
  sending ??= send().finally(() => (sending = null));
  return sending;
}

async function send() {
  for (const { id, page, at } of pendingPlaces(owner())) {
    try {
      await api.put(`/books/${id}/progress`, { page, age: Math.max(0, (Date.now() - at) / 1000) }, { signal: AbortSignal.timeout(10_000) });
      placeSent(id, at, !!offline.books[id]);
    } catch (error) {
      if (error.status === 404) placeSent(id, at); // Buch gibt es auf dem Server nicht mehr
      if (app.offline) return;
    }
  }
}

export const size = (bytes) => `${(bytes / 1e6).toLocaleString(locale(), { maximumFractionDigits: bytes < 1e7 ? 1 : 0 })} MB`;
