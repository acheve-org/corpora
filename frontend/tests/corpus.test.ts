import { afterEach, describe, expect, it, vi } from 'vitest';

async function load(corpora: unknown[], parallelDocs = 0) {
  vi.resetModules();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => ({
      ok: true,
      status: 200,
      statusText: '',
      json: async () =>
        url === '/api/corpora'
          ? corpora
          : url.endsWith('/parallel')
            ? { documents: parallelDocs, segments: 0, partners: [] }
            : {},
    })),
  );
  return await import('../src/lib/corpus.svelte');
}

const c = (id: number) => ({ id, name: `c${id}`, lang: 'en', project_id: null, docs: 1, tokens: 10 });

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('corpusStore', () => {
  it('has a null currentId with no corpora', async () => {
    const { corpusStore } = await load([]);
    await corpusStore.reload();
    expect(corpusStore.currentId).toBeNull();
    expect(corpusStore.current).toBeNull();
    expect(corpusStore.aligned).toBe(false);
  });

  it('select clears scope, sets aligned and fires corpus-changed', async () => {
    const { corpusStore, CORPUS_CHANGED } = await load([c(1), c(2)], 3);
    await corpusStore.reload();
    corpusStore.scope.tags = 'a';
    const spy = vi.fn();
    window.addEventListener(CORPUS_CHANGED, spy);
    await corpusStore.select(2);
    window.removeEventListener(CORPUS_CHANGED, spy);
    expect(corpusStore.currentId).toBe(2);
    expect(corpusStore.current?.name).toBe('c2');
    expect(corpusStore.scope.tags).toBe('');
    expect(corpusStore.aligned).toBe(true);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it('with nothing selected, reload picks the first project source side, never a base corpus', async () => {
    const base = { ...c(1), is_reference: 1, role: null };
    const target = { ...c(2), project_id: 7, role: 'target' };
    const source = { ...c(3), project_id: 7, role: 'source' };
    const { corpusStore } = await load([base, target, source]);
    await corpusStore.reload();
    expect(corpusStore.currentId).toBe(3);
  });

  it('with only base corpora (no project), reload selects nothing', async () => {
    const { corpusStore } = await load([{ ...c(1), is_reference: 1, role: null }]);
    await corpusStore.reload();
    expect(corpusStore.currentId).toBeNull();
  });

  it('when the working corpus is gone, reload moves to a project source side', async () => {
    const base = { ...c(1), is_reference: 1, role: null };
    const { corpusStore } = await load([base, { ...c(5), project_id: 8, role: 'source' }]);
    corpusStore.currentId = 99;
    await corpusStore.reload();
    expect(corpusStore.currentId).toBe(5);
  });

  it('a fresh page comes back to the working side chosen before (remembered in localStorage)', async () => {
    const source = { ...c(3), project_id: 7, role: 'source' };
    const target = { ...c(4), project_id: 7, role: 'target' };
    const first = await load([source, target]);
    await first.corpusStore.reload();
    await first.corpusStore.select(4);
    const again = await load([source, target]); // a new module: what a page reload gets
    await again.corpusStore.reload();
    expect(again.corpusStore.currentId).toBe(4);
  });

  it('a remembered corpus that is gone falls back to a project source side', async () => {
    localStorage.setItem('corpora.corpus', '99');
    const { corpusStore } = await load([{ ...c(5), project_id: 8, role: 'source' }]);
    await corpusStore.reload();
    expect(corpusStore.currentId).toBe(5);
  });

  it('scopeParams maps to API names', async () => {
    const { corpusStore, scopeParams } = await load([c(1)]);
    corpusStore.scope.type = 'law';
    corpusStore.scope.from = '2020';
    expect(scopeParams()).toEqual({ tags: '', text_type: 'law', date_from: '2020', date_to: '' });
    corpusStore.clearScope();
    expect(corpusStore.scope.type).toBe('');
  });

  it('fires corpus-changed and leaves aligned=false when /parallel fails', async () => {
    const { corpusStore, CORPUS_CHANGED } = await load([c(1)]);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, status: 500, statusText: 'boom', json: async () => ({}) })),
    );
    const spy = vi.fn();
    window.addEventListener(CORPUS_CHANGED, spy);
    await corpusStore.select(1);
    window.removeEventListener(CORPUS_CHANGED, spy);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(corpusStore.currentId).toBe(1);
    expect(corpusStore.aligned).toBe(false);
  });

  it('a late response for A does not overwrite B (A then B)', async () => {
    const { corpusStore } = await load([c(1), c(2)]);
    const resolvers: Record<string, (v: unknown) => void> = {};
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (url: string) =>
          new Promise((resolve) => {
            resolvers[url] = (documents) =>
              resolve({ ok: true, status: 200, statusText: '', json: async () => ({ documents }) });
          }),
      ),
    );
    const a = corpusStore.select(1);
    const b = corpusStore.select(2);
    resolvers['/api/corpora/2/parallel'](0);
    await b;
    resolvers['/api/corpora/1/parallel'](5);
    await a;
    expect(corpusStore.currentId).toBe(2);
    expect(corpusStore.aligned).toBe(false);
  });
});
