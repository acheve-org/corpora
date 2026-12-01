import { describe, expect, it } from 'vitest';
import { buildPattern, findAll, replaceAll, replaceAt, type FindOptions } from '../src/lib/textEdit';

const plain: FindOptions = { regex: false, matchCase: false, wholeWord: false };
const rx: FindOptions = { regex: true, matchCase: false, wholeWord: false };

function pattern(q: string, opts: FindOptions = plain): RegExp {
  const re = buildPattern(q, opts);
  if (!(re instanceof RegExp)) throw new Error(`no pattern for ${q}`);
  return re;
}

describe('textEdit', () => {
  it('finds plain text, case-insensitive unless asked', () => {
    expect(findAll('Foo foo FOO', pattern('foo'))).toHaveLength(3);
    expect(findAll('Foo foo FOO', pattern('foo', { ...plain, matchCase: true }))).toHaveLength(1);
  });

  it('escapes special characters in plain mode', () => {
    expect(findAll('axb', pattern('a.b'))).toEqual([]);
    expect(findAll('a.b', pattern('a.b'))).toEqual([{ start: 0, end: 3 }]);
  });

  it('matches whole words, accents included', () => {
    const whole = { ...plain, wholeWord: true };
    expect(findAll('cat catalog cat.', pattern('cat', whole))).toHaveLength(2);
    expect(findAll('él élan', pattern('él', whole))).toEqual([{ start: 0, end: 2 }]);
  });

  it('expands groups in regex replacements', () => {
    expect(replaceAll('2024-05', pattern('(\\d+)-(\\d+)', rx), '$2/$1').text).toBe('05/2024');
  });

  it('keeps $ literal in plain replacements', () => {
    expect(replaceAll('x', pattern('x'), '$1').text).toBe('$1');
  });

  it('reports an invalid regex and an empty query', () => {
    expect(buildPattern('(', rx)).toBe('invalid');
    expect(buildPattern('', rx)).toBeNull();
  });

  it('skips empty matches', () => {
    expect(findAll('abc', pattern('x*', rx))).toEqual([]);
    expect(replaceAll('abc', pattern('x*', rx), '-')).toEqual({ text: 'abc', count: 0 });
  });

  it('steps over a whole character after an empty match (emoji, math letters)', () => {
    expect(findAll('😀', pattern('\\s*', rx))).toEqual([]);
    expect(findAll('a 😀 b', pattern('\\s*', rx))).toEqual([
      { start: 1, end: 2 },
      { start: 4, end: 5 },
    ]);
    expect(findAll('😀x', pattern('x*', rx))).toEqual([{ start: 2, end: 3 }]);
    expect(replaceAll('𝑥 y', pattern('(?:)', rx), '-')).toEqual({ text: '𝑥 y', count: 0 });
  });

  it('removes matches with an empty replacement', () => {
    expect(replaceAll('a NOISE b NOISE', pattern('NOISE'), '')).toEqual({ text: 'a  b ', count: 2 });
  });

  it('replaces a single match', () => {
    const re = pattern('(o)', rx);
    const second = findAll('foo', re)[1];
    expect(replaceAt('foo', second, re, '[$1]')).toBe('fo[o]');
  });
});
