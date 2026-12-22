import { change, el, formatDate, percent, points, svg } from './dom.js';

const RANGES = { '1M': 1, '3M': 3, '6M': 6, YTD: 'ytd', '1Y': 12, 'Since start': 'all' };
const MARGIN = { left: 8, right: 62, top: 16, bottom: 26 };
const MARKER = 18;
const GAP = 3;

let measure;
function textWidth(text) {
  measure ??= document.createElement('canvas').getContext('2d');
  measure.font = '600 12px Inter, sans-serif';
  return measure.measureText(text).width;
}

function monthsBefore(iso, months) {
  const date = new Date(iso);
  const day = date.getUTCDate();
  date.setUTCDate(1);
  date.setUTCMonth(date.getUTCMonth() - months);
  const lastDay = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate();
  date.setUTCDate(Math.min(day, lastDay));
  return date.toISOString().slice(0, 10);
}

/** Round axis values covering low to high. */
export function ticks(low, high, count = 5) {
  const rough = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map(m => m * power).find(s => s >= rough);
  const values = [];
  for (let v = Math.ceil(low / step) * step; v <= high + step * 1e-9; v += step) values.push(Math.round(v / step) * step + 0);
  return { values, digits: Math.max(0, -Math.floor(Math.log10(step) + 1e-9)) };
}

/**
 * Points to draw and the values they are measured from. A range starts at the
 * last close on or before its first day. Since start, the base is 100, so
 * that the launch costs are counted.
 */
export function selectView(days, range, from) {
  const last = days.at(-1).date;
  let start = 0;
  if (from) {
    start = Math.max(0, days.findLastIndex(d => d.date <= from));
  } else if (RANGES[range] !== 'all') {
    const limit = RANGES[range] === 'ytd' ? `${Number(last.slice(0, 4)) - 1}-12-31` : monthsBefore(last, RANGES[range]);
    start = Math.max(0, days.findLastIndex(d => d.date <= limit));
  }
  const base = start === 0 ? { date: days[0].date, portfolio: 100, benchmark: 100 } : days[start];
  return {
    base,
    points: days.slice(start).map(d => ({
      date: d.date,
      portfolio: change(d.portfolio, base.portfolio),
      benchmark: change(d.benchmark, base.benchmark),
    })),
  };
}

/** Every purchase and sale to mark, starting with the opening ETF purchase. */
export function chartEvents(launch, trades) {
  return [{ ...launch, kind: 'etf', name: 'MSCI World ETF' },
    ...trades.map(trade => ({ ...trade, kind: trade.side === 'BUY' ? 'buy' : 'sell' }))];
}

/** Events by day and direction, so that a day with many purchases gets a single label. */
export function groupEvents(events, limit = 4) {
  const days = new Map();
  for (const event of events) {
    const key = `${event.date} ${event.kind === 'sell'}`;
    days.set(key, [...(days.get(key) ?? []), event]);
  }
  return [...days.values()].flatMap(group => group.length > limit
    ? [{ kind: group.at(-1).kind, date: group[0].date, name: `${group.length} ${group.at(-1).kind === 'sell' ? 'sales' : 'purchases'}`, events: group }]
    : group.map(event => ({ kind: event.kind, date: event.date, name: event.name, events: [event] })));
}

