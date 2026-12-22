import { el } from './dom.js';

const WEIGHTS = [
  ['MSCI World ETF', 49], ['Nasdaq, Inc.', 20], ['AST SpaceMobile', 6], ['DEUTZ AG', 5], ['Belimo', 4],
  ['FinecoBank', 4], ['Nexans', 4], ['Raiffeisen Bank International', 4], ['VusionGroup', 4],
];

document.getElementById('alloc').append(...WEIGHTS.map(([name, weight], i) => {
  const bar = el('i', { class: i ? '' : 'rest' });
  bar.style.width = `${weight / WEIGHTS[0][1] * 100}%`;
  return el('div', {}, el('span', { textContent: name }), el('span', {}, bar), el('b', { textContent: `${weight}%` }));
}));

// Put together here so that address harvesters do not find it in the page.
const email = document.getElementById('email');
email.href = `mailto:${['quentinpichard', 'hotmail.com'].join('@')}?subject=${encodeURIComponent('Your model portfolio')}`;
email.hidden = false;
