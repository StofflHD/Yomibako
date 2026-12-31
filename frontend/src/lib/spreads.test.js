import assert from 'node:assert/strict';
import test from 'node:test';
import { buildSpreads, spreadOf } from './spreads.js';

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
