// Ordnet Comics über Comic Vine zu: erst die Reihe, dann Heft für Heft.
import { api } from './api.js';

const BASE = '/admin/comicvine';

export const cover = (name) => `/api${BASE}/covers/${name}`;
export const fits = (pair) => api.get(`${BASE}/compare/${pair.book_id}/${pair.issue_id}`).then((r) => r.matches);

/** Übernimmt die Angaben zu den Heften und danach die der Reihe. */
export async function take(series, volume, pairs, progress = () => {}) {
  for (const [n, { book_id, issue_id }] of pairs.entries()) {
    progress(n + 1, pairs.length);
    await api.put(`${BASE}/books/${book_id}`, { issue_id });
  }
  await api.put(`${BASE}/${series}`, { volume_id: volume });
}

/** Ohne Rückfrage, aber nur wo Name, Nummer und Cover passen. null: nichts Sicheres gefunden. */
export async function matchAlone(series) {
  const { volume_id } = await api.get(`${BASE}/${series}/guess`);
  if (!volume_id) return null;
  const { pairs } = await api.get(`${BASE}/${series}/volumes/${volume_id}`);
  const sure = [];
  for (const pair of pairs) if (pair.issue_id && (await fits(pair))) sure.push(pair);
  if (!sure.length) return null;
  await take(series, volume_id, sure);
  return { matched: sure.length, total: pairs.length };
}
