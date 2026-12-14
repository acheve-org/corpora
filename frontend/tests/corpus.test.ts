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
    location.hash = '#/termbase'; // an address with no side: an empty one means the Source texts
    const first = await load([source, target]);
    await first.corpusStore.reload();
    await first.corpusStore.select(4);
    const again = await load([source, target]); // a new module: what a page reload gets
    await again.corpusStore.reload();
    expect(again.corpusStore.currentId).toBe(4);
    location.hash = '';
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

describe('the working corpus follows the route', () => {
  const src7 = { ...c(3), project_id: 7, role: 'source' };
  const tgt7 = { ...c(4), project_id: 7, role: 'target' };
  const src8 = { ...c(5), project_id: 8, role: 'source' };
  const tgt8 = { ...c(6), project_id: 8, role: 'target' };
  const base = { ...c(1), is_reference: 1, role: null };

  afterEach(() => {
    location.hash = '';
  });

  it("sideCorpusId gives the working project's corpus for each side", async () => {
    const { corpusStore, sideCorpusId } = await load([src7, tgt7, src8, tgt8]);
    await corpusStore.reload();
    expect(sideCorpusId('source')).toBe(3);
    expect(sideCorpusId('target')).toBe(4);
  });

  it("with side=target, selects the project's target corpus", async () => {
    const { corpusStore, followRoute } = await load([src7, tgt7]);
    await corpusStore.reload();
    location.hash = '#/concordance?side=target';
    followRoute();
    expect(corpusStore.currentId).toBe(4);
  });

  it('with no project selected, selects nothing and says nothing', async () => {
    const { corpusStore, followRoute } = await load([base]);
    const { messages } = await import('../src/lib/messages.svelte');
    await corpusStore.reload();
    const select = vi.spyOn(corpusStore, 'select');
    location.hash = '#/concordance?side=target';
    followRoute();
    expect(select).not.toHaveBeenCalled();
    expect(corpusStore.currentId).toBeNull();
    expect(messages.current).toBeNull();
  });

  it("after a project change, side=target resolves to the new project's target", async () => {
    const { corpusStore, followRoute } = await load([src7, tgt7, src8, tgt8]);
    await corpusStore.reload();
    location.hash = '#/concordance?side=target';
    followRoute();
    expect(corpusStore.currentId).toBe(4);
    await corpusStore.select(5); // another project, chosen on Projects
    followRoute();
    expect(corpusStore.currentId).toBe(6);
  });

  it('ignores an invalid side, a missing one, and a screen that has no side', async () => {
    const { corpusStore, followRoute } = await load([src7, tgt7]);
    await corpusStore.reload();
    const select = vi.spyOn(corpusStore, 'select');
    for (const hash of [
      '#/concordance?side=sideways',
      '#/concordance',
      '#/termbase?side=target',
      '#/validate?side=target',
    ]) {
      location.hash = hash;
      followRoute();
    }
    expect(select).not.toHaveBeenCalled();
    expect(corpusStore.currentId).toBe(3);
  });

  it('a reload on a deep link goes straight to the side in the URL, not to the remembered side first', async () => {
    localStorage.setItem('corpora.corpus', '3'); // the Source side was the working side
    location.hash = '#/concordance?side=target';
    const { corpusStore, CORPUS_CHANGED } = await load([src7, tgt7]);
    const changed = vi.fn();
    window.addEventListener(CORPUS_CHANGED, changed);
    await corpusStore.reload();
    window.removeEventListener(CORPUS_CHANGED, changed);
    expect(corpusStore.currentId).toBe(4);
    expect(changed).toHaveBeenCalledTimes(1);
    expect(changed.mock.calls[0][0].detail).toEqual({ id: 4, from: null });
  });

  it('a reload ignores the side of a screen that has none, or an invalid one', async () => {
    localStorage.setItem('corpora.corpus', '3');
    for (const hash of ['#/termbase?side=target', '#/concordance?side=sideways']) {
      location.hash = hash;
      const { corpusStore } = await load([src7, tgt7]);
      await corpusStore.reload();
      expect(corpusStore.currentId).toBe(3);
    }
  });

  it('going back in history brings the working corpus back to the side in the URL', async () => {
    const { corpusStore, followRoute } = await load([src7, tgt7]);
    const { route } = await import('../src/lib/router.svelte');
    await corpusStore.reload();
    const arrived = () => new Promise((r) => window.addEventListener('hashchange', r, { once: true }));
    let next = arrived();
    location.hash = '#/concordance?side=target';
    await next;
    followRoute();
    expect(corpusStore.currentId).toBe(4);
    next = arrived();
    location.hash = '#/concordance?side=source';
    await next;
    followRoute();
    expect(corpusStore.currentId).toBe(3);
    next = arrived();
    history.back();
    await next;
    expect(route.params.side).toBe('target');
    followRoute();
    expect(corpusStore.currentId).toBe(4);
  });
});
