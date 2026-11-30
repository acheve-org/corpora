import { ApiError, del, get, post } from './api';
import { t } from './i18n';
import type {
  CompareRow,
  ConcordanceResult,
  DomainVerdict,
  TranslationCandidate,
  TranslationEntry,
  Worklist,
} from './types';

/** The Translations bench: a project's termbase entries to settle, and their candidates compared in the Target corpus. */

export type WorkFilter = 'open' | 'all';

/** Every termbase status, superseded included, so a stored one is shown as it is. */
export const TRANSLATION_STATUSES = ['candidate', 'approved', 'admitted', 'forbidden', 'superseded'] as const;

/** At most this many candidates per entry (the server refuses the next one). */
export const MAX_CANDIDATES = 10;

/** Lines of the selected candidate shown under the table. */
export const LINES = 20;

const base = (project: number) => `/api/projects/${project}/translations`;

export const loadWorklist = (project: number, filter: WorkFilter) => get<Worklist>(base(project), { filter });

/** The worklist's totals alone (settled of all entries), without the worklist's search of the Source texts. */
export const loadProgress = (project: number) =>
  get<Pick<Worklist, 'settled' | 'total'>>(`${base(project)}/progress`);

export const loadEntry = (project: number, concept: number) => get<TranslationEntry>(`${base(project)}/${concept}`);

export const compare = async (project: number, candidates: string[]): Promise<CompareRow[]> =>
  candidates.length ? (await post<{ rows: CompareRow[] }>(`/api/projects/${project}/compare`, { candidates })).rows : [];

/** The server's coded refusals of a candidate, said in the interface language. */
const REFUSALS: Record<string, string> = {
  candidate_exists: 'tr.refused.exists',
  too_many_candidates: 'tr.refused.tooMany',
  term_exists: 'tr.refused.inTermbase',
};

/** What to say when adding a candidate failed: a known refusal in the interface language, else the server's text. */
export function candidateError(err: unknown): string {
  const key = err instanceof ApiError ? REFUSALS[err.code] : undefined;
  if (key) return t(key, { n: MAX_CANDIDATES });
  return err instanceof Error ? err.message : String(err);
}

export const addCandidate = (project: number, concept: number, candidate: string) =>
  post<TranslationCandidate>(`${base(project)}/${concept}/candidates`, { candidate });

export const removeCandidate = (project: number, concept: number, termId: number) =>
  del(`${base(project)}/${concept}/candidates/${termId}`);

/** Stores the statuses (and the evidence, measured again); answers the next entry under `filter`. */
export const saveEntry = (project: number, concept: number, statuses: Record<number, string>, filter: WorkFilter) =>
  post<{ next: number | null }>(`${base(project)}/${concept}/save`, { statuses, filter });

/** The first lines of a candidate in the Target corpus (its counted query, read on lemmas). */
export const candidateLines = (targetCorpus: number, query: string) =>
  get<ConcordanceResult>(`/api/corpora/${targetCorpus}/concordance`, { q: query, unit: 'lemma', limit: LINES });

/** The i18n key of a domain verdict. */
export const verdictKey = (d: DomainVerdict): string =>
  ({ domain: 'tr.verdict.domain', general: 'tr.verdict.general', 'not found': 'tr.verdict.notFound', 'no base corpus': 'tr.verdict.noBase' })[d];
