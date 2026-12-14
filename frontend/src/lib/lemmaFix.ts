import { delJson, get, put } from './api';
import type { LemmaFix } from './types';

/** The parts of speech a correction can be limited to (spaCy's UPOS tags). */
export const UPOS = [
  'ADJ',
  'ADP',
  'ADV',
  'AUX',
  'CCONJ',
  'DET',
  'INTJ',
  'NOUN',
  'NUM',
  'PART',
  'PRON',
  'PROPN',
  'PUNCT',
  'SCONJ',
  'SYM',
  'VERB',
  'X',
];

const base = (lang: string) => `/api/languages/${encodeURIComponent(lang)}/lemma-fixes`;

export const listFixes = (lang: string) => get<LemmaFix[]>(base(lang));

/** Saves a correction; resolves to the number of stored words whose lemma changed. */
export const saveFix = async (lang: string, fix: LemmaFix): Promise<number> =>
  (await put<{ changed: number }>(base(lang), { form: fix.form, upos: fix.upos, lemma: fix.lemma })).changed;

/** Removes a correction; its words get spaCy's lemma back. Resolves to the number of words changed. */
export const removeFix = async (lang: string, fix: Pick<LemmaFix, 'form' | 'upos'>): Promise<number> =>
  (await delJson<{ changed: number }>(base(lang), { form: fix.form, upos: fix.upos })).changed;
