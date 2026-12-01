// Minimal shapes of the API responses the UI reads (see src/corpora/main.py).

import type { TermMark } from "./highlight";

/** A translation job: a fixed language pair and its two corpora (GET /api/projects). */
export interface Project {
  id: number;
  name: string;
  notes: string;
  src_lang: string;
  tgt_lang: string;
  /** The Source side: the texts to translate. */
  source_corpus_id: number;
  /** The Target side: target-language reference documents. */
  target_corpus_id: number;
  source_docs: number;
  source_tokens: number;
  target_docs: number;
  target_tokens: number;
  terms: number;
  terms_approved: number;
  terms_candidate: number;
}

/** Which side of its project a corpus is; null for base corpora. */
export type Side = 'source' | 'target';

export interface Corpus {
  id: number;
  name: string;
  lang: string;
  project_id: number | null;
  is_reference: number;
  role: Side | null;
  docs: number;
  tokens: number;
}

export type Languages = Record<string, string>;

export interface CatalogEntry {
  code: string;
  name: string;
  sizes: string[];
  tesseract: string;
  added: boolean;
}

export type InstallState = 'idle' | 'installing' | 'failed';

export interface LanguageSetting {
  code: string;
  name: string;
  model_size: string | null;
  tesseract: string;
  corpus_count: number;
  model: { name: string | null; version: string | null; size: string | null; small: boolean; state: InstallState; message: string };
  ocr: { engine: boolean; tesseract: string; available: boolean; state: InstallState; message: string };
}

export interface ParallelInfo {
  documents: number;
  segments: number;
  partners: { id: number; name: string; lang: string }[];
}

export interface Facets {
  tags: { tag: string; docs: number }[];
  text_types: { text_type: string; docs: number }[];
  date_min: string;
  date_max: string;
}

export interface ScopeInfo {
  filtered: boolean;
  docs: number;
  words: number;
  total_docs: number;
  total_words: number;
}

export interface Doc {
  id: number;
  title: string;
  source: string;
  kind: string;
  text_type: string;
  doc_date: string;
  author: string;
  n_tokens: number;
  pipeline: string;
  lang_check: string;
  added: string;
  segmented: number;
  pair_doc_id: number | null;
  chars: number;
  tags: string[];
  stale: boolean;
}

export interface Job {
  id: number;
  corpus_id: number;
  kind: string;
  label: string;
  status: "queued" | "running" | "done" | "error" | string;
  progress: number;
  error: string;
  code: string;
  result: Record<string, unknown>;
}

/** One older document a new text is too similar to (the `result` of a job that failed with code `near_duplicate`). */
export interface NearDupMatch {
  id: number;
  title: string;
  source: string;
  added: string;
  similarity: number;
  units: number;
  shared_units: number;
  changed: string[];
}

/** GET /api/corpora/{id}/near-duplicates */
export interface NearDupDoc {
  id: number;
  title: string;
  source: string;
  added: string;
  n_tokens: number;
}
export interface NearDupReport {
  threshold: number;
  documents: number;
  fingerprinted_now: number;
  pairs: { a: NearDupDoc; b: NearDupDoc; similarity: number }[];
}

/** /frequency (array) */
export interface FrequencyRow {
  item: string;
  in_termbase?: string;
  dropped?: boolean;
  pos: string;
  freq: number;
  per_million: number;
  docs: number;
  docs_pct: number;
  ref_freq?: number;
  ref_per_million?: number;
}

/** /concordance returns { total, lines } */
export interface ConcordanceLine {
  /** Token positions of the matched words (the hit, for the document viewer). */
  matches?: number[];
  doc_id: number;
  doc: string;
  pos: number;
  left: string;
  node: string;
  right: string;
}
export interface ConcordanceResult {
  total: number;
  lines: ConcordanceLine[];
  /** advanced searches only: the query in words, and whether the hit cap cut the list short */
  parsed?: string;
  capped?: boolean;
}

/** /api/query/explain: the query in words, or the message and 1-based character position of a mistake */
export type QueryExplanation =
  | { ok: true; parsed: string }
  | { ok: false; error: string; position: number | null };

