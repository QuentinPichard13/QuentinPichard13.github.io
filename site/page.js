import { loadText, showPageLinks } from './content.js';
import { el, formatDate, percent } from './dom.js';
import { parse, render, splitSections } from './markdown.js';
import { monthlyReturns } from './stats.js';

const content = document.getElementById('content');

function memo({ title, body }, months) {
  const month = months.find(m => m.name === title);
  return el('section', { class: 'prose' }, el('h2', { textContent: title }),
    month ? el('p', { class: 'figures', textContent: `Portfolio ${percent(month.portfolio)}, MSCI World ${percent(month.benchmark)}, up to ${formatDate(month.end)}` }) : '',
    ...render(parse(body)));
}

async function showMemos() {
  const sections = splitSections(await loadText('memos'));
  const response = await fetch('data/portfolio.json', { cache: 'no-cache' });
  const series = response.ok ? (await response.json()).series : [];
  const months = monthlyReturns(series.map(([date, portfolio, benchmark]) => ({ date, portfolio, benchmark })));
  return sections.map(section => memo(section, months));
}

async function showProcess() {
  const blocks = parse(await loadText('process'));
  return blocks.length ? [el('section', { class: 'prose' }, ...render(blocks))] : [];
}

try {
  const [sections] = await Promise.all([document.body.dataset.page === 'memos' ? showMemos() : showProcess(), showPageLinks()]);
  content.append(...sections.length ? sections : [el('section', {}, el('p', { textContent: 'In preparation.' }))]);
} catch (error) {
  console.error(error);
  content.append(el('p', { class: 'error', textContent: 'The text could not be loaded. Please reload the page.' }));
}
