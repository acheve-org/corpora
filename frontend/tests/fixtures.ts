import type { Project } from '../src/lib/types';

/** A Spanish → Italian project whose sides are corpora 1 (source) and 2 (target), unless overridden. */
export const project = (over: Partial<Project> = {}): Project => ({
  id: 7,
  name: 'Acme',
  notes: '',
  src_lang: 'es',
  tgt_lang: 'it',
  source_corpus_id: 1,
  target_corpus_id: 2,
  source_docs: 0,
  source_tokens: 0,
  target_docs: 0,
  target_tokens: 0,
  terms: 0,
  terms_approved: 0,
  terms_candidate: 0,
  ...over,
});