/** /bilingual returns { total, lines } with the aligned segment */
export interface BilingualLine extends ConcordanceLine {
  source: string;
  target: string;
  /** Character offsets into `source`: the hit itself. */
  source_marks?: { start: number; end: number }[];
  /** Character offsets into `target`: the likely equivalent (`guess` = statistical, else a termbase term). */
  target_marks?: {
    start: number;
    end: number;
    score: number;
    guess: boolean;
  }[];
  /** Termbase hits and forbidden translations (offsets into `source` / `target`). */
  source_terms?: TermMark[];
  target_terms?: TermMark[];
}
export interface BilingualResult {
  total: number;
  lines: BilingualLine[];
  parsed?: string;
  capped?: boolean;
}
/** A concordance line from either endpoint; `source`/`target` only in bilingual results. */
export type ConcLine = ConcordanceLine &
  Partial<
    Pick<
      BilingualLine,
      | "source"
      | "target"
      | "source_marks"
      | "target_marks"
      | "source_terms"
      | "target_terms"
    >
  > & {
    /** KWIC lines: termbase marks as offsets into `left`, `node`, `right`. */
    left_terms?: TermMark[];
    node_terms?: TermMark[];
    right_terms?: TermMark[];
  };

/** Result of POST /check-text. */
export interface CheckTextResult {
  lang: string;
  lines: { text: string; marks: TermMark[] }[];
  summary: { hits: number; forbidden: number };
}

export interface CollocationRow {
  item: string;
  in_termbase?: string;
  dropped?: boolean;
  pos: string;
  cooc: number;
  freq: number;
  docs: number;
  logdice: number;
  mi: number;
  tscore: number;
  ll: number;
  ref_freq?: number;
  ref_per_million?: number;
}
/** /dispersion: where a query occurs across the documents. */
export interface DispersionMark {
  pos: number;
  span: number;
  /** relative position in the document, 0 to 1 */
  at: number;
}
export interface DispersionDoc {
  doc_id: number;
  title: string;
  words: number;
  length: number;
  hits: number;
  per_million: number;
  marks: DispersionMark[];
}
export interface DispersionResult {
  total: number;
  range: number;
  docs: DispersionDoc[];
  parsed?: string;
  capped?: boolean;
}
/** /collocations returns { node_freq, corpus_size, rows } */
export interface CollocationResult {
  node_freq: number;
  corpus_size: number;
  rows: CollocationRow[];
}

/** /ngrams (array) */
export interface NgramRow {
  item: string;
  in_termbase?: string;
  dropped?: boolean;
  freq: number;
  docs: number;
}

/** /keyness (array) */
export interface KeynessRow {
  item: string;
  in_termbase?: string;
  dropped?: boolean;
  pos: string;
  freq: number;
  ref_freq: number;
  per_million: number;
  ref_per_million: number;
  log_ratio: number;
  ll: number;
  docs: number;
  /** Only when the request had both_directions. */
  direction?: "over" | "under";
}

export interface EquivalentRow {
  item: string;
  pos: string;
  cooc: number;
  node_segments: number;
  target_segments: number;
  dice: number;
  logdice: number;
}
/** /equivalents returns { node_segments, rows } */
export interface EquivalentsResult {
  node_segments: number;
  rows: EquivalentRow[];
}

/** /examples (array) */
/** An entry whose source term has the same lemmas as the one being typed (GET /api/terms/lemma-matches). */
export interface LemmaMatch {
  id: number;
  src_term: string;
  tgt_term: string;
  status: string;
  concept_id: number | null;
}

export interface LemmaMatches {
  /** The lemma form of a single inflected word ("paredes" -> "pared"), else null. */
  lemma: string | null;
  matches: LemmaMatch[];
}

export interface Example {
  sentence: string;
  doc: string;
  doc_id: number;
}

/** /terms (array); columns of the terms table plus the project name */
export interface Term {
  id: number;
  project_id: number | null;
  project: string | null;
  src_lang: string;
  tgt_lang: string;
  src_term: string;
  tgt_term: string;
  pos: string;
  status: string;
  domain: string;
  definition: string;
  notes: string;
  context: string;
  context_source: string;
  /** An example sentence in the target language. */
  tgt_context: string;
  origin: string;
  /** Rows with the same concept id are synonyms of one concept. */
  concept_id?: number | null;
  src_gender?: string;
  src_number?: string;
  tgt_gender?: string;
  tgt_number?: string;
  src_note?: string;
  tgt_note?: string;
  /** Last change (SQLite CURRENT_TIMESTAMP, UTC). */
  updated?: string;
}

