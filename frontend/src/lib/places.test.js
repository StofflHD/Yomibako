import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { forgetPlaces, getPlace, notePlace, pendingPlaces, placeSent } from './places.js';

beforeEach(() => {
  const data = {};
  globalThis.localStorage = { getItem: (k) => data[k] ?? null, setItem: (k, v) => (data[k] = v) };
});

test('ein Stand bleibt offen, bis der Server genau ihn hat', () => {
  const first = notePlace(7, 3, 1, 1000);
  notePlace(7, 4, 1, 2000);
  placeSent(7, first);
  assert.deepEqual(pendingPlaces(1), [{ id: 7, page: 4, at: 2000, owner: 1, pending: true }]);
  placeSent(7, 2000, true);
  assert.deepEqual(pendingPlaces(1), []);
  assert.equal(getPlace(7, 1), 4);
  placeSent(7, 2000);
  assert.equal(getPlace(7, 1), undefined);
});

test('Stände gehören zum jeweiligen Konto', () => {
  notePlace(7, 3, 1);
  assert.equal(getPlace(7, 'guest'), undefined);
  assert.deepEqual(pendingPlaces('guest'), []);
  forgetPlaces([7]);
  assert.equal(getPlace(7, 1), 3);
  forgetPlaces([7], true);
  assert.equal(getPlace(7, 1), undefined);
});

test('kaputter Speicher stört nicht', () => {
  localStorage.setItem('yomibako-places', '{');
  assert.equal(getPlace(1, 1), undefined);
});
