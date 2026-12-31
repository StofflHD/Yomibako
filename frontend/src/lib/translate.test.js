import assert from 'node:assert/strict';
import { globSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import en from './en.json' with { type: 'json' };
import server from './en-server.json' with { type: 'json' };
import { translate, translateMessage } from './translate.js';

const slots = (text) => [...new Set(text.match(/\{\d\}/g))].sort();

test('jeder Text der Oberfläche ist übersetzt, keiner überflüssig', () => {
  const used = new Set();
  for (const file of globSync('src/**/*.{svelte,js}')) {
    if (file.endsWith('.test.js')) continue;
    for (const [, quote, text] of readFileSync(file, 'utf8').matchAll(/(?<![\w.])t\((['"])(.*?)\1[,)]/g)) used.add(text);
  }
  assert.deepEqual([...used].filter((text) => !(text in en)), []);
  assert.deepEqual(Object.keys(en).filter((text) => !used.has(text)), []);
});

test('Platzhalter stimmen überein', () => {
  for (const [german, english] of [...Object.entries(en), ...Object.entries(server)]) assert.deepEqual(slots(german), slots(english), german);
});

test('setzt Werte ein, ohne sie selbst zu deuten', () => {
  assert.equal(translate('de', 'Seite {0} von {1}', [1, 9]), 'Seite 1 von 9');
  assert.equal(translate('en', 'Seite {0} von {1}', [1, 9]), 'Page 1 of 9');
  assert.equal(translate('en', '{0} entfernt {1}', ['{1} $&', 'x']), '{1} $& entfernt x');
});

test('übersetzt Meldungen des Servers samt Inhalt', () => {
  assert.equal(translateMessage('de', 'Bitte anmelden.'), 'Bitte anmelden.');
  assert.equal(translateMessage('en', 'Dieses Buch kann nicht geöffnet werden. Keine Bilder gefunden.'), 'This book cannot be opened. No images found.');
  assert.equal(translateMessage('en', '„a$&b“ gibt es nicht mehr.'), '“a$&b” no longer exists.');
  assert.equal(translateMessage('en', 'Diese Seite ist leer.\nBitte anmelden.'), 'This page is empty.\nPlease sign in.');
  for (const same of ['toString', 'Drama', '', null, undefined]) assert.equal(translateMessage('en', same), same);
});
