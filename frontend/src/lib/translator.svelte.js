// Übersetzt Beschreibungen von AniList und Comic Vine ins Deutsche. Das macht der Browser des
// Admins einmal; der Server merkt sich das Ergebnis für alle.
import { api } from './api.js';
import { language, tr } from './i18n.svelte.js';
import { byLine } from './lines.js';

export const translator = $state({ left: 0, error: '' });

let worker = null;
let idle;
let number = 0;
const waiting = new Map();
const known = new Map(); // aus der Trefferliste, für gleich danach

function stop(message) {
  worker?.terminate();
  worker = null;
  for (const { reject } of waiting.values()) reject(new Error(message));
  waiting.clear();
}

function ask(texts) {
  clearTimeout(idle);
  if (!worker) {
    worker = new Worker(new URL('./translator.worker.js', import.meta.url));
    worker.onerror = () => stop('');
    worker.onmessage = ({ data }) => {
      const { resolve, reject } = waiting.get(data.id);
      waiting.delete(data.id);
      if (data.texts) resolve(data.texts);
      else reject(new Error(data.error));
      // Das Modell belegt viel Speicher; nach getaner Arbeit wieder freigeben.
      if (!waiting.size) idle = setTimeout(stop, 60_000);
    };
  }
  const id = ++number;
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    worker.postMessage({ id, texts });
  });
}

export async function toGerman(text) {
  if (!known.has(text)) known.set(text, await byLine(text, ask));
  return known.get(text);
}

let running = null;
/** Übersetzt alles, was noch fehlt. Löst sich auf, wenn nichts mehr übrig ist. */
export function translateMissing() {
  if (language() !== 'de') return Promise.resolve();
  // Kommt währenddessen etwas dazu, folgt danach noch ein Durchgang.
  const next = (running ?? Promise.resolve()).then(run);
  const own = next.finally(() => {
    if (running === own) running = null;
  });
  running = own;
  return own;
}

async function run() {
  try {
    const open = await api.get('/admin/metadata/untranslated');
    translator.error = '';
    translator.left = open.length;
    for (const { series_id, source, summary } of open) {
      const text = await toGerman(summary);
      await api.put(`/admin/metadata/${series_id}/translation`, { source, text });
      translator.left -= 1;
    }
  } catch (error) {
    translator.error = tr(error.message) || 'unbekannt';
  }
  translator.left = 0;
}
