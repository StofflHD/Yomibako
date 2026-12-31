const LIMIT = 0.3; // höchstens so viel je Seite abschneiden
const TOLERANCE = 30; // Helligkeitsunterschied, der noch als Rand gilt (Papier, JPEG-Rauschen)

/**
 * Sucht einfarbige Ränder in Pixeldaten (RGBA). Liefert Anteile je Seite oder null.
 * Eine Linie zählt nur als Rand, wenn praktisch nichts darauf ist. Auch
 * Seitenzahlen bleiben deshalb stehen.
 */
export function findCrop(data, width, height) {
  const light = (x, y) => {
    const i = (y * width + x) * 4;
    return 0.3 * data[i] + 0.59 * data[i + 1] + 0.11 * data[i + 2];
  };
  function edge(lines, length, at) {
    let paper = 0;
    for (let i = 0; i < length; i++) paper += at(0, i) / length;
    const max = Math.floor(lines * LIMIT);
    for (let line = 0; line < max; line++) {
      let marks = 0;
      for (let i = 0; i < length; i++) if (Math.abs(at(line, i) - paper) > TOLERANCE) marks++;
      if (marks > length * 0.01) return line;
    }
    return max;
  }
  const top = edge(height, width, (line, i) => light(i, line));
  const bottom = edge(height, width, (line, i) => light(i, height - 1 - line));
  const left = edge(width, height, (line, i) => light(line, i));
  const right = edge(width, height, (line, i) => light(width - 1 - line, i));
  const [maxX, maxY] = [Math.floor(width * LIMIT), Math.floor(height * LIMIT)];
  // Fast leere Seiten, etwa Kapiteltrenner, nicht aufblasen.
  if ((top === maxY && bottom === maxY) || (left === maxX && right === maxX)) return null;
  const share = (lines, all) => Math.max(0, lines / all - 0.01); // etwas Luft lassen
  const box = { top: share(top, height), right: share(right, width), bottom: share(bottom, height), left: share(left, width) };
  return box.top + box.right + box.bottom + box.left > 0.015 ? box : null;
}

/** Beide Seiten einer Doppelseite gleich beschneiden, damit sie gleich groß bleiben. */
export function matchPair(first, second, rtl) {
  if (!first || !second) return [null, null];
  const [left, right] = rtl ? [second, first] : [first, second];
  const top = Math.min(left.top, right.top);
  const bottom = Math.min(left.bottom, right.bottom);
  const outer = Math.min(left.left, right.right);
  const inner = Math.min(left.right, right.left);
  const pair = [
    { ...left, top, bottom, left: outer, right: inner },
    { ...right, top, bottom, left: inner, right: outer },
  ];
  return rtl ? pair.reverse() : pair;
}

/** Lädt eine Seite und misst ihre Ränder; das Bild kommt danach aus dem Browser-Cache. */
export async function measure(url) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const { naturalWidth: width, naturalHeight: height } = image;
  const scale = Math.min(1, 400 / width, 600 / height);
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext('2d', { willReadFrequently: true });
  context.fillStyle = '#fff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  const box = findCrop(context.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height);
  return box && { ...box, width, height };
}
