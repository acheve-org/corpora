import { beforeEach, describe, expect, it, vi } from 'vitest';

async function load() {
  vi.resetModules();
  return await import('../src/lib/router.svelte');
}

describe('router', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('parses screen and params from the hash', async () => {
    location.hash = '#/concordance?q=a%20b';
    const { route } = await load();
    expect(route.screen).toBe('concordance');
    expect(route.params).toEqual({ q: 'a b' });
  });

  it('the old base corpora address leads to the languages screen', async () => {
    location.hash = '#/base';
    const { route } = await load();
    expect(route.screen).toBe('languages');
  });

  it('parses the projects screen', async () => {
    location.hash = '#/projects';
    const { route } = await load();
    expect(route.screen).toBe('projects');
  });

  it('go() updates the hash and route', async () => {
    const { route, go } = await load();
    go('collocations', { q: 'x y' });
    expect(location.hash).toBe('#/collocations?q=x%20y');
    expect(route.screen).toBe('collocations');
    expect(route.params).toEqual({ q: 'x y' });
  });

  it('falls back to the overview on a bad hash', async () => {
    location.hash = '#/nonsense';
    const { route } = await load();
    expect(route.screen).toBe('overview');
  });

  it('parses the overview', async () => {
    location.hash = '#/overview';
    const { route } = await load();
    expect(route.screen).toBe('overview');
  });

  it('reacts to hashchange', async () => {
    const { route } = await load();
    location.hash = '#/ngrams';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(route.screen).toBe('ngrams');
  });

  it('round-trips awkward values through go()', async () => {
    const { route, go } = await load();
    const params = { q: 'a&b=c+d%e', w: 'naïve 日本?x' };
    go('concordance', params);
    route.params = {};
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(route.screen).toBe('concordance');
    expect(route.params).toEqual(params);
  });

  it('keeps a literal second ? in the query', async () => {
    location.hash = '#/concordance?q=a?b';
    const { route } = await load();
    expect(route.params).toEqual({ q: 'a?b' });
  });

  describe('screenHref (the rail links)', () => {
    it('links a screen never visited bare', async () => {
      const { screenHref } = await load();
      expect(screenHref('termbase')).toBe('#/termbase');
    });

    it('carries the params a screen was last on, after leaving it', async () => {
      const { go, screenHref } = await load();
      go('concordance', { q: 'x y', unit: 'lemma' });
      go('termbase');
      expect(screenHref('concordance')).toBe('#/concordance?q=x%20y&unit=lemma');
      expect(screenHref('termbase')).toBe('#/termbase');
    });

    it('learns params from hash changes too (back/forward, a typed link)', async () => {
      const { screenHref } = await load();
      location.hash = '#/ngrams?q=de';
      window.dispatchEvent(new HashChangeEvent('hashchange'));
      location.hash = '#/sources';
      window.dispatchEvent(new HashChangeEvent('hashchange'));
      expect(screenHref('ngrams')).toBe('#/ngrams?q=de');
    });

    it('forgets params once the screen is shown without them', async () => {
      const { go, screenHref } = await load();
      go('concordance', { q: 'x' });
      go('concordance');
      go('termbase');
      expect(screenHref('concordance')).toBe('#/concordance');
    });

    it('remembers the params of a deep link the app was opened with', async () => {
      location.hash = '#/collocations?q=casa';
      const { screenHref } = await load();
      expect(screenHref('collocations')).toBe('#/collocations?q=casa');
    });
  });
});

