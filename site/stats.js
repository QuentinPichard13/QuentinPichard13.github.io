import { change } from './dom.js';

const TRADING_DAYS = 252;
const mean = values => values.reduce((sum, v) => sum + v, 0) / values.length;
const returns = series => series.slice(1).map((value, i) => value / series[i] - 1);

/** Sample covariance; with twice the same series, its variance. */
function covariance(a, b) {
  const meanA = mean(a), meanB = mean(b);
  return a.reduce((sum, value, i) => sum + (value - meanA) * (b[i] - meanB), 0) / (a.length - 1);
}

/** Standard deviation of daily returns, over a year, in %. */
export function volatility(series) {
  const daily = returns(series);
  return Math.sqrt(covariance(daily, daily) * TRADING_DAYS) * 100;
}

export function beta(series, benchmark) {
  const market = returns(benchmark);
  return covariance(returns(series), market) / covariance(market, market);
}

/** Largest fall from a high, in %, with the positions of the high and of the low. */
export function drawdown(series) {
  let high = 0, worst = { depth: 0, from: 0, to: 0 };
  series.forEach((value, i) => {
    if (value > series[high]) high = i;
    const depth = change(value, series[high]);
    if (depth < worst.depth) worst = { depth, from: high, to: i };
  });
  return worst;
}

/** Return of each month, the first one from 100 so that the launch costs are counted. */
export function monthlyReturns(days) {
  const months = new Map();
  for (const day of days) months.set(day.date.slice(0, 7), day);
  let previous = { portfolio: 100, benchmark: 100 };
  return [...months].map(([month, end]) => {
    const result = {
      name: new Date(`${month}-01`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' }),
      end: end.date,
      portfolio: change(end.portfolio, previous.portfolio),
      benchmark: change(end.benchmark, previous.benchmark),
    };
    previous = end;
    return result;
  });
}
