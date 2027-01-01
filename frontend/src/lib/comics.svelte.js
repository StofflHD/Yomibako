// Ordnet Comics über eine Quelle zu: erst die Reihe, dann Heft für Heft.
import { api } from './api.js';

const BASE = '/admin/comics';
export const NAMES = { gcd: 'Grand Comics Database', comicvine: 'Comic Vine' };

// Gilt, bis die Seite neu geladen wird. Die Sprache betrifft nur die Ausgaben bei der GCD.
export const choice = $state({ source: '', language: document.documentElement.lang });
const base = () => `${BASE}/${choice.source}`;

export const cover = (name) => `/api${base()}/covers/${name}`;
export const search = (series, q) => api.get(`${base()}/${series}/search?q=${encodeURIComponent(q)}&language=${choice.language}`);
export const issuesOf = (series, volume) => api.get(`${base()}/${series}/volumes/${volume}`);
export const fits = (pair) => api.get(`${base()}/compare/${pair.book_id}/${pair.issue_id}`).then((r) => r.matches);
export const skip = (series) => api.post(`${BASE}/${series}/skip`);
export const unmatch = (series) => api.delete(`${BASE}/${series}`);

/** Übernimmt die Angaben zu den Heften und danach die der Reihe. Schon übernommene kosten nichts. */
export async function take(series, volume, pairs, progress = () => {}) {
  const left = pairs.filter((pair) => !pair.done);
  for (const [n, { book_id, issue_id }] of left.entries()) {
    progress(n + 1, left.length);
    await api.put(`${base()}/books/${book_id}`, { issue_id });
  }
  await api.put(`${base()}/${series}`, { volume_id: volume });
}

/** Ohne Rückfrage, aber nur wo Name, Nummer und Cover passen. null: nichts Sicheres gefunden. */
export async function matchAlone(series) {
  const { volume_id } = await api.get(`${base()}/${series}/guess?language=${choice.language}`);
  if (!volume_id) return null;
  const { pairs } = await issuesOf(series, volume_id);
  const sure = [];
  for (const pair of pairs) if (pair.done || (pair.issue_id && (await fits(pair)))) sure.push(pair);
  if (!sure.length) return null;
  await take(series, volume_id, sure);
  return { matched: sure.length, total: pairs.length };
}