/** Job analysis report (GET /api/jobs/{id}/result; see src/corpora/jobanalysis.py). */
export interface JobSummary {
  words: number;
  content_words: number;
  distinct_lemmas: number;
  sentences: number;
  language_check: "ok" | "uncertain" | "mismatch" | string;
  corpus_words: number;
  corpus_filtered: boolean;
  min_corpus_freq: number;
  min_job_freq: number;
  coverage_tokens_pct: number;
  coverage_seen_pct: number;
  coverage_types_pct: number;
  uncovered_types: number;
  termbase_terms_found: number;
  termbase_size: number;
  /** "base" when the key terms are ranked against a base corpus. */
  reference: "base" | null;
  /** Only when asked for: how much of the text the aligned documents already translate. */
  leverage?: JobLeverage | null;
}
export interface JobLeverage {
  segments: number;
  words: number;
  covered_pct: number;
  truncated: boolean;
  bands: Record<string, { segments: number; words: number }>;
}
/** GET /related: statistical neighbours of a lemma, from the corpus and/or the spaCy model vectors. */
export interface RelatedRow {
  item: string;
  pos: string;
  similarity: number;
  freq: number | null;
}
export interface RelatedSource {
  trained?: boolean;
  available?: boolean;
  name?: string | null;
  known?: boolean;
  small?: boolean;
  tokens?: number;
  vocabulary?: number;
  reason?: string;
}
export interface RelatedResult {
  query: string;
  sources: { corpus?: RelatedSource; model?: RelatedSource };
  related: { corpus?: RelatedRow[]; model?: RelatedRow[] };
}
/** POST /segment-lookup */
export interface LookupMatch {
  doc_id: number;
  doc: string;
  seg: number;
  pos: number;
  span: number;
  percent: number;
  band: string;
  exact: boolean;
  numbers_differ: boolean;
  only_numbers_differ: boolean;
  source: string;
  target: string;
  diff: { text: string; kind: "same" | "extra" | "missing"; sp: boolean }[];
}
export interface LookupResult {
  query_words: number;
  found: number;
  matches: LookupMatch[];
}
export interface JobTranslation {
  id: number;
  term: string;
  status: "candidate" | "approved" | "forbidden" | string;
}
export interface JobKnownTerm {
  item: string;
  occurrences: number;
  example: string;
  translations: JobTranslation[];
  ids: number[];
}
export interface JobGap {
  item: string;
  pos: string;
  job_freq: number;
  corpus_freq: number;
  /** Approved translation, "(candidate)" or "". */
  termbase: string;
  /** Status of the termbase entry with this term ("" = none), and whether it is on the stop list. */
  in_termbase?: string;
  dropped?: boolean;
}
export interface JobKeyTerm extends JobGap {
  base_per_million: number | null;
  log_ratio: number | null;
  ll: number | null;
}
export interface JobPhrase {
  item: string;
  job_freq: number;
  corpus_freq: number;
  words: number;
  in_termbase?: string;
  dropped?: boolean;
}
/** A saved report in GET /api/corpora/{id}/reports. */
export interface SavedReport {
  id: number;
  title: string;
  source: string;
  created: string;
  has_text: boolean;
  words: number | null;
  coverage_tokens_pct: number | null;
  gaps: number | null;
  terms_found: number | null;
}
export interface JobReport {
  /** Present when the report was opened from the saved reports. */
  report_id?: number;
  title?: string;
  has_text?: boolean;
  summary: JobSummary;
  key_terms: JobKeyTerm[];
  gaps: JobGap[];
  known_terms: JobKnownTerm[];
  phrases: JobPhrase[];
}