describe('stepHref', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('returns the last screen of the step', async () => {
    const { go, stepHref } = await load();
    go('keyness');
    go('languages');
    go('check');
    expect(stepHref('termbase')).toBe('#/keyness?side=source');
    expect(stepHref('settings')).toBe('#/languages');
    expect(stepHref('validate')).toBe('#/check');
  });

  it('keeps the last params of that screen', async () => {
    const { go, stepHref } = await load();
    go('concordance', { q: 'x' });
    go('termbase');
    go('validate');
    expect(stepHref('termbase')).toBe('#/termbase');
    go('concordance', { q: 'x' });
    go('validate');
    expect(stepHref('termbase')).toBe('#/concordance?q=x&side=source');
  });

  it('starts as the first screen of an unvisited step', async () => {
    const { stepHref } = await load();
    expect(stepHref('project')).toBe('#/overview');
    expect(stepHref('texts')).toBe('#/sources?side=source');
    expect(stepHref('termbase')).toBe('#/frequency?side=source');
    expect(stepHref('validate')).toBe('#/validate');
    expect(stepHref('settings')).toBe('#/languages');
  });

  it('files a sided screen under the step of its side', async () => {
    const { go, stepHref } = await load();
    go('sources', { side: 'target' });
    expect(stepHref('termbase')).toBe('#/sources?side=target');
    expect(stepHref('texts')).toBe('#/sources?side=source');
  });

  it('always links step 2 on the Source side', async () => {
    const { go, stepHref } = await load();
    go('sources', { side: 'source', sort: 'title' });
    go('validate');
    expect(stepHref('texts')).toBe('#/sources?side=source&sort=title');
  });

  it('links step 3 on the side it was last on, but a shared tool without one', async () => {
    const { go, stepHref } = await load();
    go('concordance', { side: 'target', q: 'casa' });
    go('validate');
    expect(stepHref('termbase')).toBe('#/concordance?side=target&q=casa');
    go('translations');
    go('validate');
    expect(stepHref('termbase')).toBe('#/translations');
  });
});

describe('a project change', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('forgets the remembered ids of the previous project (an entry on the bench, a document)', async () => {
    const { go, stepHref, screenHref } = await load();
    const { CORPUS_CHANGED, corpusStore } = await import('../src/lib/corpus.svelte');
    const side = (id: number, project: number, role: 'source' | 'target') => ({
      id, name: `c${id}`, lang: 'es', project_id: project, is_reference: 0, role, docs: 1, tokens: 1,
    });
    corpusStore.list = [side(1, 7, 'source'), side(2, 7, 'target'), side(3, 8, 'source'), side(4, 8, 'target')];
    go('sources-read', { side: 'source', doc: '12' });
    go('translations', { concept: '5', filter: 'all' });
    go('validate');
    expect(stepHref('termbase')).toBe('#/translations?concept=5&filter=all');
    // Another side of the same project keeps them.
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 2, from: 1 } }));
    expect(stepHref('termbase')).toBe('#/translations?concept=5&filter=all');
    // Another project drops them, and keeps the rest.
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 3, from: 2 } }));
    expect(stepHref('termbase')).toBe('#/translations?filter=all');
    expect(screenHref('translations')).toBe('#/translations?filter=all');
    expect(screenHref('sources-read')).toBe('#/sources/read?side=source');
    corpusStore.list = [];
  });
});

describe('a first load', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('keeps the ids of a deep link when the first corpus is selected (no previous corpus)', async () => {
    location.hash = '#/translations?concept=5';
    const { stepHref, screenHref } = await load();
    const { CORPUS_CHANGED, corpusStore } = await import('../src/lib/corpus.svelte');
    corpusStore.list = [{ id: 1, name: 'c1', lang: 'es', project_id: 7, is_reference: 0, role: 'source', docs: 1, tokens: 1 }];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: null } }));
    expect(stepHref('termbase')).toBe('#/translations?concept=5');
    expect(screenHref('translations')).toBe('#/translations?concept=5');
    corpusStore.list = [];
  });
});

