import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { corpusStore } from '../src/lib/corpus.svelte';
import { noteWorklist, progressStore, reloadProgress, stepDone, watchProgress } from '../src/lib/progress.svelte';
import { TERM_SAVED } from '../src/lib/term.svelte';
import { flushSync } from 'svelte';
import { projectStore } from '../src/lib/projects.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

const corpus = (id: number, project_id: number | null, role: Corpus['role']): Corpus => ({
  id, name: `c${id}`, lang: 'es', project_id, is_reference: 0, role, docs: 0, tokens: 0,
});

function api(routes: Record<string, unknown>, fail: string[] = []) {
  const f = vi.fn(async (u: string) => {
    const path = String(u).split('?')[0];
    if (fail.includes(path)) return { ok: false, status: 500, statusText: 'Boom', json: async () => ({}) };
    return { ok: true, status: 200, statusText: 'OK', json: async () => routes[path] ?? [] };
  });
  vi.stubGlobal('fetch', f);
  return f;
}

const reset = () => {
  progressStore.settled = 0;
  progressStore.total = 0;
  progressStore.lastValidation = null;
  progressStore.loaded = false;
};

beforeEach(() => {
  reset();
  projectStore.list = [project({ id: 7, source_corpus_id: 1, target_corpus_id: 2, source_docs: 3 })];
  corpusStore.list = [corpus(1, 7, 'source'), corpus(2, 7, 'target')];
  corpusStore.currentId = 1;
});
afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  reset();
});

describe('stepDone', () => {
  it('project: done iff a project is selected', () => {
    expect(stepDone('project')).toBe(true);
    corpusStore.currentId = null;
    expect(stepDone('project')).toBe(false);
  });

  it('texts: done iff the Source side has at least one document', () => {
    expect(stepDone('texts')).toBe(true);
    projectStore.list = [project({ id: 7, source_docs: 0 })];
    expect(stepDone('texts')).toBe(false);
    corpusStore.currentId = null;
    expect(stepDone('texts')).toBe(false);
  });

  it('termbase: done iff there is an entry and every entry is settled', () => {
    progressStore.loaded = true;
    expect(stepDone('termbase')).toBe(false); // no entries
    progressStore.total = 57;
    progressStore.settled = 41;
    expect(stepDone('termbase')).toBe(false);
    progressStore.settled = 57;
    expect(stepDone('termbase')).toBe(true);
  });

  it('validate and settings: never done', () => {
    progressStore.loaded = true;
    progressStore.total = 1;
    progressStore.settled = 1;
    expect(stepDone('validate')).toBe(false);
    expect(stepDone('settings')).toBe(false);
  });
});

describe('reloadProgress', () => {
  it('reads the progress counts (no worklist search) and the newest saved validation', async () => {
    const f = api({
      '/api/projects/7/translations/progress': { settled: 41, total: 57, used: ['imbracatura'] },
      '/api/corpora/1/reports': [
        { id: 9, title: 'b', created: '2026-11-29 10:00:00', summary: { missing: 2 } },
        { id: 8, title: 'a', created: '2026-11-20 10:00:00', summary: { missing: 5 } },
      ],
    });
    await reloadProgress();
    expect(progressStore).toMatchObject({ settled: 41, total: 57, used: ['imbracatura'], loaded: true });
    expect(progressStore.lastValidation).toEqual({ saved: '2026-11-29 10:00:00', summary: { missing: 2 } });
    expect(f.mock.calls.map((c) => String(c[0]))).toContain('/api/corpora/1/reports?kind=validation');
    expect(f.mock.calls.map((c) => String(c[0]))).toContain('/api/projects/7/translations/progress');
  });

  it('on the Target side, still reads the reports of the Source side', async () => {
    corpusStore.currentId = 2;
    const f = api({ '/api/projects/7/translations/progress': { settled: 0, total: 0 } });
    await reloadProgress();
    expect(f.mock.calls.map((c) => String(c[0]))).toContain('/api/corpora/1/reports?kind=validation');
    expect(progressStore.lastValidation).toBeNull();
    expect(progressStore.loaded).toBe(true);
  });

  it('a failed load says nothing and leaves the marks unchanged', async () => {
    progressStore.settled = 3;
    progressStore.total = 4;
    progressStore.loaded = true;
    api({}, ['/api/projects/7/translations/progress']);
    await expect(reloadProgress()).resolves.toBeUndefined();
    expect(progressStore).toMatchObject({ settled: 3, total: 4, loaded: true });
  });

  it('without a project, clears the marks', async () => {
    progressStore.total = 4;
    progressStore.loaded = true;
    corpusStore.currentId = null;
    const f = api({});
    await reloadProgress();
    expect(f).not.toHaveBeenCalled();
    expect(progressStore).toMatchObject({ settled: 0, total: 0, loaded: false, lastValidation: null });
  });
});

