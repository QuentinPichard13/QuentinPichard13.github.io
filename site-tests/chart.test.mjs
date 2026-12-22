import assert from 'node:assert/strict';
import { test } from 'node:test';
import { groupEvents, selectView, ticks } from '../site/chart.js';

const day = (date, portfolio, benchmark) => ({ date, portfolio, benchmark });
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} is not ${expected}`);

const days = [
  day('2026-01-01', 99.9, 100), day('2026-11-30', 110, 108), day('2026-12-30', 120, 110),
  day('2027-01-04', 126, 111), day('2027-01-29', 132, 121),
];

test('since start is measured from 100, launch costs included', () => {
  const { base, points } = selectView(days, 'Since start', null);
  assert.equal(base.date, '2026-01-01');
  near(points[0].portfolio, -0.1);
  near(points.at(-1).portfolio, 32);
});

test('year to date starts at the last close of the previous year', () => {
  const { base, points } = selectView(days, 'YTD', null);
  assert.equal(base.date, '2026-12-30');
  near(points.at(-1).portfolio, 10);
  near(points.at(-1).benchmark, 10);
});

test('one month before 29 January is the last close on or before 29 December', () => {
  assert.equal(selectView(days, '1M', null).base.date, '2026-11-30');
});

test('a chosen day without a close uses the close before it', () => {
  const { base, points } = selectView(days, 'YTD', '2027-01-10');
  assert.equal(base.date, '2027-01-04');
  near(points[0].portfolio, 0);
});

test('axis values are round and stay inside the range', () => {
  assert.deepEqual(ticks(-3.2, 17), { values: [0, 5, 10, 15], digits: 0 });
  assert.equal(ticks(-0.11, 0.32).digits, 1);
});

test('a day with many purchases gets one label, a normal day one per trade', () => {
  const buy = (date, name) => ({ date, name, kind: 'buy' });
  const opening = ['A', 'B', 'C', 'D', 'E'].map(name => buy('2026-12-22', name));
  const groups = groupEvents([...opening, buy('2027-01-05', 'F'), { ...buy('2027-01-05', 'A'), kind: 'sell' }]);
  assert.deepEqual(groups.map(g => [g.name, g.kind, g.events.length]), [['5 purchases', 'buy', 5], ['F', 'buy', 1], ['A', 'sell', 1]]);
});