/** A row's flag in the termbase check of a validation; `not settled` is an entry without an approved translation. */
export type ValidationFlag = 'forbidden used' | 'missing' | 'mixed' | 'as expected' | 'not settled';
/** One termbase entry (concept) found in the source text, and how the translation renders it. */
export interface ValidationRow {
  concept_id: number;
  src_term: string;
  source_count: number;
  approved: { term: string; count: number }[];
  /** Other translations found (0 occurrences are not listed); `other_concept`: approved for another entry found. */
  variants: { term: string; status: string; count: number; other_concept: boolean }[];
  flag: ValidationFlag;
}
/** A word or phrase of the translation with little or no evidence in the Target documents. */
export interface ValidationEvidence {
  item: string;
  words: number;
  target_hits: number;
  target_docs: number;
  note: 'rare' | 'not found' | 'not found as a phrase' | string;
}
export type ValidationMarkKind = 'term' | 'forbidden' | 'variant';
/** A paragraph of the translation with the marks of the entries found (offsets into `text`). */
export interface ValidationParagraph {
  text: string;
  /** `kinds`: what the mark is to each of its concepts (by concept id). */
  marks: { start: number; end: number; concepts: number[]; kinds: Record<number, ValidationMarkKind> }[];
}
/** GET /api/jobs/{id}/result of a validation, or a saved one (then without highlights). */
export interface ValidationReport {
  kind: 'validation';
  summary: Record<ValidationFlag, number>;
  rows: ValidationRow[];
  evidence: { empty_target: boolean; items: ValidationEvidence[] };
  highlights: ValidationParagraph[];
  source_label: string;
  translation_label: string;
  /** The word count of a pasted source passage (null for a document; absent on older reports). */
  source_words?: number | null;
  /** True when the translation was pasted (absent on older reports). */
  translation_pasted?: boolean;
  /** Present when the report was opened from the saved reports. */
  report_id?: number;
  title?: string;
  source?: string;
  created?: string;
  has_text?: boolean;
  /** False on a saved report: its text was never stored. */
  text_kept?: boolean;
}
/** A saved validation in GET /api/corpora/{id}/reports?kind=validation. */
export interface SavedValidation {
  id: number;
  title: string;
  source: string;
  created: string;
  summary: Record<ValidationFlag, number>;
  source_label: string;
  translation_label: string;
  source_words?: number | null;
  translation_pasted?: boolean;
}

/** GET /api/documents/{id}/context: metadata and the text around one hit. */
export interface DocContextBlock {
  n: number;
  text: string;
  hit: boolean;
  /** Aligned translation of this block (aligned documents only). */
  pair: string;
  marks: { start: number; end: number }[];
}
export interface DocContext {
  document: {
    id: number;
    corpus_id: number;
    title: string;
    source: string;
    kind: string;
    author: string;
    date: string;
    text_type: string;
    tags: string[];
    tokens: number;
    aligned: boolean;
    /** The text was edited and can go back to the one before the last edit. */
    can_revert?: boolean;
  };
  blocks: DocContextBlock[];
  more_before: boolean;
  more_after: boolean;
}

/** A page of a whole document to read: paragraphs, or aligned segments with their translations. */
export interface DocBlocks {
  document: DocContext['document'];
  blocks: { n: number; text: string; pair: string }[];
  /** The number of blocks in the whole document. */
  total: number;
}

// ── Translations bench ──

/** What names a termbase concept on the bench: its first source term and the others. */
export interface TranslationHeader {
  concept_id: number;
  src_term: string;
  synonyms: string[];
  pos: string;
  src_gender: string;
}

/** A row of the Translations worklist: a concept, its hits in the Source corpus and how far it is. */
export interface WorklistItem extends TranslationHeader {
  source_hits: number;
  source_docs: number;
  /** Distinct translations of the concept (any status). */
  candidates: number;
  /** One of its translations is approved. */
  settled: boolean;
}

export interface Worklist {
  /** Over all the project's concepts, whatever the filter. */
  settled: number;
  total: number;
  items: WorklistItem[];
}

/** The domain signal of a candidate: against the target language's base corpus. */
export type DomainVerdict = "domain" | "general" | "not found" | "no base corpus";

/** The evidence stored on a candidate when the entry was last saved. */
export interface CandidateEvidence {
  hits: number;
  docs: number;
  total_docs: number;
  per_million: number;
  domain: DomainVerdict;
  measured: string;
}

/** A candidate translation of an entry (a termbase row of the concept). */
export interface TranslationCandidate {
  id: number;
  tgt_term: string;
  status: string;
  tgt_context: string;
  evidence: CandidateEvidence | null;
}

export interface TranslationEntry {
  entry: TranslationHeader & { source_hits: number; source_docs: number; example: string };
  candidates: TranslationCandidate[];
}

/** One candidate measured in the Target corpus; `base_form` is the query that was counted. */
export interface CompareRow {
  candidate: string;
  base_form: string;
  hits: number;
  per_million: number;
  docs: number;
  total_docs: number;
  /** Its part (0..1) of all the candidates' hits. */
  share: number;
  domain: DomainVerdict;
}

/** A hand correction of spaCy's lemma for a word form ('' upos = any part of speech). */
export interface LemmaFix {
  form: string;
  upos: string;
  lemma: string;
  added?: string;
  /** Stored tokens it applies to. */
  tokens?: number;
}

/** A word form of a corpus with its stored lemma and the correction that gave it, if any. */
export interface LemmaForm {
  form: string;
  upos: string;
  lemma: string;
  freq: number;
  rule: LemmaFix | null;
}
