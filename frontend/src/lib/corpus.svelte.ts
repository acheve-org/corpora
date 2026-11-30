import { get } from './api';
import { messages } from './messages.svelte';
import { SIDED_SCREENS } from './nav';
import { sideOf } from './projects.svelte';
import { parse } from './routes';
import type { Corpus, ParallelInfo, Side } from './types';

export const CORPUS_CHANGED = 'corpus-changed';

export interface Scope {
  tags: string;
  type: string;
  from: string;
  to: string;
}

const emptyScope = (): Scope => ({ tags: '', type: '', from: '', to: '' });

// The working corpus (a project's side) is remembered in localStorage, so a reload comes back to it.
const KEY = 'corpora.corpus';

function remembered(): number | null {
  try {
    const v = Number(localStorage.getItem(KEY));
    return Number.isInteger(v) && v > 0 ? v : null;
  } catch {
    return null; // storage unavailable: start from the first project
  }
}

function remember(id: number | null): void {
  try {
    if (id === null) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, String(id));
  } catch {
    // the choice just won't survive a reload
  }
}

interface CorpusStore {
  list: Corpus[];
  currentId: number | null;
  readonly current: Corpus | null;
  aligned: boolean;
  /** True once `aligned` reflects the current corpus (false while a load is in flight). */
  loaded: boolean;
  /** True when the last corpus list load failed. */
  failed: boolean;
  scope: Scope;
  reload: () => Promise<void>;
  select: (id: number | null) => Promise<void>;
  clearScope: () => void;
}

export const corpusStore: CorpusStore = $state<CorpusStore>({
  list: [],
  currentId: null,
  get current(): Corpus | null {
    return corpusStore.list.find((c) => c.id === corpusStore.currentId) ?? null;
  },
  aligned: false,
  loaded: false,
  failed: false,
  scope: emptyScope(),

  async reload() {
    // Intentionally fires no corpus-changed when the current corpus is kept: results stay valid.
    try {
      corpusStore.list = await get<Corpus[]>('/api/corpora');
      corpusStore.failed = false;
      const keep = corpusStore.list.some((c) => c.id === corpusStore.currentId);
      // On a fresh page, the side worked on before; otherwise the first project's source side.
      // Never a base corpus, nothing without a project.
      const saved = remembered();
      const savedSide = corpusStore.list.some((c) => c.id === saved && c.role);
      const fallback = savedSide ? saved : (corpusStore.list.find((c) => c.role === 'source')?.id ?? null);
      // A deep link with a side (`#/concordance?side=target`) goes straight to that side of the project.
      const chosen = keep ? corpusStore.currentId : fallback;
      const urlSide = routeSide();
      const target = (urlSide && sideOfProject(chosen, urlSide)) ?? chosen;
      if (target !== corpusStore.currentId) await corpusStore.select(target);
      else await loadAligned();
    } catch (err) {
      corpusStore.failed = true;
      throw err;
    } finally {
      corpusStore.loaded = true;
    }
  },

  async select(id) {
    const from = corpusStore.currentId;
    // A link offered for the previous project (*Translate now*, *Open on the bench*) would open its entry ids here.
    const projectOfId = (x: number | null) => corpusStore.list.find((c) => c.id === x)?.project_id ?? null;
    if (projectOfId(from) !== projectOfId(id)) messages.clearAction();
    corpusStore.currentId = id;
    remember(id);
    corpusStore.scope = emptyScope();
    corpusStore.aligned = false;
    corpusStore.loaded = false;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id, from } }));
    try {
      await loadAligned();
    } catch (err) {
      if (corpusStore.currentId === id) {
        corpusStore.aligned = false;
        messages.say(err instanceof Error ? err.message : String(err), 'err');
      }
    } finally {
      if (corpusStore.currentId === id) corpusStore.loaded = true;
    }
  },

  clearScope() {
    corpusStore.scope = emptyScope();
  },
});

async function loadAligned(): Promise<void> {
  const id = corpusStore.currentId;
  if (id === null) {
    corpusStore.aligned = false;
    return;
  }
  const p = await get<ParallelInfo>(`/api/corpora/${id}/parallel`);
  if (corpusStore.currentId === id) corpusStore.aligned = p.documents > 0;
}

/** The corpus for a side of the project corpus `id` belongs to (null when it has no project, or the list lacks it). */
function sideOfProject(id: number | null, side: Side): number | null {
  const project = corpusStore.list.find((c) => c.id === id)?.project_id;
  if (project === null || project === undefined) return null;
  return corpusStore.list.find((c) => c.project_id === project && c.role === side)?.id ?? null;
}

/** The working project's corpus for a side (null without a working project, or while the list does not have it). */
export function sideCorpusId(side: Side): number | null {
  return sideOfProject(corpusStore.currentId, side);
}

/** The side in the address when it is a side-scoped screen with a valid `side` param; otherwise null. */
function routeSide(): Side | null {
  const { screen, params } = parse(window.location.hash);
  const side = params.side;
  return SIDED_SCREENS.includes(screen) && (side === 'source' || side === 'target') ? side : null;
}

/**
 * The working corpus follows the URL: on a side-scoped screen whose `side` param is set (and valid), the working
 * project's corpus for that side becomes the working corpus. Other screens, a missing or invalid side, and no working
 * project leave it as it is. Reads the address itself (not the router's state), so the router can depend on this store.
 */
export function followRoute(): void {
  const side = routeSide();
  if (!side) return;
  if (sideOf(corpusStore.current) === side) return;
  const id = sideCorpusId(side);
  if (id !== null && id !== corpusStore.currentId) void corpusStore.select(id);
}

/** Query params the API expects for the active document filter. */
export function scopeParams(): Record<string, string> {
  const s = corpusStore.scope;
  return { tags: s.tags, text_type: s.type, date_from: s.from, date_to: s.to };
}

/**
 * What a word can become from the working side: a new termbase entry on the Source side (`'term'`), a candidate
 * translation of an existing entry on the Target side (`'candidate'`), nothing without a project (`null`).
 * A Target word never becomes a source term.
 */
export function termAction(): 'term' | 'candidate' | null {
  const side = sideOf(corpusStore.current);
  return side === 'source' ? 'term' : side === 'target' ? 'candidate' : null;
}
