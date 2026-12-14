import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App.svelte';
import { targetWords } from '../src/lib/candidates.svelte';
import Concordance from '../src/screens/Concordance.svelte';
import TermDialog from '../src/screens/TermDialog.svelte';
import StatusBar from '../src/lib/ui/StatusBar.svelte';
import { CORPUS_CHANGED, corpusStore } from '../src/lib/corpus.svelte';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go, route } from '../src/lib/router.svelte';
import { setPlatform } from '../src/lib/shortcuts.svelte';
import { candidateFor } from '../src/lib/candidateFor.svelte';
import { termStore } from '../src/lib/term.svelte';
import type { ConcLine } from '../src/lib/types';
import { __setViewportForTests } from '../src/lib/viewport.svelte';
import { project } from './fixtures';

// The two sides of project 7: corpus 1 is the source side, corpus 2 the target side.
const corpus = (id: number) => ({
  id,
  name: `C${id}`,
  lang: 'es',
  project_id: 7,
  is_reference: 0,
  role: id === 2 ? ('target' as const) : ('source' as const),
  docs: 2,
  tokens: 100,
});

const line = (i: number, over: Partial<ConcLine> = {}): ConcLine => ({
  doc_id: i % 2 ? 1 : 2,
  doc: `doc${i % 2 ? 1 : 2}`,
  pos: i * 10,
  left: `left ${i}`,
  node: 'casa',
  right: `right ${i}`,
  ...over,
});

interface Call {
  method: string;
  url: string;
  path: string;
  params: URLSearchParams;
  body?: unknown;
}
let calls: Call[];
let conc: { status: number; body: unknown };
let bi: { status: number; body: unknown };
let gate: Promise<void> | null;
let gateQ: string | null;
let byQ: Record<string, unknown>;

/** Holds /concordance responses (for query `q`, or all) until the returned function is called. */
function holdConcordance(q: string | null = null): () => void {
  let release: () => void = () => {};
  gate = new Promise<void>((r) => (release = r));
  gateQ = q;
  return release;
}

/** Selects the whole text content of `el` in the document. */
function selectText(el: Element) {
  const r = document.createRange();
  r.selectNodeContents(el);
  const sel = window.getSelection()!;
  sel.removeAllRanges();
  sel.addRange(r);
}

const res = (status: number, body: unknown) => ({
  ok: status < 400,
  status,
  statusText: 'x',
  json: async () => body,
});

beforeEach(() => {
  calls = [];
  gate = null;
  gateQ = null;
  byQ = {};
  conc = { status: 200, body: { total: 2, lines: [line(1), line(2)] } };
  bi = { status: 200, body: { total: 0, lines: [] } };
  corpusStore.list = [corpus(1), corpus(2)];
  projectStore.list = [project()];
  corpusStore.currentId = 1;
  corpusStore.aligned = false;
  corpusStore.loaded = true;
  corpusStore.clearScope();
  messages.clear();
  termStore.open = false;
  candidateFor.open = false;
  go('concordance');
  setPlatform('other');
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      const u = new URL(url, 'http://x');
      calls.push({
        method,
        url,
        path: u.pathname,
        params: u.searchParams,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
      const p = u.pathname;
      if (p === '/api/corpora') return res(200, corpusStore.list);
      if (p.endsWith('/concordance')) {
        const q = u.searchParams.get('q') ?? '';
        if (gate && (gateQ === null || gateQ === q)) await gate;
        return q in byQ ? res(200, byQ[q]) : res(conc.status, conc.body);
      }
      if (p.endsWith('/context')) {
        return res(200, {
          document: {
            id: 1,
            corpus_id: 1,
            title: 'doc1',
            source: 'https://x.org/a',
            kind: 'url',
            author: 'Ana',
            date: '2024-05',
            text_type: 'contract',
            tags: ['law', 'lease'],
            tokens: 9,
            aligned: false,
          },
          blocks: [{ n: 0, text: 'Una casa grande.', hit: true, pair: '', marks: [{ start: 4, end: 8 }] }],
          more_before: false,
          more_after: false,
        });
      }
      if (p.endsWith('/bilingual')) return res(bi.status, bi.body);
      if (p.endsWith('/parallel'))
        return res(200, { documents: corpusStore.aligned ? 1 : 0, segments: 0, partners: [] });
      if (p.endsWith('/facets')) return res(200, { tags: [], text_types: [], date_min: '', date_max: '' });
      if (p.endsWith('/scope'))
        return res(200, { filtered: false, docs: 2, words: 100, total_docs: 2, total_words: 100 });
      if (p.endsWith('/examples')) return res(200, []);
      if (p === '/api/projects') return res(200, []);
      if (p === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
      if (p === '/api/terms' && method === 'POST') return res(201, { id: 9 });
      return res(404, { detail: 'nope' });
    }),
  );
});

