import assert from 'node:assert/strict';
import { test } from 'node:test';
import { findCrop, matchPair } from './crop.js';

/** Einfarbige Seite mit Rechtecken [x, y, breite, höhe, helligkeit]. */
function page(width, height, paper, ...boxes) {
  const data = new Uint8ClampedArray(width * height * 4);
  const set = (x, y, v) => data.fill(v, (y * width + x) * 4, (y * width + x) * 4 + 3);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) set(x, y, paper + ((x * 7 + y * 3) % 9));
  for (const [bx, by, w, h, v] of boxes) for (let y = by; y < by + h; y++) for (let x = bx; x < bx + w; x++) set(x, y, v);
  return findCrop(data, width, height);
}
const near = (box, expected) => Object.keys(expected).forEach((k) => assert.ok(Math.abs(box[k] - expected[k]) < 0.001, `${k}: ${box[k]}`));

test('findet weiße und schwarze Ränder mit etwas Luft', () => {
  near(page(200, 300, 240, [20, 30, 160, 210, 60]), { top: 0.09, bottom: 0.19, left: 0.09, right: 0.09 });
  near(page(200, 300, 5, [40, 0, 150, 300, 200]), { top: 0, bottom: 0, left: 0.19, right: 0.04 });
});

test('schneidet nie Inhalt ab', () => {
  // Die Seitenzahl unten ist nur 5 Pixel breit.
  near(page(200, 300, 240, [20, 30, 160, 210, 60], [98, 285, 5, 6, 0]), { bottom: 0.02 });
  assert.equal(page(200, 300, 240, [0, 0, 200, 300, 60]), null);
});

test('lässt fast leere Seiten in Ruhe', () => {
  assert.equal(page(200, 300, 240), null);
  assert.equal(page(200, 300, 240, [95, 140, 10, 10, 0]), null);
});

test('Doppelseiten bleiben gleich groß', () => {
  const right = { top: 0.1, bottom: 0.2, left: 0.03, right: 0.08 };
  const left = { top: 0.05, bottom: 0.25, left: 0.1, right: 0.02 };
  assert.deepEqual(matchPair(right, left, true), [
    { top: 0.05, bottom: 0.2, left: 0.02, right: 0.08 },
    { top: 0.05, bottom: 0.2, left: 0.08, right: 0.02 },
  ]);
  assert.deepEqual(matchPair(right, null, true), [null, null]);
});
