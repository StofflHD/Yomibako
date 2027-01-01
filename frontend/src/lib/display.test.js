import assert from 'node:assert/strict';
import { test } from 'node:test';
import { loadDisplay, NORMAL, saveDisplay } from './display.js';

test('merkt sich gültige Werte und ignoriert kaputte', () => {
  let stored = null;
  globalThis.localStorage = { getItem: () => stored, setItem: (_, value) => (stored = value) };
  assert.deepEqual(loadDisplay(), NORMAL);
  saveDisplay({ brightness: 45, sepia: true, small: true });
  assert.deepEqual(loadDisplay(), { brightness: 45, sepia: true, small: true });
  // Sonst bliebe der Reader schwarz.
  for (stored of ['{', '{"brightness":0}', '{"brightness":"x","sepia":1}', 'null']) assert.deepEqual(loadDisplay(), NORMAL);
});