describe('after the working project is deleted', () => {
  beforeEach(() => {
    location.hash = '';
  });

  const side = (id: number, project: number, role: 'source' | 'target') => ({
    id, name: `c${id}`, lang: 'es', project_id: project, is_reference: 0, role: role as 'source' | 'target', docs: 1, tokens: 1,
  });

  it('falling back to another project (the deleted corpus no longer listed) drops the ids', async () => {
    const { go, stepHref, screenHref } = await load();
    const { CORPUS_CHANGED, corpusStore } = await import('../src/lib/corpus.svelte');
    corpusStore.list = [side(1, 7, 'source'), side(2, 7, 'target'), side(3, 8, 'source')];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: null } }));
    go('sources-read', { side: 'source', doc: '12' });
    go('translations', { concept: '5' });
    go('validate');
    // Project 7 is deleted: the list is reloaded without it, then project 8 is selected.
    corpusStore.list = [side(3, 8, 'source')];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 3, from: 1 } }));
    expect(stepHref('termbase')).toBe('#/translations');
    expect(screenHref('sources-read')).toBe('#/sources/read?side=source');
    corpusStore.list = [];
  });

  it('no project, then a new one, drops the ids', async () => {
    const { go, stepHref } = await load();
    const { CORPUS_CHANGED, corpusStore } = await import('../src/lib/corpus.svelte');
    corpusStore.list = [side(1, 7, 'source')];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: null } }));
    go('translations', { concept: '5' });
    go('validate');
    // The last project is deleted: nothing is selected.
    corpusStore.list = [];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: null, from: 1 } }));
    // A new project is created and selected.
    corpusStore.list = [side(9, 11, 'source')];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 9, from: null } }));
    expect(stepHref('termbase')).toBe('#/translations');
    corpusStore.list = [];
  });
});

describe('sideHref and lastSide', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('starts on Frequency for Source and Documents for Target', async () => {
    const { sideHref, lastSide } = await load();
    expect(sideHref('source')).toBe('#/frequency?side=source');
    expect(sideHref('target')).toBe('#/sources?side=target');
    expect(lastSide()).toBe('source');
  });

  it('keeps the current tool when switching side', async () => {
    const { sideHref, lastSide } = await load();
    location.hash = '#/concordance?side=target';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(lastSide()).toBe('target');
    location.hash = '#/frequency?side=source';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    expect(lastSide()).toBe('source');
    expect(sideHref('target')).toBe('#/frequency?side=target');
  });

  it('opens that side\'s last tool from the step-2 documents', async () => {
    const { go, sideHref } = await load();
    location.hash = '#/concordance?side=target';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    go('sources', { side: 'source' });
    expect(sideHref('target')).toBe('#/concordance?side=target');
    go('sources');
    expect(sideHref('target')).toBe('#/concordance?side=target');
  });

  it('does not carry the query to the other side', async () => {
    const { go, sideHref } = await load();
    go('concordance', { q: 'casa', side: 'source' });
    expect(sideHref('target')).toBe('#/concordance?side=target');
  });

  it('opens that side\'s last tool from a shared tool', async () => {
    const { go, sideHref } = await load();
    location.hash = '#/concordance?side=target';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    location.hash = '#/frequency?side=source';
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    go('translations');
    expect(sideHref('target')).toBe('#/concordance?side=target');
    expect(sideHref('source')).toBe('#/frequency?side=source');
  });
});

describe('areaHref', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('areaHref: defaults, then each side remembers its own analysis tool', async () => {
    const { go, areaHref } = await load();
    expect(areaHref('source-analysis')).toBe('#/frequency?side=source');
    expect(areaHref('target-analysis')).toBe('#/frequency?side=target');
    expect(areaHref('target-documents')).toBe('#/sources?side=target');
    expect(areaHref('target-terms')).toBe('#/candidates?side=target');
    expect(areaHref('entries')).toBe('#/termbase');
    go('concordance', { side: 'target', q: 'sosta' });
    go('ngrams', { side: 'source' });
    go('sources', { side: 'target' });
    expect(areaHref('target-analysis')).toBe('#/concordance?side=target&q=sosta');
    expect(areaHref('source-analysis')).toBe('#/ngrams?side=source');
  });

  it('brings the other areas back with the options they were left with', async () => {
    const { go, areaHref } = await load();
    go('sources', { side: 'target', sort: 'title' });
    go('translations', { filter: 'all' });
    go('sources', { side: 'source' });
    expect(areaHref('translations')).toBe('#/translations?filter=all');
    // Documents was last shown on the Source side: its options stay there.
    expect(areaHref('target-documents')).toBe('#/sources?side=target');
  });

  it('a project change drops the ids of a remembered analysis tool', async () => {
    const { go, areaHref } = await load();
    const { CORPUS_CHANGED, corpusStore } = await import('../src/lib/corpus.svelte');
    const corpus = (id: number, project: number) => ({
      id, name: `c${id}`, lang: 'es', project_id: project, is_reference: 0, role: 'source' as const, docs: 1, tokens: 1,
    });
    corpusStore.list = [corpus(1, 7), corpus(3, 8)];
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: null } }));
    go('concordance', { side: 'source', q: 'casa', doc: '12' });
    go('validate');
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 3, from: 1 } }));
    expect(areaHref('source-analysis')).toBe('#/concordance?side=source&q=casa');
    corpusStore.list = [];
  });
});

