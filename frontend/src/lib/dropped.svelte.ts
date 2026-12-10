import { get } from './api';
import { STOPLIST_CHANGED } from './candidates.svelte';

/** A word on a project's stop list, and when it was dropped (SQLite UTC timestamp). */
export interface Rejection {
  term: string;
  created: string;
}

// Each corpus has its own list (a project has one per side), so one side's words never show under the other.
const lists = $state<Record<number, Rejection[]>>({});
const failed = $state<Record<number, boolean>>({});
// The last request made for each corpus: an older response is ignored.
const latest: Record<number, number> = {};

/**
 * Loads a corpus's dropped words. A failure keeps any list already held and says nothing: the screen reads
 * `droppedFailed`, and the rail's counts simply stay as they were.
 */
export async function loadDropped(corpusId: number): Promise<void> {
  const n = (latest[corpusId] = (latest[corpusId] ?? 0) + 1);
  try {
    const list = await get<Rejection[]>(`/api/corpora/${corpusId}/rejections`);
    if (latest[corpusId] !== n) return;
    lists[corpusId] = list;
    failed[corpusId] = false;
  } catch {
    if (latest[corpusId] === n) failed[corpusId] = true;
  }
}

/** The corpus's dropped words; undefined until they have been loaded once. */
export const droppedWords = (corpusId: number | null): Rejection[] | undefined =>
  corpusId === null ? undefined : lists[corpusId];

/** True when the last load of the corpus's list failed. */
export const droppedFailed = (corpusId: number | null): boolean => corpusId !== null && (failed[corpusId] ?? false);

if (typeof window !== 'undefined') {
  // The event does not say whose list changed: reload every one asked for.
  window.addEventListener(STOPLIST_CHANGED, () => {
    for (const id of Object.keys(latest)) void loadDropped(Number(id));
  });
}
