import { ApiError, del, get, patch, post } from './api';
import { t } from './i18n';
import type {
  CompareRow,
  ConcordanceResult,
  DomainVerdict,
  JoinResult,
  TermEntry,
  TranslationCandidate,
  TranslationEntry,
  Worklist,
} from './types';

/** The server's side of a project's termbase concepts: their translations, measured in the Target corpus, and synonyms. */

export type WorkFilter = 'open' | 'all';

/** Every termbase status, superseded included, so a stored one is shown as it is. */
export const TRANSLATION_STATUSES = ['candidate', 'approved', 'admitted', 'forbidden', 'superseded'] as const;

/** At most this many candidates per entry (the server refuses the next one), and per comparison. */
export const MAX_CANDIDATES = 10;

/** Whether the server will compare a translation: it refuses a whole request over one longer than 200 characters. */
export const comparable = (term: string): boolean => [...term].length <= 200;

/** Lines shown for one candidate. */
export const LINES = 20;

const base = (project: number) => `/api/projects/${project}/translations`;

export const loadWorklist = (project: number, filter: WorkFilter) => get<Worklist>(base(project), { filter });

/** Every entry of the termbase, unordered, without the search of the Source texts: quick enough to pick from. */
export const loadEntries = async (project: number): Promise<TermEntry[]> =>
  (await get<{ items: TermEntry[] }>(`${base(project)}/entries`)).items;

/** The worklist's totals alone (settled of all entries) and every translation, without the search of the Source texts. */
export const loadProgress = (project: number) =>
  get<Pick<Worklist, 'settled' | 'total'> & { used: string[] }>(`${base(project)}/progress`);

export const loadEntry = (project: number, concept: number) => get<TranslationEntry>(`${base(project)}/${concept}`);

export const compare = async (project: number, candidates: string[]): Promise<CompareRow[]> =>
  candidates.length
    ? (await post<{ rows: CompareRow[] }>(`/api/projects/${project}/compare`, { candidates })).rows
    : [];

/** Measures any number of translations, `MAX_CANDIDATES` a request, one request after another. */
export async function targetHits(
  project: number,
  terms: string[],
  onrows: (rows: CompareRow[]) => void,
): Promise<void> {
  for (let i = 0; i < terms.length; i += MAX_CANDIDATES) {
    onrows(await compare(project, terms.slice(i, i + MAX_CANDIDATES)));
  }
}

/** The server's coded refusals of a candidate or a synonym, said in the interface language. */
const REFUSALS: Record<string, string> = {
  candidate_exists: 'tr.refused.exists',
  too_many_candidates: 'tr.refused.tooMany',
  term_exists: 'tr.refused.inTermbase',
  synonym_exists: 'tr.refused.synonym',
  one_term: 'tr.refused.oneTerm',
};

/** What to say when adding a candidate or changing synonyms failed: a known refusal in the interface language, else the server's text. */
export function candidateError(err: unknown): string {
  const key = err instanceof ApiError ? REFUSALS[err.code] : undefined;
  if (key) return t(key, { n: MAX_CANDIDATES });
  return err instanceof Error ? err.message : String(err);
}

export const addCandidate = (project: number, concept: number, candidate: string) =>
  post<TranslationCandidate>(`${base(project)}/${concept}/candidates`, { candidate });

export const removeCandidate = (project: number, concept: number, termId: number) =>
  del(`${base(project)}/${concept}/candidates/${termId}`);

/** Stores one translation's status at once, with its evidence; answers the concept's translations. */
export const setStatus = (project: number, concept: number, termId: number, status: string) =>
  patch<{ candidates: TranslationCandidate[] }>(`${base(project)}/${concept}/candidates/${termId}`, { status });

/** Joins the concepts `others` into `concept` as synonyms. */
export const joinConcepts = (project: number, concept: number, others: number[]) =>
  post<JoinResult>(`${base(project)}/${concept}/join`, { concept_ids: others });

/** Gives the concept another source term, joining the concepts that already have it. */
export const addSynonym = (project: number, concept: number, srcTerm: string) =>
  post<JoinResult>(`${base(project)}/${concept}/synonyms`, { src_term: srcTerm });

/** Takes a source term and its translations out of the concept, into a new one. */
export const separateTerm = (project: number, concept: number, srcTerm: string) =>
  post<{ concept_id: number }>(`${base(project)}/${concept}/separate`, { src_term: srcTerm });

/** Undoes a join, given its `undo` rows. */
export const restoreConcepts = (project: number, rows: JoinResult['undo']) =>
  post<void>(`${base(project)}/restore`, { rows });

/** A query that counts one of an entry's source terms. */
export interface SourceQuery {
  term: string;
  query: string;
  hits: number;
}

export const sourceQueries = async (project: number, concept: number): Promise<SourceQuery[]> =>
  (await get<{ queries: SourceQuery[] }>(`${base(project)}/${concept}/source-queries`)).queries;

/** The first lines of a counted query (read on lemmas) in a corpus. */
export const candidateLines = (corpus: number, query: string) =>
  get<ConcordanceResult>(`/api/corpora/${corpus}/concordance`, { q: query, unit: 'lemma', limit: LINES });

/** A sentence of the Target corpus containing a counted query, or ''. */
export const targetExample = async (corpus: number, query: string): Promise<string> =>
  (await get<{ sentence: string }[]>(`/api/corpora/${corpus}/examples`, { q: query, unit: 'lemma', limit: 1 }))[0]
    ?.sentence ?? '';

/** The i18n key of a domain verdict. */
export const verdictKey = (d: DomainVerdict): string =>
  ({
    domain: 'tr.verdict.domain',
    general: 'tr.verdict.general',
    'not found': 'tr.verdict.notFound',
    'no base corpus': 'tr.verdict.noBase',
    'not counted': 'tr.verdict.notCounted',
  })[d];