afterEach(() => {
  window.getSelection()?.removeAllRanges();
  vi.unstubAllGlobals();
  projectStore.list = [];
  corpusStore.list = [];
  corpusStore.currentId = null;
  corpusStore.aligned = false;
  go('concordance');
});

const queryInput = () => document.getElementById('cc-query') as HTMLInputElement;
const searches = () => calls.filter((c) => /\/(concordance|bilingual)$/.test(c.path));
const bodyRows = () => screen.queryAllByRole('row').filter((r) => r.classList.contains('body'));

async function search(q: string) {
  await fireEvent.input(queryInput(), { target: { value: q } });
  await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  await waitFor(() => expect(screen.queryByText(/hits ·/)).toBeInTheDocument());
}

describe('Concordance', () => {
  it('has no document filter band of its own (the scope lives in the page header)', async () => {
    render(Concordance);
    await tick();
    expect(screen.queryByText('Only documents with')).toBeNull();
  });

  it('searches /concordance with q, unit, width, sort and scope params', async () => {
    render(Concordance);
    corpusStore.scope.tags = 'law';
    corpusStore.scope.type = 'contract';
    corpusStore.scope.from = '2020';
    await search('casa');
    const c = searches()[0];
    expect(c.path).toBe('/api/corpora/1/concordance');
    expect(c.params.get('q')).toBe('casa');
    expect(c.params.get('unit')).toBe('lemma');
    expect(c.params.get('width')).toBe('8');
    expect(c.params.get('sort')).toBe('doc');
    expect(c.params.get('limit')).toBe('500');
    expect(c.params.get('tags')).toBe('law');
    expect(c.params.get('text_type')).toBe('contract');
    expect(c.params.get('date_from')).toBe('2020');
  });

  it('requests 500 hits (as the old UI) and the CSV link carries the same limit, KWIC and bilingual', async () => {
    const csvLimit = () => {
      const href = screen.getAllByRole('link', { name: 'CSV' })[0].getAttribute('href')!;
      const u = new URL(href, 'http://x');
      return [u.pathname, u.searchParams.get('limit'), u.searchParams.get('format')];
    };
    corpusStore.aligned = true;
    bi.body = { total: 1, lines: [line(1, { source: 'La casa', target: 'La casa' })] };
    render(Concordance);
    await search('casa');
    expect(searches()[0].params.get('limit')).toBe('500');
    expect(csvLimit()).toEqual(['/api/corpora/1/concordance', '500', 'csv']);
    await fireEvent.click(screen.getByRole('switch', { name: 'Source + target' }));
    await search('casa');
    expect(searches()[1].path).toBe('/api/corpora/1/bilingual');
    expect(searches()[1].params.get('limit')).toBe('500');
    expect(csvLimit()).toEqual(['/api/corpora/1/bilingual', '500', 'csv']);
  });

  it('does not send the new options unless they are on', async () => {
    render(Concordance);
    await search('casa');
    const p = searches()[0].params;
    expect(p.has('case_sensitive') || p.has('any_order') || p.has('sample')).toBe(false);
  });

  it('sends case, any order, limit and a sample seed, and the CSV link keeps them', async () => {
    render(Concordance);
    await fireEvent.click(screen.getByRole('switch', { name: 'Case sensitive' }));
    await fireEvent.click(screen.getByRole('switch', { name: 'Any order' }));
    await fireEvent.click(screen.getByRole('switch', { name: 'Random sample' }));
    await fireEvent.change(screen.getByRole('combobox', { name: 'Hits' }), { target: { value: '100' } });
    await fireEvent.change(screen.getByRole('combobox', { name: 'Sort' }), { target: { value: 'r2' } });
    await search('contrat*');
    const p = searches()[0].params;
    expect(p.get('q')).toBe('contrat*');
    expect([p.get('case_sensitive'), p.get('any_order'), p.get('limit'), p.get('sort')]).toEqual([
      'true',
      'true',
      '100',
      'r2',
    ]);
    const seed = p.get('sample');
    expect(Number(seed)).toBeGreaterThan(0);
    const href = new URL(screen.getAllByRole('link', { name: 'CSV' })[0].getAttribute('href')!, 'http://x');
    expect(href.searchParams.get('sample')).toBe(seed);
    expect(href.searchParams.get('case_sensitive')).toBe('true');
    await fireEvent.click(screen.getByRole('button', { name: 'New sample' }));
    await waitFor(() => expect(searches()).toHaveLength(2));
    expect(searches()[1].params.get('q')).toBe('contrat*');
  });

  it('narrows the loaded lines by left and right context without a new request', async () => {
    conc.body = {
      total: 3,
      lines: [
        line(1, { left: 'el gran', right: 'nuevo' }),
        line(2, { left: 'la pequeña', right: 'viejo' }),
        line(3, { left: 'el GRAN', right: 'viejo' }),
      ],
    };
    render(Concordance);
    await search('casa');
    expect(bodyRows()).toHaveLength(3);
    await fireEvent.input(screen.getByRole('searchbox', { name: 'Left context contains' }), {
      target: { value: 'gran' },
    });
    expect(bodyRows()).toHaveLength(2);
    await fireEvent.input(screen.getByRole('searchbox', { name: 'Right context contains' }), {
      target: { value: 'VIEJO' },
    });
    expect(bodyRows()).toHaveLength(1);
    expect(screen.getByText('(1 match the filters)')).toBeInTheDocument();
    expect(searches()).toHaveLength(1);
  });

  it('shows the document metadata and the whole sentence of the selected hit', async () => {
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    await waitFor(() => expect(screen.getByText('Ana')).toBeInTheDocument());
    for (const text of ['https://x.org/a', '2024-05', 'contract', 'law, lease']) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
    expect(screen.getByText('Sentence')).toBeInTheDocument();
    const c = calls.find((x) => x.path.endsWith('/context'))!;
    expect(c.path).toBe('/api/documents/1/context');
    expect(c.params.get('pos')).toBe('10');
    expect(c.params.get('radius')).toBe('0');
  });

  it('opens the document viewer from the detail strip', async () => {
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    await fireEvent.click(screen.getByRole('button', { name: 'Open document' }));
    await waitFor(() => expect(document.querySelector('dialog')).toHaveAttribute('open'));
    await waitFor(() =>
      expect(calls.filter((x) => x.path.endsWith('/context')).some((x) => x.params.get('radius') === '3')).toBe(true),
    );
  });

  it('renders results in order with the node highlighted and counts', async () => {
    render(Concordance);
    await search('casa');
    const rows = bodyRows();
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent('left 1');
    expect(rows[1]).toHaveTextContent('left 2');
    expect(within(rows[0]).getByText('casa')).toHaveClass('hit-query');
    expect(screen.getByText('2 hits · 2 documents')).toBeInTheDocument();
  });

  it('shows a hit containing a script tag literally', async () => {
    const evil = '<script>alert(1)</script>';
    conc.body = { total: 1, lines: [line(1, { right: evil })] };
    const { container } = render(Concordance);
    await search('casa');
    expect(screen.getAllByText(evil).length).toBeGreaterThan(0);
    expect(container.querySelector('script')).toBeNull();
  });

  it('hides "Source + target" when the corpus is not aligned', () => {
    render(Concordance);
    expect(screen.queryByRole('switch', { name: 'Source + target' })).toBeNull();
  });

  it('calls /bilingual when "Source + target" is on', async () => {
    corpusStore.aligned = true;
    bi.body = { total: 1, lines: [line(1, { source: 'La casa', target: 'La casa' })] };
    render(Concordance);
    await fireEvent.click(screen.getByRole('switch', { name: 'Source + target' }));
    await search('casa');
    expect(searches()[0].path).toBe('/api/corpora/1/bilingual');
    expect(screen.getByRole('columnheader', { name: 'Source segment' })).toBeInTheDocument();
  });

  it('shows the empty state with the query on zero hits', async () => {
    conc.body = { total: 0, lines: [] };
    render(Concordance);
    await search('zzz');
    expect(screen.getByText('No hits for “zzz”')).toBeInTheDocument();
  });

  it('drops the selection when a new search returns zero hits', async () => {
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    expect(screen.getByRole('region', { name: 'Selected hit' })).toBeInTheDocument();
    conc.body = { total: 0, lines: [] };
    await fireEvent.input(queryInput(), { target: { value: 'zzz' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(screen.getByText('No hits for “zzz”')).toBeInTheDocument());
    expect(screen.queryByRole('region', { name: 'Selected hit' })).toBeNull();
  });

  it('on an API 400 shows the message and keeps previous results and form values', async () => {
    render(StatusBar);
    render(Concordance);
    await search('casa');
    conc = { status: 400, body: { detail: 'Bad query' } };
    await fireEvent.input(queryInput(), { target: { value: 'ca(' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(screen.getByRole('status', { name: 'Status' })).toHaveTextContent('Bad query'));
    expect(messages.current?.kind).toBe('err');
    expect(bodyRows()).toHaveLength(2);
    expect(queryInput().value).toBe('ca(');
    expect(screen.getByText('2 hits · 2 documents')).toBeInTheDocument();
  });

  it('with no corpus selected shows the no-corpus card and makes no request', async () => {
    corpusStore.currentId = null;
    corpusStore.list = [];
    go('concordance', { q: 'casa' });
    render(Concordance);
    await tick();
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByText('Start or choose a project first.')).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it('clears the "Working…" status when a search is dropped (corpus change, leaving the screen)', async () => {
    const { unmount } = render(Concordance);
    holdConcordance();
    await fireEvent.input(queryInput(), { target: { value: 'casa' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(messages.current?.text).toBe('Working…'));
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 2 } }));
    expect(messages.current).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(messages.current?.text).toBe('Working…'));
    unmount();
    expect(messages.current).toBeNull();
  });

  it('clears results and selection when the corpus changes', async () => {
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    expect(screen.getByRole('region', { name: 'Selected hit' })).toBeInTheDocument();
    corpusStore.currentId = 2;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 2 } }));
    await tick();
    expect(bodyRows()).toHaveLength(0);
    expect(screen.queryByText(/hits ·/)).toBeNull();
    expect(screen.queryByRole('region', { name: 'Selected hit' })).toBeNull();
  });

  it('Mod+E on a selected row opens TermDialog prefilled with the node and the segment', async () => {
    render(TermDialog);
    render(Concordance);
    await search('casa');
    const grid = screen.getByRole('grid');
    grid.focus();
    await fireEvent.keyDown(grid, { key: 'ArrowDown' });
    await fireEvent.keyDown(grid, { key: 'ArrowDown' });
    await fireEvent.keyDown(grid, { key: 'e', ctrlKey: true });
    await tick();
    const dlg = screen.getByRole('dialog', { name: 'Add term' });
    expect(dlg).toHaveAttribute('open');
    expect(within(dlg).getByLabelText('Source term')).toHaveValue('casa');
    expect(within(dlg).getByLabelText('Example sentence')).toHaveValue('left 2 casa right 2');
    expect(within(dlg).getByLabelText('Example source')).toHaveValue('doc2');
  });

  it('saving the term posts to /api/terms and closes with a success message', async () => {
    render(TermDialog);
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    await tick();
    const dlg = screen.getByRole('dialog', { name: 'Add term' });
    await fireEvent.input(within(dlg).getByLabelText('Translation'), { target: { value: 'casa' } });
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(dlg).not.toHaveAttribute('open'));
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/terms');
    expect(post?.body).toMatchObject({
      src_term: 'casa',
      tgt_term: 'casa',
      status: 'candidate',
      context: 'left 1 casa right 1',
      context_source: 'doc1',
      origin: 'concordance',
      project_id: 7,
    });
    // The server fills the pair from the project.
    expect(post?.body).not.toHaveProperty('src_lang');
    expect(post?.body).not.toHaveProperty('tgt_lang');
    expect(messages.current?.kind).toBe('ok');
  });

  it('the term dialog header reads the project pair, whatever languages are installed', async () => {
    projectStore.list = [project({ src_lang: 'es', tgt_lang: 'fr' })];
    render(TermDialog);
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    const dlg = await screen.findByRole('dialog', { name: 'Add term' });
    await waitFor(() => expect(within(dlg).getByText('Spanish → fr')).toBeInTheDocument());
    expect(termStore.ctx).toMatchObject({ project_id: 7, src_lang: 'es', tgt_lang: 'fr' });
  });

  it('on the Target side offers Add as candidate for… instead of + Term, and Mod+E opens the picker', async () => {
    corpusStore.currentId = 2;
    render(TermDialog);
    render(Concordance);
    expect(screen.queryByRole('button', { name: '+ Term' })).toBeNull();
    await search('casa');
    // The query button: the searched word.
    await fireEvent.click(screen.getByRole('button', { name: 'Add as candidate for…' }));
    expect(candidateFor).toMatchObject({ open: true, word: 'casa' });
    candidateFor.open = false;
    await fireEvent.click(bodyRows()[0]);
    expect(screen.getByRole('region', { name: 'Selected hit' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Add term/ })).toBeNull();
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    await tick();
    expect(termStore.open).toBe(false);
    expect(candidateFor.open).toBe(true);
    expect(candidateFor.word).toBe(line(1).node);
  });

  it('on the Target side keeps the searched word, or the selected hit, in Target terms', async () => {
    localStorage.clear();
    corpusStore.currentId = 2;
    render(Concordance);
    await search('casa');
    await fireEvent.click(screen.getByRole('button', { name: '→ Terms' }));
    await fireEvent.click(bodyRows()[0]);
    const strip = screen.getByRole('region', { name: 'Selected hit' });
    await fireEvent.click(within(strip).getByRole('button', { name: '→ Terms' }));
    const kept = targetWords(7, corpusStore.current!.lang).map((c) => c.item);
    expect(kept).toEqual([...new Set(['casa', line(1).node])]);
  });

  it('Mod+K focuses the query input', async () => {
    render(App);
    await waitFor(() => expect(queryInput()).toBeInTheDocument());
    queryInput().blur();
    await fireEvent.keyDown(document.body, { key: 'k', ctrlKey: true });
    await waitFor(() => expect(document.activeElement).toBe(queryInput()));
  });

  it('Mod+K does nothing while a modal dialog is open', async () => {
    go('keyness');
    render(App);
    await fireEvent.keyDown(document.body, { key: '?' });
    await waitFor(() => expect(document.querySelector('dialog[open]')).not.toBeNull());
    await fireEvent.keyDown(document.body, { key: 'k', ctrlKey: true });
    await tick();
    expect(route.screen).toBe('keyness');
  });

  it('restores the query and options from route params and runs the search', async () => {
    go('concordance', { q: 'perro', unit: 'form', width: '5', sort: 'left' });
    render(Concordance);
    await waitFor(() => expect(searches()).toHaveLength(1));
    expect(queryInput().value).toBe('perro');
    const c = searches()[0];
    expect(c.params.get('q')).toBe('perro');
    expect(c.params.get('unit')).toBe('form');
    expect(c.params.get('width')).toBe('5');
    expect(c.params.get('sort')).toBe('left');
  });

  it('keeps the previous rows and selection while a new search is loading', async () => {
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[1]);
    const release = holdConcordance();
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await tick();
    expect(screen.getByRole('grid')).toHaveAttribute('aria-busy', 'true');
    expect(bodyRows()).toHaveLength(2);
    expect(screen.getByRole('region', { name: 'Selected hit' })).toHaveTextContent('left 2');
    release();
    await waitFor(() => expect(screen.getByRole('grid')).toHaveAttribute('aria-busy', 'false'));
    // same keys come back: the selection survives the refetch
    expect(screen.getByRole('region', { name: 'Selected hit' })).toHaveTextContent('left 2');
  });

  it('ignores a response that arrives after the corpus changed', async () => {
    render(Concordance);
    const release = holdConcordance();
    await fireEvent.input(queryInput(), { target: { value: 'casa' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    corpusStore.currentId = 2;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 2 } }));
    release();
    await new Promise((r) => setTimeout(r, 0));
    await tick();
    expect(bodyRows()).toHaveLength(0);
    expect(screen.queryByText(/hits ·/)).toBeNull();
  });

  it('Mod+E uses text selected in the table target cell as the translation', async () => {
    corpusStore.aligned = true;
    bi.body = { total: 1, lines: [line(1, { source: 'La casa grande', target: 'La casa grande' })] };
    render(TermDialog);
    render(Concordance);
    await fireEvent.click(screen.getByRole('switch', { name: 'Source + target' }));
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    selectText(bodyRows()[0].querySelector('.tgt')!);
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    await tick();
    const dlg = screen.getByRole('dialog', { name: 'Add term' });
    expect(within(dlg).getByLabelText('Source term')).toHaveValue('casa');
    expect(within(dlg).getByLabelText('Translation')).toHaveValue('La casa grande');
  });

  it('on the Target side, Mod+E never takes text from the aligned (source-language) column: it uses the hit', async () => {
    corpusStore.currentId = 2;
    corpusStore.aligned = true;
    bi.body = { total: 1, lines: [line(1, { source: 'La casa grande', target: 'Il grande palazzo' })] };
    render(Concordance);
    await fireEvent.click(screen.getByRole('switch', { name: 'Source + target' }));
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    selectText(bodyRows()[0].querySelector('.tgt')!);
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    await tick();
    expect(candidateFor.open).toBe(true);
    expect(candidateFor.word).toBe(line(1).node);
    candidateFor.open = false;
    // The strip's button follows the same rule.
    const strip = screen.getByRole('region', { name: 'Selected hit' });
    selectText(strip.querySelector('[data-side="target"]')!);
    await fireEvent.click(within(strip).getByRole('button', { name: /^Add as candidate for…/ }));
    expect(candidateFor.word).toBe(line(1).node);
  });

  it('Mod+E uses text selected in the detail strip as the source term', async () => {
    render(TermDialog);
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    const strip = screen.getByRole('region', { name: 'Selected hit' });
    selectText(within(strip).getByText('doc1'));
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    await tick();
    const dlg = screen.getByRole('dialog', { name: 'Add term' });
    expect(within(dlg).getByLabelText('Source term')).toHaveValue('doc1');
  });

  it('Mod+E ignores a selection outside the table and detail strip', async () => {
    render(TermDialog);
    render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    selectText(screen.getByText('2 hits · 2 documents'));
    await fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true });
    await tick();
    const dlg = screen.getByRole('dialog', { name: 'Add term' });
    expect(within(dlg).getByLabelText('Source term')).toHaveValue('casa');
    expect(within(dlg).getByLabelText('Translation')).toHaveValue('');
  });

  it('Mod+E is not active after the screen unmounts', async () => {
    const { unmount } = render(Concordance);
    await search('casa');
    await fireEvent.click(bodyRows()[0]);
    unmount();
    const e = new KeyboardEvent('keydown', { key: 'e', ctrlKey: true, bubbles: true, cancelable: true });
    document.body.dispatchEvent(e);
    expect(e.defaultPrevented).toBe(false);
    expect(termStore.open).toBe(false);
  });

  it('an older response arriving last does not overwrite the newer one', async () => {
    byQ = {
      old: { total: 1, lines: [line(1, { node: 'old' })] },
      new: { total: 1, lines: [line(3, { node: 'new' })] },
    };
    render(Concordance);
    const release = holdConcordance('old');
    await fireEvent.input(queryInput(), { target: { value: 'old' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await fireEvent.input(queryInput(), { target: { value: 'new' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(screen.getByText('new')).toBeInTheDocument());
    release();
    await new Promise((r) => setTimeout(r, 0));
    await tick();
    expect(screen.getByText('new')).toBeInTheDocument();
    expect(screen.queryByText('old')).toBeNull();
  });

  it('does not write a failing query to the URL', async () => {
    render(Concordance);
    await search('casa');
    conc = { status: 400, body: { detail: 'Bad query' } };
    await fireEvent.input(queryInput(), { target: { value: 'ca(' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(messages.current?.kind).toBe('err'));
    expect(window.location.hash).toContain('q=casa');
    expect(window.location.hash).not.toContain('ca(');
  });

  it('switching side starts an empty form; Back brings the Source search back on the Source corpus', async () => {
    go('concordance', { side: 'source' });
    render(App);
    await waitFor(() => expect(queryInput()).toBeInTheDocument());
    await search('casa');
    expect(route.params.q).toBe('casa');
    go('concordance', { side: 'target' });
    await waitFor(() => expect(corpusStore.currentId).toBe(2));
    await waitFor(() => expect(corpusStore.loaded).toBe(true));
    await tick();
    expect(queryInput().value).toBe('');
    expect(bodyRows()).toHaveLength(0);
    const before = searches().length;
    window.history.back();
    await waitFor(() => expect(route.params.side).toBe('source'));
    await waitFor(() => expect(queryInput().value).toBe('casa'));
    await waitFor(() => expect(screen.queryByText(/hits ·/)).toBeInTheDocument());
    const runs = searches().slice(before);
    expect(runs.length).toBeGreaterThan(0);
    // Never on the Target corpus: the search comes back against the Source side.
    expect(runs.every((c) => c.path === '/api/corpora/1/concordance')).toBe(true);
    expect(corpusStore.currentId).toBe(1);
  });

  it('persists the query and options in route params when searching', async () => {
    render(Concordance);
    await search('casa');
    expect(window.location.hash).toContain('q=casa');
    expect(window.location.hash).toContain('unit=lemma');
  });
});

describe('Concordance options (narrow)', () => {
  beforeEach(() => __setViewportForTests({ narrow: true }));
  afterEach(() => __setViewportForTests({ narrow: false }));

  const optionsBtn = () => screen.getByRole('button', { name: /Options/ });
  const open = async () => {
    await fireEvent.click(optionsBtn());
    await tick();
  };

  it('folds unit, width, sort, hits and the toggles behind an Options button', async () => {
    render(Concordance);
    await tick();
    expect(queryInput()).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Search' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Context width')).toBeNull();
    expect(screen.queryByLabelText('Hits')).toBeNull();
    expect(screen.queryByRole('switch')).toBeNull();
    expect(optionsBtn()).toHaveAttribute('aria-expanded', 'false');
    expect(optionsBtn()).toHaveTextContent('lemma');
    expect(optionsBtn()).toHaveTextContent('document');
    await open();
    expect(optionsBtn()).toHaveAttribute('aria-expanded', 'true');
    const panel = document.getElementById(optionsBtn().getAttribute('aria-controls')!)!;
    expect(within(panel).getByLabelText('Context width')).toBeInTheDocument();
    expect(within(panel).getAllByRole('switch').length).toBeGreaterThan(0);
    await open();
    expect(optionsBtn()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByLabelText('Context width')).toBeNull();
  });

  it('Enter in the query searches with the options set while it was open', async () => {
    render(Concordance);
    await tick();
    await open();
    await fireEvent.click(screen.getByRole('switch', { name: 'Case sensitive' }));
    const w = screen.getByLabelText('Context width') as HTMLInputElement;
    await fireEvent.input(w, { target: { value: '12' } });
    await open();
    await fireEvent.input(queryInput(), { target: { value: 'casa' } });
    await fireEvent.submit(queryInput().closest('form')!);
    await waitFor(() => expect(searches().length).toBe(1));
    expect(searches()[0].params.get('width')).toBe('12');
    expect(searches()[0].params.get('case_sensitive')).toBe('true');
    expect(optionsBtn()).toHaveTextContent('12');
  });

  it('shows an active toggle in the summary while closed', async () => {
    render(Concordance);
    await tick();
    await open();
    await fireEvent.click(screen.getByRole('switch', { name: 'Case sensitive' }));
    await open();
    expect(optionsBtn()).toHaveTextContent('Case sensitive');
    expect(optionsBtn()).not.toHaveTextContent('Ignore accents');
  });

  it('keeps the disclosure and the query across crossing 640px', async () => {
    render(Concordance);
    await tick();
    await fireEvent.input(queryInput(), { target: { value: 'casa' } });
    await open();
    __setViewportForTests({ narrow: false });
    await tick();
    expect(queryInput().value).toBe('casa');
    expect(screen.getByLabelText('Context width')).toBeInTheDocument();
    __setViewportForTests({ narrow: true });
    await tick();
    expect(queryInput().value).toBe('casa');
    expect(optionsBtn()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: '+ Term' })).toBeInTheDocument();
  });

  it('is the full toolbar at 640px and wider', async () => {
    __setViewportForTests({ narrow: false });
    render(Concordance);
    await tick();
    expect(screen.queryByRole('button', { name: /Options/ })).toBeNull();
    expect(screen.getByLabelText('Context width')).toBeInTheDocument();
  });
});