describe('the side in the URL', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('a shared tool never sets the last side, even with an explicit side', async () => {
    const { go, lastSide } = await load();
    go('concordance', { side: 'source' });
    go('termbase', { side: 'target' });
    expect(lastSide()).toBe('source');
  });

  it('go() keeps the side when a screen re-saves its own options', async () => {
    const { go } = await load();
    go('concordance', { side: 'target', q: 'a' });
    go('concordance', { q: 'b' });
    expect(location.hash).toBe('#/concordance?q=b&side=target');
    go('frequency', { unit: 'lemma' });
    expect(location.hash).toBe('#/frequency?unit=lemma');
  });

  it('tabHref links a side tool on the strip\'s side, with its options only when they are from that side', async () => {
    const { go, tabHref } = await load();
    go('concordance', { side: 'target', q: 'casa' });
    expect(tabHref('concordance', 'target')).toBe('#/concordance?side=target&q=casa');
    expect(tabHref('concordance', 'source')).toBe('#/concordance?side=source');
    expect(tabHref('ngrams', 'source')).toBe('#/ngrams?side=source');
    go('termbase', { q: 'x' });
    expect(tabHref('termbase', 'target')).toBe('#/termbase?q=x');
  });
});

describe('sources-add route', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('parses the address and its params', async () => {
    location.hash = '#/sources/add?m=up';
    const { route } = await load();
    expect(route.screen).toBe('sources-add');
    expect(route.params).toEqual({ m: 'up' });
  });

  it('go() writes the address', async () => {
    const { go } = await load();
    go('sources-add', { m: 'al', sub: 'two' });
    expect(location.hash).toBe('#/sources/add?m=al&sub=two');
  });

  it('hrefFor builds an address', async () => {
    const { hrefFor } = await load();
    expect(hrefFor('sources-add', { m: 'web' })).toBe('#/sources/add?m=web');
  });

  it('never becomes the last screen of the Texts step', async () => {
    const { go, stepHref } = await load();
    go('sources');
    go('sources-add');
    expect(stepHref('texts')).toBe('#/sources?side=source');
  });
});

describe('sources-read route', () => {
  beforeEach(() => {
    location.hash = '';
  });

  it('parses the address and its document', async () => {
    location.hash = '#/sources/read?doc=7';
    const { route } = await load();
    expect(route.screen).toBe('sources-read');
    expect(route.params).toEqual({ doc: '7' });
  });

  it('round-trips through hrefFor and go()', async () => {
    const { go, hrefFor, route } = await load();
    expect(hrefFor('sources-read', { doc: '7' })).toBe('#/sources/read?doc=7');
    go('sources-read', { doc: '7' });
    expect(location.hash).toBe('#/sources/read?doc=7');
    expect(route.screen).toBe('sources-read');
    expect(route.params).toEqual({ doc: '7' });
  });

  it('never becomes the last screen of the Texts step', async () => {
    const { go, stepHref } = await load();
    go('sources');
    go('sources-read', { doc: '7' });
    expect(stepHref('texts')).toBe('#/sources?side=source');
  });
});

describe('old links', () => {
  it('sends #/job, a screen that no longer exists, to the project overview', async () => {
    const { parse } = await import('../src/lib/routes');
    expect(parse('#/job').screen).toBe('overview');
  });
});
