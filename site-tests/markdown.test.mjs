import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parse, plain } from '../site/markdown.js';

test('headings, wrapped paragraphs and lists', () => {
  assert.deepEqual(parse('## Business\nFirst line\nsecond line\n\nNext.\n\n- one\n- two\n  more\n\n1. a\n2. b'), [
    { type: 'heading', text: 'Business' },
    { type: 'paragraph', text: 'First line second line' },
    { type: 'paragraph', text: 'Next.' },
    { type: 'ul', items: ['one', 'two more'] },
    { type: 'ol', items: ['a', 'b'] },
  ]);
});

test('ignores fences, rules and bold around headings', () => {
  assert.deepEqual(parse('```markdown\n### **Risks**\n---\n• typed bullet\n```'), [
    { type: 'heading', text: 'Risks' }, { type: 'ul', items: ['typed bullet'] }]);
});

test('a file with only its placeholder is empty', () => {
  assert.deepEqual(parse('<!-- Paste the investment case here. -->\n'), []);
});

test('a bold or negative number at the start of a line is not a bullet', () => {
  assert.deepEqual(parse('**Growth** is 5%.\n\n-5% in 2026.').map(b => b.type), ['paragraph', 'paragraph']);
});

test('plain text drops the marks', () => {
  assert.equal(plain('**A** and [b](https://x.ch)'), 'A and b');
});
