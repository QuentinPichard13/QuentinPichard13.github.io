/** Creates an element. Text is always set as text, never parsed as HTML. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === 'class') node.className = value;
    else if (name === 'data') Object.assign(node.dataset, value);
    else node[name] = value;
  }
  node.append(...children);
  return node;
}

export function svg(tag, attributes = {}, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

// Dates stay ISO strings; UTC keeps them on the same day in every time zone.
const dateFormat = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
export const formatDate = iso => dateFormat.format(new Date(iso));

const signed = (value, suffix) => {
  const text = Math.abs(value).toFixed(2);
  return (text === '0.00' ? '' : value > 0 ? '+' : '−') + text + suffix;
};
export const percent = value => signed(value, '%');
export const points = value => signed(value, ' pts');
export const change = (end, start) => (end / start - 1) * 100;
