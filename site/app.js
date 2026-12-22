import { createChart } from './chart.js';
import { change, el, formatDate, percent, points } from './dom.js';
import { parse, plain, render } from './markdown.js';

const TARGET_STOCKS = 20;
const NOT_STOCKS = ['MSCI World ETF', 'Cash'];
const byId = id => document.getElementById(id);
const countries = new Intl.DisplayNames(['en'], { type: 'region' });

async function load(path) {
  // "no-cache" revalidates, so visitors get the new close as soon as it is out.
  const response = await fetch(path, { cache: 'no-cache' });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

function showSummary(days, stocks) {
  const last = days.at(-1);
  const total = change(last.portfolio, 100), benchmark = change(last.benchmark, 100);
  const nav = (last.portfolio * 1000).toLocaleString('en-US', { maximumFractionDigits: 0 });
  byId('kpis').append(...[
    ['Portfolio value (CHF)', nav],
    ['Since start', percent(total)],
    ['vs MSCI World', points(total - benchmark)],
    ['Single stocks', `${stocks.length} of ~${TARGET_STOCKS}`],
  ].map(([label, value]) => el('div', {}, el('dt', { textContent: label }), el('dd', { textContent: value }))));
  byId('asof').textContent = `At the close of ${formatDate(last.date)}. Start date: ${formatDate(days[0].date)}.`;
}

function showMonths(days) {
  const months = new Map();
  for (const day of days) months.set(day.date.slice(0, 7), day);
  let previous = { portfolio: 100, benchmark: 100 };
  const rows = [...months].map(([month, end]) => {
    const portfolio = change(end.portfolio, previous.portfolio), benchmark = change(end.benchmark, previous.benchmark);
    previous = end;
    const name = new Date(`${month}-01`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' });
    return el('tr', {}, el('td', { textContent: name }),
      ...[percent(portfolio), percent(benchmark), points(portfolio - benchmark)].map(text => el('td', { class: 'n', textContent: text })));
  });
  rows.at(-1).firstChild.textContent += ' (to date)';
  byId('monthly').tBodies[0].append(...rows.reverse());
}

const profit = value => el('span', { class: value < 0 ? 'down' : 'up', textContent: percent(value) });

function bars(entries, isStock) {
  const largest = Math.max(...entries.map(([, bps]) => bps));
  return entries.map(([name, bps]) => {
    const bar = el('i', { class: isStock(name) ? '' : 'rest' });
    bar.style.width = `${Math.max(0, bps) / largest * 100}%`;
    return el('div', {}, el('span', { textContent: name }), el('span', {}, bar), el('b', { textContent: `${(bps / 100).toFixed(1)}%` }));
  });
}

function showHoldings(holdings) {
  const isStock = name => !NOT_STOCKS.includes(name);
  const order = (a, b) => b[1] - a[1];
  const sorted = holdings.toSorted((a, b) => b.bps - a.bps);
  const rows = bars(sorted.map(h => [h.name, h.bps]), isStock);
  rows.forEach((row, i) => row.append(el('b', {}, sorted[i].return_pct === undefined ? '' : profit(sorted[i].return_pct))));
  byId('alloc').append(el('div', { class: 'head' }, ...['', '', 'Weight', 'Profit'].map(textContent => el('span', { textContent }))), ...rows);

  // The ETF stays one block: its own currency, USD, is only the one it trades in.
  const group = key => {
    const totals = new Map();
    for (const h of holdings) {
      const name = isStock(h.name) ? key(h) : h.name;
      totals.set(name, (totals.get(name) ?? 0) + h.bps);
    }
    return [...totals].sort(order);
  };
  for (const [title, key] of [['Sector', h => h.sector], ['Country', h => countries.of(h.country)], ['Currency', h => h.currency]])
    byId('exposure').append(el('div', {}, el('h3', { textContent: title }), el('div', { class: 'bars' }, ...bars(group(key), isStock))));
}

function showTrades(launch, trades) {
  const table = byId('tradelog');
  const labels = [...table.tHead.rows[0].cells].map(cell => cell.textContent);
  const opening = { ...launch, side: 'BUY', name: 'MSCI World ETF', note: `Opening purchase, at the close of ${formatDate(launch.price_date)}` };
  table.tBodies[0].append(...[opening, ...trades].reverse().map(trade => {
    const buy = trade.side === 'BUY';
    const cells = [
      formatDate(trade.date),
      el('span', {}, el('span', { class: `tag ${buy ? 'buy' : 'sell'}`, textContent: buy ? 'Buy' : 'Sell' })),
      trade.name, String(trade.bps), `${trade.currency} ${trade.price.toFixed(2)}`, trade.costs_chf.toFixed(2),
      profit(trade.return_pct),
      trade.note,
    ];
    return el('tr', {}, ...cells.map((content, i) =>
      el('td', { class: i >= 3 && i <= 6 ? 'n' : '', data: { label: labels[i] } }, content)));
  }));
}

async function loadCase(ticker) {
  const response = await fetch(`content/cases/${encodeURIComponent(ticker)}.md`, { cache: 'no-cache' });
  return response.ok ? parse(await response.text()) : [];
}

function mailTo(subject, body = '') {
  // Put together here so that address harvesters do not find it in the page.
  const address = ['quentinpichard', 'hotmail.com'].join('@');
  return `mailto:${address}?subject=${encodeURIComponent(subject)}${body && `&body=${encodeURIComponent(body)}`}`;
}

function caseCard(ticker, name, own, held, blocks) {
  const start = own[0], state = held ? 'Open' : `Closed ${formatDate(own.at(-1).date)}`;
  const request = el('a', {
    class: 'button',
    textContent: 'Request the full case and DCF model',
    href: mailTo(`Full investment case and DCF model: ${name}`,
      `Hello Quentin,\r\n\r\nCould you please send me your full investment case and DCF model for ${name}?\r\n\r\nName:\r\nCompany:\r\n\r\nThank you`),
  });
  const card = el('article', { class: 'card' },
    el('h3', { textContent: name }),
    el('p', { class: 'when' }, `Bought ${formatDate(start.date)} · ${start.bps} bps · ${state} · `, profit((held ?? own.at(-1)).return_pct)));
  if (!blocks.length) {
    card.append(el('p', { textContent: 'Write-up in preparation.' }), el('div', { class: 'actions' }, request));
    return card;
  }
  const teaser = el('p', { class: 'teaser', textContent: plain(blocks.find(b => b.type === 'paragraph')?.text ?? '') });
  const text = el('div', { class: 'text', id: `case-${ticker}`, hidden: true }, ...render(blocks));
  const toggle = el('button', { type: 'button', textContent: 'Read the case' });
  toggle.setAttribute('aria-controls', text.id);
  toggle.setAttribute('aria-expanded', false);
  toggle.addEventListener('click', () => {
    const open = text.hidden;
    text.hidden = !open;
    teaser.hidden = open;
    card.classList.toggle('open', open);
    toggle.textContent = open ? 'Close' : 'Read the case';
    toggle.setAttribute('aria-expanded', open);
    // The card moves when it takes the full width: keep it in view.
    card.scrollIntoView({ block: open ? 'start' : 'nearest' });
  });
  card.append(teaser, text, el('div', { class: 'actions' }, toggle, request));
  return card;
}

async function showCases(trades, holdings) {
  const names = [...new Map(trades.map(t => [t.ticker, t.name]))].reverse();
  const texts = await Promise.all(names.map(([ticker]) => loadCase(ticker)));
  byId('caselist').append(...names.map(([ticker, name], i) =>
    caseCard(ticker, name, trades.filter(t => t.ticker === ticker), holdings[ticker], texts[i])));
}

byId('email').href = mailTo('Your model portfolio');
byId('email').hidden = false;

try {
  const data = await load('data/portfolio.json');
  const days = data.series.map(([date, portfolio, benchmark]) => ({ date, portfolio, benchmark }));
  const holdings = Object.values(data.holdings);
  showSummary(days, holdings.filter(h => !NOT_STOCKS.includes(h.name)));
  createChart(days, data.launch, data.trades);
  showMonths(days);
  showHoldings(holdings);
  showTrades(data.launch, data.trades);
  await showCases(data.trades, data.holdings);
} catch (error) {
  console.error(error);
  byId('load-error').textContent = 'The portfolio data could not be loaded. Please reload the page.';
  byId('load-error').hidden = false;
}
