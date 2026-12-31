import assert from 'node:assert/strict';
import { test } from 'node:test';
import { plan, readDrop } from './folder.js';

const files = (...paths) => paths.map((path) => ({ path, file: path }));

test('Archive behalten ihre Unterordner, Beiwerk wird übersprungen', () => {
  const { items, skipped } = plan(
    files('M/S/Band 10.cbz', 'M/S/Band 2.cbr', 'M/T/Band 1.cb7', 'M/S/cover.jpg', 'M/info.txt', 'M/.DS_Store', 'M/@eaDir/x.cbz', 'M/bild.png'),
    'Ziel',
  );
  assert.deepEqual(items.map((i) => i.name), ['M/S/Band 2.cbr', 'M/S/Band 10.cbz', 'M/T/Band 1.cb7']);
  assert.deepEqual(items[0].files[0], { file: 'M/S/Band 2.cbr', name: 'Band 2.cbr', folder: 'Ziel/M/S' });
  assert.equal(skipped, 5);
});

test('Ein Ordner mit Bildern ist ein Upload', () => {
  const { items, skipped } = plan(files('S/K1/10.jpg', 'S/K1/2.jpg', 'S/K1/ComicInfo.xml', 'S/K2/1.png', 'S/cover.jpg', 'lose.jpg'));
  assert.deepEqual(items.map((i) => [i.name, i.images]), [['S/K1', 2], ['S/K2', 1]]);
  assert.deepEqual(items[0].files.map((f) => f.name), ['ComicInfo.xml', '2.jpg', '10.jpg']);
  assert.equal(skipped, 2);
});

test('Abgelegte Ordner werden vollständig gelesen', async () => {
  const file = (name) => ({ name, isDirectory: false, file: (resolve) => resolve(`Inhalt ${name}`) });
  const folder = (name, children) => ({
    name,
    isDirectory: true,
    createReader() {
      const rest = [...children]; // wie im Browser: höchstens 100 je Aufruf, am Ende leer
      return { readEntries: (resolve) => resolve(rest.splice(0, 100)) };
    },
  });
  const pages = Array.from({ length: 250 }, (_, n) => file(`${n}.jpg`));
  const roots = [folder('Serie', [folder('Kapitel 1', pages), folder('leer', []), file('a.cbz')]), file('b.cbz')];
  let active = true;
  const transfer = {
    items: roots.map((entry) => ({
      kind: 'file',
      webkitGetAsEntry: () => (active ? entry : null),
      getAsFile: () => (active ? { name: entry.name } : null),
    })),
  };
  const reading = readDrop(transfer);
  active = false; // nach dem Ereignis gibt der Browser nichts mehr heraus
  const found = await reading;
  assert.equal(found.length, 252);
  assert.equal(found[249].path, 'Serie/Kapitel 1/249.jpg');
  assert.deepEqual(found[251], { file: { name: 'b.cbz' }, path: 'b.cbz' });
});
