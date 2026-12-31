import assert from 'node:assert/strict';
import { test } from 'node:test';
import { byLine } from './lines.js';

test('übersetzt Zeilen und behält Absätze und Listen', async () => {
  const asked = [];
  const shout = async (lines) => (asked.push(...lines), lines.map((line) => ` ${line.toUpperCase()} `));
  assert.equal(await byLine('One.\n\n- two\n* three\n---', shout), 'ONE.\n\n- TWO\n* THREE\n---');
  assert.deepEqual(asked, ['One.', 'two', 'three']);
  assert.equal(await byLine('漫画\n1', () => assert.fail('nichts zu tun')), '漫画\n1');
});