describe('watchProgress', () => {
  const urls = (f: ReturnType<typeof api>) => f.mock.calls.map((c) => String(c[0]));
  const settle = () => new Promise((r) => setTimeout(r, 0));

  it('loads, then reloads on a term save and on a project change', async () => {
    projectStore.list.push(project({ id: 8, source_corpus_id: 3, target_corpus_id: 4 }));
    corpusStore.list = [...corpusStore.list, corpus(3, 8, 'source'), corpus(4, 8, 'target')];
    const f = api({ '/api/projects/7/translations/progress': { settled: 1, total: 2 } });
    const stop = watchProgress();
    await settle();
    expect(urls(f).filter((u) => u === '/api/projects/7/translations/progress')).toHaveLength(1);
    expect(progressStore.total).toBe(2);

    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    await settle();
    expect(urls(f).filter((u) => u === '/api/projects/7/translations/progress')).toHaveLength(2);

    // The other side of the same project: no reload.
    corpusStore.currentId = 2;
    flushSync();
    await settle();
    expect(urls(f).filter((u) => u === '/api/projects/7/translations/progress')).toHaveLength(2);

    // Another project: its marks, never the previous one's.
    corpusStore.currentId = 3;
    flushSync();
    expect(progressStore.loaded).toBe(false);
    await settle();
    expect(urls(f)).toContain('/api/projects/8/translations/progress');
    stop();
    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    await settle();
    expect(urls(f).filter((u) => u === '/api/projects/8/translations/progress')).toHaveLength(1);
  });

  it('reloads the projects when the project documents change (an import or a removal)', async () => {
    const f = api({ '/api/projects/7/translations/progress': { settled: 0, total: 0 } });
    const stop = watchProgress();
    await settle();
    expect(urls(f)).not.toContain('/api/projects');
    corpusStore.list = [{ ...corpus(1, 7, 'source'), docs: 1, tokens: 50 }, corpus(2, 7, 'target')];
    flushSync();
    await settle();
    expect(urls(f).filter((u) => u === '/api/projects')).toHaveLength(1);
    // Reloaded with the same counts: nothing more.
    corpusStore.list = [{ ...corpus(1, 7, 'source'), docs: 1, tokens: 50 }, corpus(2, 7, 'target')];
    flushSync();
    await settle();
    expect(urls(f).filter((u) => u === '/api/projects')).toHaveLength(1);
    stop();
  });
});

describe('noteWorklist', () => {
  it('during a reload, keeps the bench totals and still takes the saved validation', async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    vi.stubGlobal('fetch', vi.fn(async (u: string) => {
      const path = String(u).split('?')[0];
      if (path === '/api/projects/7/translations/progress') {
        await gate;
        return { ok: true, status: 200, statusText: 'OK', json: async () => ({ settled: 1, total: 9 }) };
      }
      return { ok: true, status: 200, statusText: 'OK', json: async () => [{ id: 1, created: '2026-11-29 10:00:00', summary: { missing: 1 } }] };
    }));
    const loading = reloadProgress();
    noteWorklist(7, { settled: 5, total: 9 }, ['rinvio']);
    release();
    await loading;
    expect(progressStore).toMatchObject({ settled: 5, total: 9, used: ['rinvio'], loaded: true });
    expect(progressStore.lastValidation).toEqual({ saved: '2026-11-29 10:00:00', summary: { missing: 1 } });
  });

  it('takes the bench totals for the working project only', () => {
    noteWorklist(8, { settled: 9, total: 9 }, []);
    expect(progressStore.loaded).toBe(false);
    noteWorklist(7, { settled: 3, total: 9 }, []);
    expect(progressStore).toMatchObject({ settled: 3, total: 9, loaded: true });
  });
});
