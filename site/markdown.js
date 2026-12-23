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

/** Splits a file into sections, one for each line that starts with a single "#". */
export function splitSections(source) {
  return source.replace(/<!--[\s\S]*?-->/g, '').split(/^#[ \t]+/m).slice(1).map(part => {
    const [title, ...lines] = part.split(/\r?\n/);
    return { title: plain(title.trim()), body: lines.join('\n').trim() };
  });
}

/**
 * Takes the "Thesis tracker" heading and its list out of a case. Each item starts
 * with "On track:" or "To watch:". Anything else is treated as "To watch".
 */
export function takeTracker(blocks) {
  const start = blocks.findIndex(b => b.type === 'heading' && /^thesis tracker$/i.test(b.text));
  if (start < 0) return { blocks, tracker: null };
  const next = blocks.findIndex((b, i) => i > start && b.type === 'heading');
  const end = next < 0 ? blocks.length : next;
  const own = blocks.slice(start + 1, end);
  const items = own.flatMap(b => b.items ?? []).map(item => {
    const [, status, text] = /^(on track|to watch)\s*:\s*(.*)$/i.exec(plain(item)) ?? [null, 'to watch', item];
    return { status: /on track/i.test(status) ? 'On track' : 'To watch', text: text.charAt(0).toUpperCase() + text.slice(1) };
  });
  return {
    blocks: [...blocks.slice(0, start), ...blocks.slice(end)],
    tracker: items.length ? { items, note: own.find(b => b.type === 'paragraph')?.text ?? '' } : null,
  };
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
