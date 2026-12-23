import assert from 'node:assert/strict';
import { test } from 'node:test';
import { beta, drawdown, monthlyReturns, volatility } from '../site/stats.js';

const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} is not ${expected}`);

test('volatility is the sample deviation of daily returns, over 252 days', () => {
  // Returns of +10% and -10%: deviation 0.1 x sqrt(2).
  near(volatility([100, 110, 99]), 10 * Math.sqrt(2) * Math.sqrt(252));
  assert.equal(volatility([100, 100, 100]), 0);
});

test('beta of a portfolio that moves twice as much as the market', () => {
  near(beta([100, 120, 96], [100, 110, 99]), 2);
  near(beta([100, 110, 99], [100, 110, 99]), 1);
});

test('drawdown keeps the worst fall and its own high', () => {
  const { depth, from, to } = drawdown([100, 120, 108, 130, 91, 140, 133]);
  near(depth, -30);
  assert.deepEqual([from, to], [3, 4]);
  assert.equal(drawdown([100, 101]).depth, 0);
});

test('months are measured from the last close of the month before', () => {
  const day = (date, portfolio, benchmark) => ({ date, portfolio, benchmark });
  const [first, second] = monthlyReturns([day('2026-09-14', 99, 100), day('2026-09-30', 110, 105), day('2026-10-02', 121, 105)]);
  assert.equal(first.name, 'September 2026');
  near(first.portfolio, 10);
  near(second.portfolio, 10);
  assert.equal(second.end, '2026-10-02');
});
