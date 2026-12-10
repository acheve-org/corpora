import type { Candidate } from './candidates.svelte';
import type { openTerm } from './term.svelte';
import type { Term } from './types';

/** The termbase read as concepts: the rows sharing `concept_id` are one, with its source terms and translations. */

export interface Translation {
  /** The translation in lower case: what makes two of them the same. */
  key: string;
  term: string;
  status: string;
  ids: number[];
  first: Term;
}

export interface Concept {
  id: number;
  terms: string[];
  translations: Translation[];
  rows: Term[];
  hits: number;
  docs: number;
  settled: boolean;
  updated: string;
}

export interface TranslationRow {
  key: string;
  term: string;
  uses: { concept: Concept; translation: Translation }[];
}

export interface Filters {
  q: string;
  status: string;
  domain: string;
  pos: string;
  since: string;
  toSettle: boolean;
}

export type SortKey = 'hits' | 'term' | 'updated';

/** Strongest first (as the server's `STATUS_ORDER`). */
const STATUS_ORDER = ['approved', 'forbidden', 'admitted', 'superseded', 'candidate'];

const stronger = (a: string, b: string) => (STATUS_ORDER.indexOf(b) < STATUS_ORDER.indexOf(a) ? b : a);

/** The most entries the server lists at once: filtering and sorting happen here. */
export const TERM_LIMIT = 20000;

function toConcept(id: number, rows: Term[], found?: { hits: number; docs: number }): Concept {
  const terms = new Map<string, string>();
  const translations = new Map<string, Translation>();
  for (const r of rows) {
    const src = r.src_term.toLowerCase();
    if (!terms.has(src)) terms.set(src, r.src_term);
    if (!r.tgt_term) continue;
    const key = r.tgt_term.toLowerCase();
    const known = translations.get(key);
    if (known) {
      known.ids.push(r.id);
      known.status = stronger(known.status, r.status);
    } else translations.set(key, { key, term: r.tgt_term, status: r.status, ids: [r.id], first: r });
  }
  const all = [...translations.values()];
  return {
    id,
    terms: [...terms.values()],
    translations: all,
    rows,
    hits: found?.hits ?? 0,
    docs: found?.docs ?? 0,
    settled: all.some((x) => x.status === 'approved'),
    updated: rows.reduce((latest, r) => ((r.updated ?? '') > latest ? (r.updated ?? '') : latest), ''),
  };
}

/** The concepts of `rows`, in the order of their first row; `hits` are the Source texts' counts by concept id. */
export function groupConcepts(rows: Term[], hits: Map<number, { hits: number; docs: number }>): Concept[] {
  const groups = new Map<number, Term[]>();
  for (const r of [...rows].sort((a, b) => a.id - b.id)) {
    const id = r.concept_id ?? -r.id; // a row without a concept stands alone
    const members = groups.get(id);
    if (members) members.push(r);
    else groups.set(id, [r]);
  }
  return [...groups].map(([id, members]) => toConcept(id, members, hits.get(id)));
}

/** One row per distinct translation, with the concepts it serves. */
export function byTranslation(concepts: Concept[]): TranslationRow[] {
  const found = new Map<string, TranslationRow>();
  for (const concept of concepts) {
    for (const translation of concept.translations) {
      const { key, term } = translation;
      const known = found.get(key);
      if (known) known.uses.push({ concept, translation });
      else found.set(key, { key, term, uses: [{ concept, translation }] });
    }
  }
  return [...found.values()];
}

/** The translations of two concepts or more: translation key -> concept ids. */
export function sharedWith(concepts: Concept[]): Map<string, number[]> {
  return new Map(
    byTranslation(concepts)
      .filter((r) => r.uses.length > 1)
      .map((r) => [r.key, r.uses.map((u) => u.concept.id)]),
  );
}

/**
 * The concepts with a row matching the search and a row passing the other filters together (not necessarily the same
 * row); `toSettle` keeps those without an approved translation. The status of a row is that of its translation in the
 * concept; a row without one has none, unless the concept has no translation at all.
 */
export function filterConcepts(concepts: Concept[], f: Filters): Concept[] {
  const q = f.q.trim().toLowerCase();
  const domain = f.domain.toLowerCase();
  const found = (r: Term) => !q || r.src_term.toLowerCase().includes(q) || r.tgt_term.toLowerCase().includes(q);
  const statusOf = (c: Concept, r: Term) =>
    c.translations.length ? c.translations.find((x) => x.key === r.tgt_term.toLowerCase())?.status : r.status;
  const matches = (c: Concept, r: Term) =>
    (!f.status || statusOf(c, r) === f.status) &&
    (!domain || r.domain.toLowerCase() === domain) &&
    (!f.pos || r.pos === f.pos) &&
    (!f.since || (r.updated ?? '') >= f.since);
  return concepts.filter((c) => !(f.toSettle && c.settled) && c.rows.some(found) && c.rows.some((r) => matches(c, r)));
}

/** A sorted copy: most hits first, A to Z by first term, or newest change first; ties go by term. */
export function sortConcepts(concepts: Concept[], key: SortKey): Concept[] {
  const byTerm = (a: Concept, b: Concept) => a.terms[0].localeCompare(b.terms[0]);
  const compare: Record<SortKey, (a: Concept, b: Concept) => number> = {
    hits: (a, b) => b.hits - a.hits || byTerm(a, b),
    term: byTerm,
    updated: (a, b) => b.updated.localeCompare(a.updated) || byTerm(a, b),
  };
  return [...concepts].sort(compare[key]);
}

/**
 * The words of *Target terms* that could translate `concept`: all but its own translations (any case). `usedFor` is the
 * first term of another concept already translated by the word. Unused words come first, then the most frequent.
 */
export function suggestions(words: Candidate[], concept: Concept, all: Concept[]): { item: string; usedFor: string }[] {
  const has = (c: Concept, key: string) => c.translations.some((x) => x.key === key);
  return words
    .filter((w) => !has(concept, w.item.toLowerCase()))
    .map((w) => ({
      item: w.item,
      freq: w.freq ?? 0,
      usedFor: all.find((c) => c.id !== concept.id && has(c, w.item.toLowerCase()))?.terms[0] ?? '',
    }))
    .sort((a, b) => Number(!!a.usedFor) - Number(!!b.usedFor) || b.freq - a.freq)
    .map(({ item, usedFor }) => ({ item, usedFor }));
}

/** What the term dialog needs to edit a row. */
export function termDraft(row: Term): Parameters<typeof openTerm>[0] {
  return {
    id: row.id,
    source: row.src_term,
    target: row.tgt_term,
    pos: row.pos,
    status: row.status as Parameters<typeof openTerm>[0]['status'],
    domain: row.domain,
    definition: row.definition,
    notes: row.notes,
    example: row.context,
    exampleSource: row.context_source,
    tgtExample: row.tgt_context,
    srcLang: row.src_lang,
    tgtLang: row.tgt_lang,
    origin: row.origin,
    srcGender: row.src_gender,
    srcNumber: row.src_number,
    srcNote: row.src_note,
    tgtGender: row.tgt_gender,
    tgtNumber: row.tgt_number,
    tgtNote: row.tgt_note,
  };
}
