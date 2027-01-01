// Zerlegt ausgewählte Ordner in Uploads: ein Eintrag je Archiv, einer je Bildordner.
export const ARCHIVE = /(\.part\d+)?\.(cbz|cbr|cb7|zip|rar|7z|pdf|r\d\d)$/i;
const IMAGE = /\.(jpe?g|png|webp|gif|avif)$/i;
const HIDDEN = /^([.@]|#recycle|__MACOSX$)/; // überspringt auch der Scanner

const parent = (path) => path.split('/').slice(0, -1).join('/');
const join = (...parts) => parts.filter(Boolean).join('/');
const order = new Intl.Collator('de', { numeric: true }).compare;

/** found: [{ file, path }] mit Pfaden relativ zum Zielordner base. */
export function plan(found, base = '') {
  const visible = found
    .filter(({ path }) => !path.split('/').some((part) => HIDDEN.test(part)))
    .sort((a, b) => order(a.path, b.path));
  const folders = new Set(); // Ordner, die selbst oder tiefer Bücher enthalten
  const mark = (folder) => {
    for (; folder && !folders.has(folder); folder = parent(folder)) folders.add(folder);
  };
  const entry = ({ file, path }) => ({ file, name: path.split('/').at(-1), folder: join(base, parent(path)) });

  const archives = visible.filter(({ path }) => ARCHIVE.test(path));
  archives.forEach(({ path }) => mark(parent(path)));
  const items = archives.map((f) => ({ name: f.path, files: [entry(f)] }));

  // Wie im Scanner: Bilder zählen nur in Ordnern, unter denen es keine Bücher gibt (cover.jpg).
  const images = Map.groupBy(visible.filter(({ path }) => IMAGE.test(path) && parent(path)), ({ path }) => parent(path));
  const depth = (folder) => folder.split('/').length;
  for (const folder of [...images.keys()].sort((a, b) => depth(b) - depth(a))) {
    if (folders.has(folder)) continue;
    mark(folder);
    const info = visible.filter(({ path }) => path === `${folder}/ComicInfo.xml`);
    items.push({ name: folder, images: images.get(folder).length, files: [...info, ...images.get(folder)].map(entry) });
  }
  items.sort((a, b) => order(a.name, b.name));
  const used = items.reduce((sum, item) => sum + item.files.length, 0);
  return { items, skipped: found.length - used };
}

/** Teilt Ausgewähltes in Ordner und deren Unterordner mit Büchern auf, zum An- und Abwählen. */
export function pick(found) {
  const roots = Map.groupBy(found, ({ path }) => path.split('/')[0]);
  const picks = [];
  for (const [name, files] of roots) {
    const counts = new Map();
    for (const { name: path, images } of plan(files).items) {
      const parts = path.split('/');
      const group = parts.length > (images ? 1 : 2) ? parts[1] : ''; // '' = direkt im Ordner
      counts.set(group, (counts.get(group) ?? 0) + 1);
    }
    const groups = [...counts].map(([group, count]) => ({ name: group, as: group, count, on: true })).sort((a, b) => order(a.name, b.name));
    if (groups.length) picks.push({ name, as: name, files, groups, keep: true });
  }
  return picks;
}

/** Die Dateien der angehakten Ordner unter ihren neuen Namen (as); ohne keep fällt der äußere Ordner weg. */
export function chosen(picks) {
  return picks.flatMap(({ as, files, groups, keep }) => {
    if (!groups.some((g) => g.on)) return [];
    const off = new Set(groups.filter((g) => !g.on).map((g) => g.name));
    const group = (path) => path.split('/').slice(1, -1)[0] ?? '';
    const strip = !keep && groups.some((g) => g.name);
    const names = new Map(groups.map((g) => [g.name, g.as]));
    return files
      .filter(({ path }) => !off.has(group(path)))
      .map(({ file, path }) => {
        const [, ...rest] = path.split('/');
        if (rest.length > 1) rest[0] = names.get(rest[0]) ?? rest[0];
        return { file, path: (strip ? rest : [as, ...rest]).join('/') };
      });
  });
}

/** Erster Pfad, auf dem durch das Zusammenlegen zwei Dateien landen würden. */
export function clash(found) {
  const seen = new Set();
  return plan(found).items.flatMap((i) => i.files).map((f) => ({ path: join(f.folder, f.name) }))
    .find((f) => seen.size === seen.add(f.path).size)?.path;
}

/** Liest abgelegte Dateien und Ordner samt Unterordnern. */
export async function readDrop(transfer) {
  // Die Einträge gibt es nur, solange das Ereignis läuft; deshalb zuerst alle holen.
  const roots = [...transfer.items]
    .filter((item) => item.kind === 'file')
    .map((item) => ({ entry: item.webkitGetAsEntry?.(), file: item.getAsFile() }));
  const found = [];
  async function walk(entry, path) {
    if (!entry.isDirectory) {
      return void found.push({ path, file: await new Promise((resolve, reject) => entry.file(resolve, reject)) });
    }
    const reader = entry.createReader();
    let batch; // liefert höchstens 100 Einträge auf einmal
    while ((batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject))).length) {
      for (const child of batch) await walk(child, `${path}/${child.name}`);
    }
  }
  for (const { entry, file } of roots) {
    if (entry?.isDirectory) await walk(entry, entry.name);
    else if (file) found.push({ file, path: file.name });
  }
  return found;
}
