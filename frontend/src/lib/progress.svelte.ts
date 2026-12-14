import { corpusStore } from './corpus.svelte';
import type { StepId } from './nav';
import { projectOf, reloadProjects } from './projects.svelte';
import { TERM_SAVED } from './term.svelte';
import { loadProgress } from './translations.svelte';
import type { Worklist } from './types';

/**
 * The working project's termbase totals (the worklist's) and translations. Feeds the rail's step marks and tree, and
 * the termbase progress in the header.
 */
export const progressStore = $state<{
  settled: number;
  total: number;
  /** The project's translations: a word of *Target terms* among them is no longer waiting. */
  used: string[];
  /** True once the totals are the working project's. */
  loaded: boolean;
}>({ settled: 0, total: 0, used: [], loaded: false });

const projectId = (): number | null => corpusStore.current?.project_id ?? null;

function clear(): void {
  progressStore.settled = 0;
  progressStore.total = 0;
  progressStore.used = [];
  progressStore.loaded = false;
}

let seq = 0;
// Bumped when the Termbase hands over newer totals: a reload in flight then keeps those, and sets only the rest.
let totalsSeq = 0;

/** Reloads the working project's progress (stale responses dropped). A failed load says nothing and keeps the marks. */
export async function reloadProgress(): Promise<void> {
  const n = ++seq;
  const totalsAt = totalsSeq;
  const project = projectId();
  if (project === null) {
    clear();
    return;
  }
  try {
    const list = await loadProgress(project);
    if (n !== seq) return;
    if (totalsAt === totalsSeq) {
      progressStore.settled = list.settled;
      progressStore.total = list.total;
      progressStore.used = list.used ?? [];
    }
    progressStore.loaded = true;
  } catch {
    // The marks stay as they were.
  }
}

/** A screen loaded the worklist and the entries (the Termbase): its totals and translations are the latest (no request needed). */
export function noteWorklist(project: number, list: Pick<Worklist, 'settled' | 'total'>, used: string[]): void {
  if (project !== projectId()) return;
  totalsSeq++; // a reload in flight predates these totals
  progressStore.settled = list.settled;
  progressStore.total = list.total;
  progressStore.used = used;
  progressStore.loaded = true;
}

/**
 * Whether a step of the job is done: 1 once the Source side has a document, 2 once the
 * termbase has an entry and every entry is settled; 3 never (validating is repeated, not finished).
 */
export function stepDone(step: StepId): boolean {
  switch (step) {
    case 'texts':
      return (projectOf(corpusStore.current)?.source_docs ?? 0) >= 1;
    case 'termbase':
      return progressStore.loaded && progressStore.total >= 1 && progressStore.settled === progressStore.total;
    default:
      return false;
  }
}

/**
 * Keeps the progress current: on a project change, after a term is saved, and when the project's documents change
 * (an import or a removal reloads the corpus list: the project counts are then reloaded too). Returns the cleanup.
 */
export function watchProgress(): () => void {
  const onTermSaved = () => void reloadProgress();
  window.addEventListener(TERM_SAVED, onTermSaved);

  let lastProject: number | null | undefined;
  let lastDocs: string | null = null;
  const stop = $effect.root(() => {
    $effect(() => {
      const project = projectId();
      if (project === lastProject) return;
      // Another project's marks never show while this one's load: a first load keeps what is there.
      if (lastProject !== undefined) clear();
      lastProject = project;
      lastDocs = null;
      void reloadProgress();
    });
    $effect(() => {
      const project = projectId();
      if (project === null) return;
      const sides = corpusStore.list.filter((c) => c.project_id === project && c.role);
      const docs = sides.map((c) => `${c.role}:${c.docs}:${c.tokens}`).sort().join(',');
      if (lastDocs !== null && docs !== lastDocs) reloadProjects().catch(() => {});
      lastDocs = docs;
    });
  });
  return () => {
    window.removeEventListener(TERM_SAVED, onTermSaved);
    stop();
  };
}
