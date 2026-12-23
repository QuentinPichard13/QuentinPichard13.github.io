import { parse } from './markdown.js';

/** The text of a file in content/, or nothing if it does not exist. */
export async function loadText(name) {
  const response = await fetch(`content/${name}.md`, { cache: 'no-cache' });
  return response.ok ? response.text() : '';
}

/** Shows the menu links of the pages that have a text. */
export async function showPageLinks() {
  await Promise.all(['process', 'memos'].map(async name => {
    if (parse(await loadText(name)).length) document.getElementById(`nav-${name}`).hidden = false;
  }));
}
