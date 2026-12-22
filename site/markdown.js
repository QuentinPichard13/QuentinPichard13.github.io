import { el } from './dom.js';

/**
 * Splits simple Markdown into blocks: headings, paragraphs and lists. Tolerates
 * what often comes with a pasted answer: code fences, rules and typed bullets.
 */
export function parse(source) {
  const blocks = [];
  let open = null;
  for (const raw of source.replace(/<!--[\s\S]*?-->/g, '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || /^(```.*|-{3,}|\*{3,}|_{3,})$/.test(line)) { open = null; continue; }
    const heading = /^#{1,6}\s+(.*)$/.exec(line);
    const item = /^(?:([-*•])|\d+[.)])\s+(.*)$/.exec(line);
    if (heading) {
      blocks.push({ type: 'heading', text: heading[1].replace(/^\*\*(.*)\*\*$/, '$1') });
      open = null;
    } else if (item) {
      const type = item[1] ? 'ul' : 'ol';
      // Items may be separated by blank lines and still form one list.
      if (blocks.at(-1)?.type !== type) blocks.push({ type, items: [] });
      open = blocks.at(-1);
      open.items.push(item[2]);
    } else if (open?.items) {
      open.items.push(`${open.items.pop()} ${line}`);
    } else if (open) {
      open.text += ` ${line}`;
    } else {
      open = { type: 'paragraph', text: line };
      blocks.push(open);
    }
  }
  return blocks;
}

/** Bold, italic and web links. Everything is inserted as text, never as HTML. */
function inline(text) {
  const nodes = [];
  let end = 0;
  for (const match of text.matchAll(/\*\*(.+?)\*\*|\*([^\s*][^*]*)\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g)) {
    const [whole, bold, italic, label, href] = match;
    nodes.push(text.slice(end, match.index),
      bold ? el('strong', { textContent: bold })
        : italic ? el('em', { textContent: italic })
          : el('a', { textContent: label, href, target: '_blank', rel: 'noopener' }));
    end = match.index + whole.length;
  }
  return [...nodes, text.slice(end)];
}

export const plain = text => text.replace(/\*\*?([^*]+)\*\*?/g, '$1').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');

export function render(blocks) {
  return blocks.map(({ type, text, items }) =>
    type === 'heading' ? el('h4', { textContent: plain(text) })
      : items ? el(type, {}, ...items.map(item => el('li', {}, ...inline(item))))
        : el('p', {}, ...inline(text)));
}
