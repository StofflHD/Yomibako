import assert from 'node:assert/strict';
import test from 'node:test';
import { buildSpreads, sectionStart, spreadOf } from './spreads.js';

const tall = [60, 90];
const wide = [120, 90];

test('Einzelseiten', () => {
  assert.deepEqual(buildSpreads([tall, tall], 'single'), [[0], [1]]);
});

test('Cover steht allein, danach Paare', () => {
  assert.deepEqual(buildSpreads([tall, tall, tall, tall], 'double'), [[0], [1, 2], [3]]);
});

test('Querformat steht allein', () => {
  assert.deepEqual(buildSpreads([tall, tall, wide, tall, tall], 'double'), [[0], [1], [2], [3, 4]]);
});

test('findet die Ansicht zu einer Seite', () => {
  const spreads = [[0], [1, 2], [3]];
  assert.equal(spreadOf(spreads, 2), 1);
  assert.equal(spreadOf(spreads, 99), 0);
});

test('Versetzen wirkt bis zur nächsten Querformat-Seite', () => {
  const pages = [tall, tall, tall, tall, tall, wide, tall, tall];
  assert.deepEqual(buildSpreads(pages, 'double'), [[0], [1, 2], [3, 4], [5], [6, 7]]);
  assert.deepEqual(buildSpreads(pages, 'double', [1]), [[0], [1], [2, 3], [4], [5], [6, 7]]);
  assert.deepEqual([0, 1, 4, 5, 7].map((p) => sectionStart(pages, p)), [1, 1, 1, 6, 6]);
  assert.equal(sectionStart([tall, wide], 1), null);
  assert.equal(sectionStart([tall], 0), null);
});
