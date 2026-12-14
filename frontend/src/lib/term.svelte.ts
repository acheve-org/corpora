import { get, patch, post } from './api';
import { corpusStore, scopeParams, termAction } from './corpus.svelte';
import { t } from './i18n';
import { messages, type MessageAction } from './messages.svelte';
import { hrefFor } from './routes';
import { projectOf } from './projects.svelte';
import type { Example, Languages, LemmaMatches } from './types';

export interface TermDraft {
  src_term: string;
  tgt_term: string;
  status: 'candidate' | 'approved' | 'admitted' | 'superseded' | 'forbidden';
  pos: string;
  domain: string;
  definition: string;
  notes: string;
  context: string;
  context_source: string;
  /** An example sentence with the translation, in the target language. */
  tgt_context: string;
  src_gender: string;
  src_number: string;
  src_note: string;
  tgt_gender: string;
  tgt_number: string;
  tgt_note: string;
}

/** Where a new term goes: the project, in its language pair. */
export interface TermContext {
  project_id: number;
  src_lang: string;
  tgt_lang: string;
  origin: string;
  /** Adding a synonym: the concept the new row joins. */
  concept_id?: number;
}

export interface OpenTermArgs {
  /** Set to edit an existing termbase entry (saved with PATCH); no corpus is needed then. */
  id?: number;
  source: string;
  status?: TermDraft['status'];
  domain?: string;
  definition?: string;
  notes?: string;
  /** Edit mode: the entry's own language pair. */
  srcLang?: string;
  tgtLang?: string;
  /** spaCy UPOS (NOUN, VERB...) or a termbase POS value. */
  pos?: string;
  origin?: string;
  target?: string;
  example?: string;
  exampleSource?: string;
  /** The target example sentence. */
  tgtExample?: string;
  /** Add a row to this concept (a source synonym or another translation); needs `srcLang`, `tgtLang`, `projectId`. */
  conceptId?: number;
  projectId?: number;
  srcGender?: string;
  srcNumber?: string;
  srcNote?: string;
  tgtGender?: string;
  tgtNumber?: string;
  tgtNote?: string;
}

/** UPOS tag -> termbase part of speech (as the old UI). */
const POS_MAP: Record<string, string> = {
  NOUN: 'noun',
  VERB: 'verb',
  AUX: 'verb',
  ADJ: 'adjective',
  ADV: 'adverb',
  PROPN: 'properNoun',
};
export const TERM_POS = ['noun', 'verb', 'adjective', 'adverb', 'properNoun', 'other'];
/** TBX-Basic grammaticalGender values; number has no TBX-Basic category (CSV and Excel only). */
export const GENDERS = ['masculine', 'feminine', 'neuter', 'other'];
export const NUMBERS = ['singular', 'plural', 'dual', 'mass', 'other'];

/** The termbase part of speech of a UPOS tag or a termbase value; '' for anything else. */
const termPos = (pos = ''): string => POS_MAP[pos] ?? (TERM_POS.includes(pos) ? pos : '');

const blank = (): TermDraft => ({
  src_term: '',
  tgt_term: '',
  status: 'candidate',
  pos: '',
  domain: '',
  definition: '',
  notes: '',
  context: '',
  context_source: '',
  tgt_context: '',
  src_gender: '',
  src_number: '',
  src_note: '',
  tgt_gender: '',
  tgt_number: '',
  tgt_note: '',
});

// Not cached: the list changes when the user adds or removes a language.
async function loadLanguages(): Promise<Languages> {
  return get<Languages>('/api/languages');
}

export const termStore = $state<{
  open: boolean;
  draft: TermDraft;
  ctx: TermContext | null;
  langs: Languages;
  /** Id of the entry being edited; null when adding. */
  editingId: number | null;
  /** The edited entry's source term, translation and target example as opened (see `setTranslation`). */
  opened: { src_term: string; tgt_term: string; tgt_context: string };
  /** Distinct domains of the loaded termbase, offered as suggestions. */
  domains: string[];
  examples: Example[];
  examplesFor: string;
  /** Entries with the same source lemmas as the draft, and the draft's lemma form (see `checkLemma`). */
  lemma: LemmaMatches;
  saving: boolean;
}>({
  open: false,
  draft: blank(),
  ctx: null,
  langs: {},
  editingId: null,
  opened: { src_term: '', tgt_term: '', tgt_context: '' },
  domains: [],
  examples: [],
  examplesFor: '',
  lemma: { lemma: null, matches: [] },
  saving: false,
});

