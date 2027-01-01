import assert from 'node:assert/strict';
import { test } from 'node:test';
import { chosen, clash, pick, plan, readDrop } from './folder.js';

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

test('Mehrere Ordner und einzelne Unterordner auswählen', () => {
  const picks = pick(files('M/A/1.cbz', 'M/A/2.cbz', 'M/B/K1/1.jpg', 'M/lose.cbz', 'M/info.txt', 'M/leer/x.txt', 'K/1.jpg', 'K/2.jpg', 'nix/a.txt'));
  assert.deepEqual(picks.map((p) => [p.name, p.groups.map((g) => [g.name, g.count])]), [['M', [['', 1], ['A', 2], ['B', 1]]], ['K', [['', 1]]]]);
  const paths = () => plan(chosen(picks)).items.map((i) => i.name);
  assert.deepEqual(paths(), ['K', 'M/A/1.cbz', 'M/A/2.cbz', 'M/B/K1', 'M/lose.cbz']);
  const [m, k] = picks;
  m.groups[0].on = m.groups[2].on = false;
  assert.deepEqual(paths(), ['K', 'M/A/1.cbz', 'M/A/2.cbz']);
  m.keep = k.keep = false; // K ist selbst das Buch und behält seinen Namen
  assert.deepEqual(paths(), ['A/1.cbz', 'A/2.cbz', 'K']);
  m.groups[1].on = false;
  assert.deepEqual(paths(), ['K']);
});

test('Ordner vor dem Hochladen umbenennen', () => {
  const picks = pick(files('M/A/K1/1.jpg', 'M/B/1.cbz', 'M/A.cbz', 'K/1.jpg'));
  const paths = () => plan(chosen(picks)).items.map((i) => i.name);
  const [m, k] = picks;
  m.as = 'Manga';
  m.groups.find((g) => g.name === 'A').as = 'Serie A';
  k.as = 'Band 1';
  assert.deepEqual(paths(), ['Band 1', 'Manga/A.cbz', 'Manga/B/1.cbz', 'Manga/Serie A/K1']);
  m.keep = false;
  assert.deepEqual(paths(), ['A.cbz', 'B/1.cbz', 'Band 1', 'Serie A/K1']);
  assert.equal(clash(chosen(picks)), undefined);
  const twins = pick(files('X/1.cbz', 'Y/1.cbz'));
  twins[1].as = 'X';
  assert.equal(clash(chosen(twins)), 'X/1.cbz');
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
