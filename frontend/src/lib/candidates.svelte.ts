import { SvelteSet } from 'svelte/reactivity';
import { post } from './api';
import { openCandidateFor } from './candidateFor.svelte';
import { CORPUS_CHANGED, corpusStore, termAction } from './corpus.svelte';
import { t } from './i18n';
import { messages } from './messages.svelte';
import { TERM_SAVED } from './term.svelte';

/** What the candidate tables get from the API for each row (all optional: older results lack them). */
export interface Flagged {
  item: string;
  in_termbase?: string;
  dropped?: boolean;
}

/** A target-language word kept in *Target terms* ("→ Terms" on a row). */
export interface Candidate {
  item: string;
  pos: string;
  /** Where it came from: keyness, frequency, ngram, collocation, job. */
  origin: string;
  /** The named measure ("log-likelihood", "frequency"...) and its value. */
  measure: string;
  score: number | null;
  freq: number | null;
  example: string;
}

/** The comparison key of a term: lowercase, single spaces (as the stop list stores it). */
export const normTerm = (s: string): string => s.toLowerCase().split(/\s+/).filter(Boolean).join(' ');

/** Review switches shared by every candidate table. */
export const review = $state({ showDropped: false, onlyNew: false });

// What changed since the tables were loaded: the server's flags are kept, these take precedence.
const changes = $state<{ dropped: Record<string, boolean>; added: Record<string, boolean> }>({
  dropped: {},
  added: {},
});

if (typeof window !== 'undefined') {
  window.addEventListener(CORPUS_CHANGED, () => {
    changes.dropped = {};
    changes.added = {};
  });
  // A saved term is in the termbase now: flag it in every list without a reload.
  window.addEventListener(TERM_SAVED, (e) => {
    const k = normTerm((e as CustomEvent<{ src_term?: string }>).detail?.src_term ?? '');
    if (k) changes.added[k] = true;
  });
}

export const isDropped = (r: Flagged): boolean => changes.dropped[normTerm(r.item)] ?? r.dropped ?? false;
export const inTermbase = (r: Flagged): string =>
  r.in_termbase || (changes.added[normTerm(r.item)] ? 'candidate' : '');

/** The rows to show under the shared switches. */
export function visible<T extends Flagged>(rows: T[]): T[] {
  return rows.filter((r) => (review.showDropped || !isDropped(r)) && !(review.onlyNew && inTermbase(r)));
}

const say = (err: unknown) => messages.say(err instanceof Error ? err.message : String(err), 'err');

async function setDropped(items: string[], dropped: boolean): Promise<boolean> {
  const id = corpusStore.currentId;
  if (id === null || !items.length) return false;
  try {
    await post(`/api/corpora/${id}/rejections${dropped ? '' : '/restore'}`, { terms: items });
  } catch (err) {
    say(err);
    return false;
  }
  for (const i of items) changes.dropped[normTerm(i)] = dropped;
  window.dispatchEvent(new CustomEvent(STOPLIST_CHANGED));
  return true;
}
export const STOPLIST_CHANGED = 'stoplist-changed';
export const dropTerms = (items: string[]) => setDropped(items, true);
export const restoreTerms = (items: string[]) => setDropped(items, false);

// ------------------------------------------------------------------ Target terms (kept in the browser)
const keyFor = (project: number | null, lang: string): string => `corpora.candidates.${project ?? 'none'}.${lang}`;

const storageKey = (): string => {
  const c = corpusStore.current;
  return c ? keyFor(c.project_id, c.lang) : '';
};

/** The words kept under a key: none when storage is unavailable or what it holds is not a list. */
function load(key: string): Candidate[] {
  try {
    const raw = key ? localStorage.getItem(key) : null;
    const items: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(items) ? (items as Candidate[]) : [];
  } catch {
    return [];
  }
}

// Bumped on every write: storage itself is not reactive.
const writes = $state({ count: 0 });

/** The words in a project's *Target terms* for a language, whichever side is current (reactive). */
export function targetWords(project: number, lang: string): Candidate[] {
  void writes.count;
  return load(keyFor(project, lang));
}

/** How many words wait there: those not in `used`, the project's translations (any case). */
export function waitingCount(project: number, lang: string, used: string[]): number {
  const taken = new SvelteSet(used.map(normTerm));
  return targetWords(project, lang).filter((w) => !taken.has(normTerm(w.item))).length;
}

export const basket = $state<{ key: string; items: Candidate[] }>({ key: '', items: [] });

/** Loads the basket of the current project and language (call when the corpus changes). */
export function syncBasket(): void {
  if (basket.key === storageKey()) return;
  basket.key = storageKey();
  basket.items = load(basket.key);
}

function persist(): void {
  try {
    if (basket.key) localStorage.setItem(basket.key, JSON.stringify(basket.items));
  } catch {
    // storage unavailable or full: the table still works for this visit
  }
  writes.count++;
}

export function sendToCandidates(entries: Candidate[]): number {
  syncBasket();
  const have: Record<string, true> = Object.fromEntries(basket.items.map((c) => [normTerm(c.item), true]));
  let added = 0;
  for (const e of entries) {
    if (have[normTerm(e.item)]) continue;
    have[normTerm(e.item)] = true;
    basket.items.push(e);
    added++;
  }
  persist();
  messages.say(t(added ? 'cand.sent' : 'cand.already', { n: added }), added ? 'ok' : undefined);
  return added;
}

export function removeCandidates(items: string[]): void {
  const gone = items.map(normTerm);
  basket.items = basket.items.filter((c) => !gone.includes(normTerm(c.item)));
  persist();
}

/** Accept: the *Add as candidate for…* picker opens, to add the word as a candidate translation of an entry. */
export function accept(c: Candidate): void {
  if (termAction() === 'candidate') openCandidateFor(c.item);
}

/** `in_termbase` / `dropped` of the basket's terms as of now. */
export async function flagsFor(items: string[]): Promise<Flagged[]> {
  const id = corpusStore.currentId;
  if (id === null || !items.length) return [];
  try {
    return await post<Flagged[]>(`/api/corpora/${id}/term-status`, { terms: items });
  } catch (err) {
    say(err);
    return [];
  }
}
