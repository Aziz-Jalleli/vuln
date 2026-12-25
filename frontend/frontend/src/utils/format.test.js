import test from 'node:test';
import assert from 'node:assert/strict';
import { fmtDate, shortId, toneOf } from './format.js';

test('shortId limits long identifiers to eight characters', () => {
  assert.equal(shortId('1234567890abcdef'), '12345678');
});

test('shortId converts identifiers to strings and handles missing values', () => {
  assert.equal(shortId(123456789), '12345678');
  assert.equal(shortId(null), '');
  assert.equal(shortId(undefined), '');
});

test('toneOf maps common vulnerability priorities to badge tones', () => {
  assert.equal(toneOf('Critical'), 'danger');
  assert.equal(toneOf('Severe issue'), 'danger');
  assert.equal(toneOf('High'), 'warn');
  assert.equal(toneOf('Moderate'), 'info');
  assert.equal(toneOf('Low'), 'ok');
});

test('toneOf uses neutral for unknown or empty labels', () => {
  assert.equal(toneOf('unclassified'), 'neutral');
  assert.equal(toneOf(''), 'neutral');
  assert.equal(toneOf(null), 'neutral');
});

test('fmtDate shows a dash for an absent date', () => {
  assert.equal(fmtDate(null), '–');
  assert.equal(fmtDate(''), '–');
});

test('fmtDate formats a valid date using the browser locale format', () => {
  const input = '2026-12-24T12:30:00Z';
  const expected = new Date(input).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  assert.equal(fmtDate(input), expected);
});