/** Opens the Add term dialog for the current project (or edits entry `args.id`), prefilled from `args`. */
export function openTerm(args: OpenTermArgs): void {
  const editing = args.id !== undefined;
  const synonym = args.conceptId !== undefined;
  // Editing, synonyms and a caller that names the project come from the Termbase, which is on both sides.
  const placed = editing || synonym || args.projectId !== undefined;
  const p = projectOf(corpusStore.current);
  // A new term from a word needs the project's source side.
  if (!placed && (!p || termAction() !== 'term')) {
    if (!p) messages.say(t('corpus.selectFirst'), 'err');
    return;
  }
  termStore.draft = {
    ...blank(),
    src_term: args.source,
    tgt_term: args.target ?? '',
    status: args.status ?? 'candidate',
    pos: termPos(args.pos),
    domain: args.domain ?? '',
    definition: args.definition ?? '',
    notes: args.notes ?? '',
    context: args.example ?? '',
    context_source: args.example ? (args.exampleSource ?? '') : '',
    tgt_context: args.tgtExample ?? '',
    src_gender: args.srcGender ?? '',
    src_number: args.srcNumber ?? '',
    src_note: args.srcNote ?? '',
    tgt_gender: args.tgtGender ?? '',
    tgt_number: args.tgtNumber ?? '',
    tgt_note: args.tgtNote ?? '',
  };
  termStore.editingId = args.id ?? null;
  termStore.opened = { src_term: args.source, tgt_term: args.target ?? '', tgt_context: args.tgtExample ?? '' };
  termStore.ctx = placed
    ? {
        project_id: args.projectId ?? p?.id ?? 0,
        src_lang: args.srcLang ?? p?.src_lang ?? '',
        tgt_lang: args.tgtLang ?? p?.tgt_lang ?? '',
        origin: args.origin ?? 'manual',
        ...(synonym ? { concept_id: args.conceptId } : {}),
      }
    : { project_id: p!.id, src_lang: p!.src_lang, tgt_lang: p!.tgt_lang, origin: args.origin ?? 'manual' };
  termStore.examples = [];
  termStore.examplesFor = '';
  termStore.lemma = { lemma: null, matches: [] };
  termStore.open = true;
  checkLemma();
  // Only for the language names in the header.
  loadLanguages()
    .then((l) => {
      termStore.langs = l;
    })
    .catch((err) => messages.say(err instanceof Error ? err.message : String(err), 'err'));
  if (!editing) findExamples(true);
}

/** Whole sentences with the source term, as example candidates. `quiet` swallows errors. */
export async function findExamples(quiet = false): Promise<void> {
  const q = termStore.draft.src_term.trim();
  const id = corpusStore.currentId;
  if (!q || id === null) return;
  try {
    const ex = await get<Example[]>(`/api/corpora/${id}/examples`, {
      q,
      unit: q.includes(' ') ? 'form' : 'lemma',
      limit: 5,
      ...scopeParams(),
    });
    if (termStore.draft.src_term.trim() !== q) return; // the user kept typing
    termStore.examples = ex ?? [];
    termStore.examplesFor = quiet && !termStore.examples.length ? '' : q;
  } catch (err) {
    if (!quiet) messages.say(err instanceof Error ? err.message : String(err), 'err');
  }
}

let lemmaTimer: ReturnType<typeof setTimeout> | undefined;

/** Looks up (debounced) the project's entries with the same source lemmas as the draft ("paredes" finds "pared"). */
export function checkLemma(): void {
  clearTimeout(lemmaTimer);
  const q = termStore.draft.src_term.trim();
  const ctx = termStore.ctx;
  if (!q || !ctx?.project_id) {
    termStore.lemma = { lemma: null, matches: [] };
    return;
  }
  lemmaTimer = setTimeout(async () => {
    try {
      const got = await get<LemmaMatches>('/api/terms/lemma-matches', {
        project_id: ctx.project_id,
        src_term: q,
        ...(termStore.editingId !== null ? { exclude_id: termStore.editingId } : {}),
      });
      if (termStore.draft.src_term.trim() !== q) return; // the user kept typing
      termStore.lemma = got ?? { lemma: null, matches: [] };
    } catch {
      termStore.lemma = { lemma: null, matches: [] }; // a hint only: never in the way of saving
    }
  }, 300);
}

