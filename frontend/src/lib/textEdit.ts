/** Find and replace in a document's text: plain text or regular expressions, case, whole words. */

export type FindOptions = { regex: boolean; matchCase: boolean; wholeWord: boolean };
export type Span = { start: number; end: number };

// Patterns built from plain text: their replacements are taken literally ($ means $).
const literal = new WeakSet<RegExp>();

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** The pattern for `query`: null for an empty query, 'invalid' for a regular expression that doesn't compile. */
export function buildPattern(query: string, opts: FindOptions): RegExp | null | 'invalid' {
  if (!query) return null;
  let source = opts.regex ? query : escape(query);
  if (opts.wholeWord) source = `(?<![\\p{L}\\p{N}_])(?:${source})(?![\\p{L}\\p{N}_])`;
  try {
    const re = new RegExp(source, opts.matchCase ? 'gu' : 'giu');
    if (!opts.regex) literal.add(re);
    return re;
  } catch {
    return 'invalid';
  }
}

/** Every non-empty match, left to right. */
function* matches(text: string, re: RegExp): Generator<RegExpExecArray> {
  const r = new RegExp(re.source, re.flags);
  for (let m = r.exec(text); m; m = r.exec(text)) {
    if (m[0] === '') {
      // an empty match is skipped, never replaced: step over one whole character (two code units for an emoji,
      // or the `u` flag puts lastIndex back at its start and the same empty match comes forever)
      r.lastIndex = m.index + ((text.codePointAt(m.index) ?? 0) > 0xffff ? 2 : 1);
      continue;
    }
    yield m;
  }
}

export function findAll(text: string, re: RegExp): Span[] {
  return [...matches(text, re)].map((m) => ({ start: m.index, end: m.index + m[0].length }));
}

/** The replacement for match `m`: `$&`, `$1`…, `$<name>` and `$$` in regex mode, the text as is in plain mode. */
function expand(re: RegExp, m: RegExpExecArray, replacement: string): string {
  if (literal.has(re)) return replacement;
  return replacement.replace(/\$(\$|&|\d{1,2}|<([^>]*)>)/g, (all, what: string, name?: string) => {
    if (what === '$') return '$';
    if (what === '&') return m[0];
    if (name !== undefined) return m.groups?.[name] ?? '';
    const n = Number(what);
    return n > 0 && n < m.length ? (m[n] ?? '') : all;
  });
}

export function replaceAll(text: string, re: RegExp, replacement: string): { text: string; count: number } {
  let out = '';
  let at = 0;
  let count = 0;
  for (const m of matches(text, re)) {
    out += text.slice(at, m.index) + expand(re, m, replacement);
    at = m.index + m[0].length;
    count++;
  }
  return { text: out + text.slice(at), count };
}

/** Replaces only the match at `span` (as findAll gave it); the text unchanged if it is no longer there. */
export function replaceAt(text: string, span: Span, re: RegExp, replacement: string): string {
  for (const m of matches(text, re)) {
    if (m.index === span.start && m.index + m[0].length === span.end) {
      return text.slice(0, span.start) + expand(re, m, replacement) + text.slice(span.end);
    }
    if (m.index > span.start) break;
  }
  return text;
}
