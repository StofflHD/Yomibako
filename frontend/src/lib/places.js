// Lesestände, die der Server noch nicht bestätigt hat, etwa weil die Seite beim
// Speichern geschlossen wurde oder die Verbindung fehlt. Bei offline gespeicherten
// Büchern bleiben sie danach liegen, damit es auch dort richtig weitergeht.
const KEY = 'yomibako-places';

const read = () => {
  try {
    return JSON.parse(localStorage.getItem(KEY)) ?? {};
  } catch {
    return {};
  }
};
const write = (places) => localStorage.setItem(KEY, JSON.stringify(places));

export const getPlace = (id, owner) => {
  const place = read()[id];
  return place?.owner === owner ? place.page : undefined;
};

/** Merkt sich die Seite, bevor sie an den Server geht. Liefert den Zeitpunkt. */
export function notePlace(id, page, owner, at = Date.now()) {
  write({ ...read(), [id]: { page, at, owner, pending: true } });
  return at;
}

/** Der Server hat den Stand von diesem Zeitpunkt; keep bei offline gespeicherten Büchern. */
export function placeSent(id, at, keep = false) {
  const places = read();
  if (places[id]?.at !== at) return; // inzwischen weitergelesen
  if (keep) places[id].pending = false;
  else delete places[id];
  write(places);
}

export const pendingPlaces = (owner) =>
  Object.entries(read())
    .filter(([, place]) => place.pending && place.owner === owner)
    .map(([id, place]) => ({ id: Number(id), ...place }));

/** Noch nicht übertragene Stände bleiben, außer mit all. */
export function forgetPlaces(ids, all = false) {
  const places = read();
  for (const id of ids) if (all || !places[id]?.pending) delete places[id];
  write(places);
}