/** Replaces the draft's source term with its lemma form. */
export function useLemma(): void {
  const lemma = termStore.lemma.lemma;
  if (!lemma) return;
  termStore.draft.src_term = lemma;
  checkLemma();
}

export function useExample(x: Example): void {
  termStore.draft.context = x.sentence;
  termStore.draft.context_source = x.doc;
}

const sameWord = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/**
 * Sets the draft's translation. Editing, the target example belongs to the word opened (the server clears it when
 * the translation changes): another word empties the field, the same word again (any case) brings the example back
 * when the field is still empty. So what the dialog shows is what is saved.
 */
export function setTranslation(value: string): void {
  const d = termStore.draft;
  const o = termStore.opened;
  if (termStore.editingId !== null && o.tgt_context) {
    const was = sameWord(d.tgt_term, o.tgt_term);
    const now = sameWord(value, o.tgt_term);
    if (was && !now && d.tgt_context === o.tgt_context) d.tgt_context = '';
    else if (!was && now && !d.tgt_context) d.tgt_context = o.tgt_context;
  }
  d.tgt_term = value;
}

/** Fired on `window` after a term was added or updated, so open lists can reload; `detail.src_term` is its word. */
export const TERM_SAVED = 'term-saved';

const termSaved = (src_term: string) => window.dispatchEvent(new CustomEvent(TERM_SAVED, { detail: { src_term } }));

/** The saved message's *Translate now* link to a new entry. */
const translateNow = (concept: number | null | undefined): MessageAction | undefined =>
  concept == null
    ? undefined
    : { label: t('term.translateNow'), href: hrefFor('termbase', { concept: String(concept) }) };

type Saved = { id: number; concept_id: number | null };

// Words `addTerm` is saving: a second click on the same row must not save them twice.
// eslint-disable-next-line svelte/prefer-svelte-reactivity -- bookkeeping, nothing renders from it
const adding = new Set<string>();

/**
 * Adds a word to the project's termbase at once, as a candidate with no translation (the analysis tables' *+ Term*:
 * no dialog). Only on the Source side; returns true when the entry was saved.
 */
export async function addTerm(args: { source: string; pos?: string; origin: string }): Promise<boolean> {
  const p = projectOf(corpusStore.current);
  if (!p || termAction() !== 'term' || adding.has(args.source)) return false;
  adding.add(args.source);
  try {
    const saved = await post<Saved>('/api/terms', {
      project_id: p.id,
      src_term: args.source,
      tgt_term: '',
      status: 'candidate',
      pos: termPos(args.pos),
      origin: args.origin,
    });
    messages.say(t('term.saved'), 'ok', translateNow(saved?.concept_id));
    termSaved(args.source);
    return true;
  } catch (err) {
    messages.say(err instanceof Error ? err.message : String(err), 'err');
    return false;
  } finally {
    adding.delete(args.source);
  }
}

/** POSTs the draft (PATCHes it when editing); returns true on success (the dialog then closes). */
export async function saveTerm(): Promise<boolean> {
  const ctx = termStore.ctx;
  if (!ctx || termStore.saving) return false;
  const d = termStore.draft;
  const id = termStore.editingId;
  const body = { ...d, context_source: d.context.trim() ? d.context_source : '' };
  termStore.saving = true;
  try {
    // A new entry (not an edit, not a row joining a concept) offers to translate it at once.
    let action: MessageAction | undefined;
    if (id !== null) {
      await patch(`/api/terms/${id}`, body);
    } else {
      const saved = await post<Saved>('/api/terms', {
        ...body,
        project_id: ctx.project_id,
        origin: ctx.origin,
        ...(ctx.concept_id !== undefined ? { concept_id: ctx.concept_id } : {}),
      });
      if (ctx.concept_id === undefined) action = translateNow(saved?.concept_id);
    }
    messages.say(t(id !== null ? 'term.updated' : 'term.saved'), 'ok', action);
    termStore.open = false;
    termSaved(body.src_term);
    return true;
  } catch (err) {
    messages.say(err instanceof Error ? err.message : String(err), 'err');
    return false;
  } finally {
    termStore.saving = false;
  }
}