export function createChart(days, launch, trades) {
  const events = groupEvents(chartEvents(launch, trades));
  const byId = id => document.getElementById(id);
  const chart = byId('chart'), readout = byId('readout'), tip = byId('tip');
  const rangeBox = byId('ranges'), fromInput = byId('from'), clear = byId('clear');
  const first = days[0].date, last = days.at(-1).date;
  let range = 'Since start', from = null, hover = null, view, x, y, placed;

  // Periods longer than the history would show the same curve as "Since start".
  for (const [name, length] of Object.entries(RANGES)) {
    const opens = length === 'ytd' ? `${last.slice(0, 4)}-01-01` : typeof length === 'number' ? monthsBefore(last, length) : first;
    if (opens < first) continue;
    rangeBox.append(el('button', { type: 'button', textContent: name, onclick: () => { range = name; setFrom(null); } }));
  }
  fromInput.min = first;
  fromInput.max = days.at(-2)?.date ?? last;
  fromInput.addEventListener('change', () => {
    if (!fromInput.value) setFrom(null);
    else if (fromInput.checkValidity()) setFrom(fromInput.value);
  });
  clear.addEventListener('click', () => setFrom(null));

  function setFrom(date) {
    from = date;
    hover = null;
    fromInput.value = date ?? '';
    clear.hidden = !date;
    for (const button of rangeBox.children) button.setAttribute('aria-pressed', !date && button.textContent === range);
    draw();
  }

  function draw() {
    const width = chart.clientWidth, height = chart.clientHeight;
    if (!width) return;
    view = selectView(days, range, from);
    const pts = view.points;
    const values = pts.flatMap(p => [p.portfolio, p.benchmark]).concat(0);
    const spread = Math.max(...values) - Math.min(...values) || 1;
    const low = Math.min(...values) - spread * 0.2, high = Math.max(...values) + spread * 0.1;
    const right = width - MARGIN.right, bottom = height - MARGIN.bottom;
    x = i => MARGIN.left + (pts.length > 1 ? i / (pts.length - 1) : 0) * (right - MARGIN.left);
    y = v => MARGIN.top + (high - v) / (high - low) * (bottom - MARGIN.top);
    const nodes = [];

    const axis = ticks(low, high);
    for (const v of axis.values) {
      nodes.push(svg('line', { x1: MARGIN.left, x2: right, y1: y(v), y2: y(v), stroke: v === 0 ? 'var(--mute)' : 'var(--line)' }));
      nodes.push(svg('text', { x: right + 8, y: y(v) + 4 }, `${v.toFixed(axis.digits)}%`));
    }

    const starts = pts.map((p, i) => i).filter(i => i && pts[i].date.slice(0, 7) !== pts[i - 1].date.slice(0, 7));
    if (starts.length > 1) {
      const every = Math.ceil(starts.length / (width / 70));
      starts.filter((_, k) => k % every === 0).forEach(i => {
        const date = new Date(pts[i].date);
        const january = date.getUTCMonth() === 0;
        nodes.push(svg('text', { x: x(i), y: height - 6, 'text-anchor': 'middle' },
          date.toLocaleDateString('en-GB', { month: 'short', ...(january && { year: 'numeric' }), timeZone: 'UTC' })));
      });
    } else {
      nodes.push(svg('text', { x: MARGIN.left, y: height - 6 }, formatDate(pts[0].date)));
      nodes.push(svg('text', { x: right, y: height - 6, 'text-anchor': 'end' }, formatDate(last)));
    }

    const path = key => pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p[key]).toFixed(1)}`).join('');
    nodes.push(svg('path', { d: path('benchmark'), fill: 'none', stroke: 'var(--benchmark)', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
    nodes.push(svg('path', { d: path('portfolio'), fill: 'none', stroke: 'var(--portfolio)', 'stroke-width': 2.4, 'stroke-linejoin': 'round' }));

    // A single day has no line yet: show it as points.
    if (pts.length === 1) for (const key of ['benchmark', 'portfolio'])
      nodes.push(svg('circle', { cx: x(0), cy: y(pts[0][key]), r: 4, fill: `var(--${key})` }));

    // Labels sit under both lines, or above them for a sale, and stack instead of
    // overlapping. In date order with the text on the left, no stem crosses a label.
    placed = [];
    const stems = [], labels = [];
    for (const event of events) {
      const i = pts.findIndex(p => p.date === event.date);
      if (i < 0) continue;
      const sell = event.kind === 'sell', direction = sell ? -1 : 1, color = `var(--${event.kind})`;
      const cx = Math.max(x(i), MARKER / 2 + 1), half = MARKER / 2;
      const name = event.name.length <= 16 ? event.name : event.name.split(' ')[0];
      const length = textWidth(name) + 12, flip = cx - half - length < 0;
      const left = flip ? cx - half : cx - half - length, end = left + length + MARKER;
      const near = pts.filter((p, k) => x(k) >= left - 6 && x(k) <= end + 6).flatMap(p => [y(p.portfolio), y(p.benchmark)]);
      let cy = (sell ? Math.min(...near) : Math.max(...near)) + direction * (half + 8);
      const clash = () => placed.some(p => left < p.right + GAP && end > p.left - GAP && Math.abs(p.y - cy) < MARKER + GAP);
      while (clash()) cy += direction;
      cy = Math.max(half, Math.min(bottom - half, cy));
      placed.push({ left, right: end, y: cy, index: i, events: event.events });
      stems.push(svg('line', { x1: cx, x2: cx, y1: y(pts[i].portfolio), y2: cy, stroke: color }));
      const group = svg('g', { class: 'marker' });
      group.append(
        svg('rect', { x: left, y: cy - half, width: length + MARKER, height: MARKER, rx: 3, fill: 'var(--bg)', stroke: color }),
        svg('rect', { x: cx - half, y: cy - half, width: MARKER, height: MARKER, rx: 3, fill: color }),
        svg('text', { class: 'side', x: cx, y: cy + 4, 'text-anchor': 'middle' }, sell ? 'S' : 'B'),
        svg('text', { class: 'label', x: flip ? cx + half + 6 : left + 6, y: cy + 4 }, name));
      labels.push(group);
    }
    nodes.push(...stems, ...labels);

    if (hover !== null) {
      nodes.push(svg('line', { x1: x(hover), x2: x(hover), y1: MARGIN.top, y2: bottom, stroke: 'var(--ink)', opacity: 0.4 }));
      for (const key of ['benchmark', 'portfolio'])
        nodes.push(svg('circle', { cx: x(hover), cy: y(pts[hover][key]), r: 5, fill: `var(--${key})`, stroke: 'var(--zone)', 'stroke-width': 2 }));
    }
    chart.replaceChildren(...nodes);

    const point = pts[hover ?? pts.length - 1], gap = point.portfolio - point.benchmark;
    readout.replaceChildren(
      el('span', { class: 'big', textContent: percent(point.portfolio) }),
      el('span', { class: `side ${Math.abs(gap) < 0.005 ? 'mute' : gap > 0 ? 'up' : 'down'}`, textContent: `${points(gap)} vs benchmark` }),
      el('span', { class: 'side mute', textContent: `MSCI World ${percent(point.benchmark)}` }),
      el('span', { class: 'meta', textContent: `From ${formatDate(view.base.date)} to ${formatDate(point.date)}` }));
    showTip(point);
  }

  /** The box above the line, for the purchases and sales of the day being read. */
  function showTip(point) {
    const found = hover === null ? [] : placed.filter(p => p.index === hover).flatMap(p => p.events);
    tip.hidden = !found.length;
    if (!found.length) return;
    // With many trades on one day, one line each: name, price and profit.
    tip.classList.toggle('list', found.length > 4);
    if (found.length > 4) {
      tip.replaceChildren(...found.map(event => el('div', {},
        el('b', { textContent: event.name.length <= 16 ? event.name : event.name.split(' ')[0] }),
        el('span', { textContent: `${event.currency} ${event.price.toFixed(2)}` }),
        el('span', { class: event.return_pct < 0 ? 'down' : 'up', textContent: percent(event.return_pct) }))));
    } else tip.replaceChildren(...found.map(event => el('div', {},
      el('b', { textContent: event.name }),
      el('span', { textContent: `${event.kind === 'sell' ? 'Exit' : 'Entry'} price: ${event.currency} ${event.price.toFixed(2)}` }),
      el('span', { class: 'mute', textContent: `${formatDate(event.date)} · ${event.bps} bps` }),
      el('span', { class: event.return_pct < 0 ? 'down' : 'up', textContent: `${percent(event.return_pct)} ${event.kind === 'sell' ? 'when sold' : 'since purchase'}` }))));
    const left = x(hover) - tip.offsetWidth / 2;
    tip.style.left = `${Math.max(0, Math.min(chart.clientWidth - tip.offsetWidth, left))}px`;
    tip.style.top = `${Math.max(0, y(point.portfolio) - tip.offsetHeight - 14)}px`;
  }

  function markerAt(event) {
    const box = chart.getBoundingClientRect(), px = event.clientX - box.left, py = event.clientY - box.top;
    return placed.find(p => px >= p.left && px <= p.right && Math.abs(py - p.y) <= MARKER / 2 + 1);
  }

  function indexAt(event) {
    const left = event.clientX - chart.getBoundingClientRect().left - MARGIN.left;
    const share = left / (chart.clientWidth - MARGIN.left - MARGIN.right);
    return Math.max(0, Math.min(view.points.length - 1, Math.round(share * (view.points.length - 1))));
  }

  function measureFrom(index) {
    // The last day has nothing after it to measure.
    if (index < view.points.length - 1) setFrom(view.points[index].date);
  }

  const read = event => { hover = markerAt(event)?.index ?? indexAt(event); draw(); };
  chart.addEventListener('pointermove', read);
  chart.addEventListener('pointerdown', read);
  // After a tap the box stays, since a finger cannot hover.
  chart.addEventListener('pointerleave', event => { if (event.pointerType !== 'touch') { hover = null; draw(); } });
  chart.addEventListener('blur', () => { hover = null; draw(); });
  chart.addEventListener('click', event => { if (!markerAt(event)) measureFrom(indexAt(event)); });
  chart.addEventListener('keydown', event => {
    const end = view.points.length - 1, step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (step) hover = Math.max(0, Math.min(end, (hover ?? end) + step));
    else if (event.key === 'Enter' && hover !== null) return measureFrom(hover);
    else if (event.key === 'Escape') return setFrom(null);
    else return;
    event.preventDefault();
    draw();
  });
  new ResizeObserver(draw).observe(chart);
  setFrom(null);
}
