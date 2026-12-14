import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Termbase from '../src/screens/Termbase.svelte';
import { ensureLanguageName } from '../src/lib/context.svelte';
import { CORPUS_CHANGED, corpusStore } from '../src/lib/corpus.svelte';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go, route } from '../src/lib/router.svelte';
import { targetHits } from '../src/lib/translations.svelte';
import { __setViewportForTests } from '../src/lib/viewport.svelte';
import type { Term } from '../src/lib/types';
import { project } from './fixtures';

const row = (id: number, concept_id: number, src_term: string, tgt_term: string, status = 'candidate'): Term => ({
  id,
  concept_id,
  project_id: 7,
  project: 'Acme',
  src_lang: 'es',
  tgt_lang: 'it',
  src_term,
  tgt_term,
  pos: '',
  status,
  domain: '',
  definition: '',
  notes: '',
  context: '',
  context_source: '',
  tgt_context: '',
  origin: 'manual',
  updated: '2026-01-01',
});
const base = () => [
  row(1, 10, 'vivienda', 'abitazione', 'approved'),
  row(2, 10, 'domicilio', 'abitazione', 'approved'),
  row(3, 11, 'seguro', 'protezione'),
  row(4, 12, 'protección', 'Protezione', 'approved'),
  row(5, 11, 'seguro', 'assicurazione'),
  row(6, 13, 'arnés', ''),
];

interface Call {
  method: string;
  path: string;
  body?: Record<string, unknown>;
  q: string | null;
}
let calls: Call[];
let rows: Term[];
let compareStatus: number;
let refused: string; // a comparison with this translation fails
let inTexts: Record<number, number>; // source hits by concept

const res = (status: number, body: unknown) => ({
  ok: status < 400,
  status,
  statusText: 'x',
  json: async () => body,
});
const measure = (candidate: string) => ({
  candidate,
  base_form: candidate.toLowerCase(),
  hits: candidate === 'assicurazione' ? 0 : 57,
  per_million: 1,
  docs: 19,
  total_docs: 41,
  share: 1,
  domain: 'domain',
});

beforeEach(() => {
  calls = [];
  rows = base();
  compareStatus = 200;
  refused = '';
  inTexts = { 11: 3, 12: 2 };
  corpusStore.list = [1, 2].map((id) => ({
    id,
    name: `C${id}`,
    lang: id === 1 ? 'es' : 'it',
    project_id: 7,
    is_reference: 0,
    role: id === 1 ? ('source' as const) : ('target' as const),
    docs: 1,
    tokens: 10,
  }));
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  projectStore.list = [project({ id: 7 })];
  messages.clear();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      const { pathname: p, searchParams } = new URL(url, 'http://x');
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path: p, body, q: searchParams.get('q') });
      if (p === '/api/terms') return res(200, rows);
      if (p === '/api/projects/7/translations') {
        const items = Object.entries(inTexts).map(([id, n]) => ({
          concept_id: Number(id),
          source_hits: n,
          source_docs: 1,
        }));
        return res(200, { settled: 2, total: 4, items });
      }
      const asked = p.match(/^\/api\/projects\/7\/translations\/(\d+)\/source-queries$/);
      if (asked) {
        const term = asked[1] === '11' ? 'seguro' : 'protección';
        return res(200, { queries: [{ term, query: term, hits: inTexts[Number(asked[1])] }] });
      }
      if (p === '/api/corpora/2/examples')
        return res(200, [{ sentence: 'La protezione è disponibile.', doc: 'a.txt', doc_id: 1 }]);
      if (p === '/api/corpora/1/concordance') {
        const node = searchParams.get('q');
        return res(200, { total: 3, lines: [{ doc_id: 1, pos: 4, doc: 'b.txt', left: 'el', node, right: 'cubre' }] });
      }
      if (p === '/api/projects/7/compare') {
        if ((body.candidates as string[]).includes(refused)) return res(500, { detail: 'compare broke' });
        return compareStatus < 400
          ? res(200, { rows: (body.candidates as string[]).map(measure) })
          : res(compareStatus, { detail: 'compare broke' });
      }
      if (p === '/api/corpora/2/concordance') {
        return res(200, {
          total: 57,
          lines: [{ doc_id: 1, pos: 4, doc: 'a.txt', left: 'la prima', node: 'protezione', right: 'disponibile' }],
        });
      }
      const one = p.match(/^\/api\/projects\/7\/translations\/(\d+)\/candidates\/(\d+)$/);
      if (one && method === 'PATCH') {
        rows = rows.map((r) => (r.id === Number(one[2]) ? { ...r, status: body.status as string } : r));
        return res(200, { candidates: [] });
      }
      if (one && method === 'DELETE') {
        rows = rows.filter((r) => r.id !== Number(one[2]));
        return res(200, {});
      }
      if (p === '/api/projects/7/translations/11/join') {
        rows = rows.map((r) => (r.concept_id === 12 ? { ...r, concept_id: 11 } : r));
        return res(200, { concept_id: 11, added_id: null, clashes: [], undo: [{ id: 4, concept_id: 12 }] });
      }
      if (p === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
      return res(404, { detail: 'nope' });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  __setViewportForTests({ stacked: false });
  go('termbase');
});

const compares = () =>
  calls.filter((c) => c.path === '/api/projects/7/compare').map((c) => c.body!.candidates as string[]);
const bodyRows = () => screen.queryAllByRole('row').filter((r) => r.closest('tbody'));
const panelHeading = () => screen.queryByRole('heading', { level: 2 });
const listRow = (name: RegExp) => screen.getAllByRole('row', { name })[0];

async function mountView(params: Record<string, string> = {}) {
  go('termbase', { view: 'translation', ...params });
  render(Termbase);
  await waitFor(() => expect(bodyRows().length).toBeGreaterThan(0));
}

async function openPanel(term = 'protezione') {
  await fireEvent.click(within(listRow(new RegExp(term, 'i'))).getByRole('button', { name: term }));
}

describe('targetHits', () => {
  it('measures in batches of ten', async () => {
    const seen: number[] = [];
    await targetHits(
      7,
      Array.from({ length: 23 }, (_, i) => `t${i}`),
      (r) => seen.push(r.length),
    );
    expect(compares().map((c) => c.length)).toEqual([10, 10, 3]);
    expect(seen).toEqual([10, 10, 3]);
  });
});

describe('Termbase: by translation', () => {
  it('switches views from the top bar', async () => {
    go('termbase');
    render(Termbase);
    await waitFor(() => expect(bodyRows().length).toBeGreaterThan(0));
    await fireEvent.click(screen.getByRole('button', { name: 'By translation' }));
    expect(route.params.view).toBe('translation');
    expect(screen.queryByRole('checkbox', { name: /^Select/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Sort by')).not.toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: 'By source term' }));
    expect(route.params.view).toBeUndefined();
    expect(screen.getByRole('checkbox', { name: 'Select vivienda' })).toBeInTheDocument();
  });

  it('shows each translation once with the terms it serves', async () => {
    await mountView();
    const r = screen.getByRole('row', { name: /protezione/ });
    expect(r).toHaveTextContent('seguro');
    expect(r).toHaveTextContent('protección');
    await fireEvent.click(within(r).getByRole('button', { name: 'protezione' }));
    await fireEvent.click(screen.getByRole('button', { name: 'seguro' }));
    expect(route.params).toMatchObject({ concept: '11' });
    expect(route.params.view).toBeUndefined();
    expect(route.params.translation).toBeUndefined();
  });

  it('lists A to Z, leaving out terms without translation, with the hits once known', async () => {
    await mountView();
    expect(bodyRows().map((r) => r.querySelector('button')!.textContent)).toEqual([
      'abitazione',
      'assicurazione',
      'protezione',
    ]);
    expect(document.body).not.toHaveTextContent('arnés');
    expect(within(listRow(/abitazione/)).getByText('vivienda')).toHaveClass('approved');
    await waitFor(() => expect(listRow(/protezione/)).toHaveTextContent('57'));
    expect(compares()).toEqual([['abitazione', 'assicurazione', 'protezione']]);
  });

  it('keeps the filters, still naming every term a translation serves', async () => {
    await mountView({ q: 'segu' });
    expect(bodyRows()).toHaveLength(2);
    expect(listRow(/protezione/)).toHaveTextContent('protección');
    await fireEvent.input(screen.getByLabelText('Search terms'), { target: { value: 'arn' } });
    expect(screen.getByText('No entry matches the filter')).toBeInTheDocument();
  });

  it('measures only the rows rendered, ten at a time', async () => {
    rows = Array.from({ length: 205 }, (_, i) => row(i + 1, i + 1, `s${i}`, `t${String(i).padStart(3, '0')}`));
    await mountView();
    expect(bodyRows()).toHaveLength(200);
    await waitFor(() => expect(compares().flat()).toHaveLength(200));
    expect(compares().every((c) => c.length === 10)).toBe(true);
    await fireEvent.click(screen.getByRole('button', { name: 'Show more' }));
    expect(bodyRows()).toHaveLength(205);
    await waitFor(() => expect(compares().flat()).toHaveLength(205));
  });

  it('says what went wrong with the counting, and counts again when the documents change', async () => {
    compareStatus = 500;
    await mountView();
    await waitFor(() => expect(messages.current?.text).toBe('compare broke'));
    expect(listRow(/protezione/)).toHaveTextContent('—');
    compareStatus = 200;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: 1 } }));
    await waitFor(() => expect(listRow(/protezione/)).toHaveTextContent('57'));
  });

  const many = (n: number) =>
    Array.from({ length: n }, (_, i) => row(i + 1, i + 1, `s${i}`, `t${String(i).padStart(3, '0')}`));
  const cells = () =>
    bodyRows()
      .filter((r) => r.querySelector('[data-translation]'))
      .map((r) => r.lastElementChild!.textContent!.trim());

  it('gives up a batch that fails, measures the rest, and says so once', async () => {
    rows = many(25);
    refused = 't000';
    const say = vi.spyOn(messages, 'say');
    await mountView();
    await waitFor(() => expect(cells().slice(10)).toEqual(Array(15).fill('57')));
    expect(cells().slice(0, 10)).toEqual(Array(10).fill('—'));
    expect(compares().map((c) => c.length)).toEqual([10, 10, 5]);
    // A later change does not ask for the failed batch again.
    await openPanel('t012');
    await fireEvent.input(screen.getByLabelText('Search terms'), { target: { value: 's' } });
    await new Promise((done) => setTimeout(done, 20));
    expect(compares()).toHaveLength(3);
    expect(say.mock.calls).toEqual([['compare broke', 'err']]);
    say.mockRestore();
  });

  it('says the error once when every batch fails', async () => {
    rows = many(25);
    compareStatus = 500;
    const say = vi.spyOn(messages, 'say');
    await mountView();
    await waitFor(() => expect(cells()).toEqual(Array(25).fill('—')));
    expect(compares()).toHaveLength(3);
    expect(say).toHaveBeenCalledTimes(1);
    say.mockRestore();
  });

  it('never asks for a translation over 200 characters, even when it is the open one', async () => {
    const long = 'a'.repeat(201);
    const longest = 'b'.repeat(200);
    rows = [row(1, 1, 'uno', long), row(2, 2, 'dos', longest), row(3, 3, 'tres', 'tre')];
    await mountView({ translation: long });
    await waitFor(() => expect(cells().slice(1)).toEqual(['57', '57']));
    expect(cells()[0]).toBe('—');
    expect(compares().flat().sort()).toEqual([longest, 'tre']);
    expect(panelHeading()!.closest('header')).toHaveTextContent('—');
  });

  it('shows the hits and the terms served in the panel', async () => {
    await mountView();
    await openPanel();
    expect(route.params.translation).toBe('protezione');
    expect(panelHeading()).toHaveTextContent('protezione');
    await waitFor(() => expect(screen.getByText('Hits: 57 · target texts: 19/41')).toBeInTheDocument());
    expect(screen.getByLabelText('Status of protezione: protección')).toHaveValue('approved');
    expect(screen.getAllByRole('button', { name: 'Same meaning?' })).toHaveLength(1);
  });

  const toggle = (term: string) => screen.getByRole('button', { name: `Lines of “${term}”` });
  const sourceGroup = () => screen.getAllByRole('group', { name: /^Source · / })[0];
  const marked = (term: string) => within(sourceGroup()).queryByText(term, { selector: 'mark' });

  it('opens the lines of the first entry found, and the others on demand', async () => {
    await mountView();
    await openPanel();
    await waitFor(() => expect(marked('seguro')).toBeInTheDocument());
    expect(toggle('seguro')).toHaveAttribute('aria-expanded', 'true');
    expect(toggle('protección')).toHaveAttribute('aria-expanded', 'false');
    await fireEvent.click(toggle('seguro'));
    expect(marked('seguro')).not.toBeInTheDocument();
    await fireEvent.click(toggle('protección'));
    await waitFor(() => expect(marked('protección')).toBeInTheDocument());
  });

  it('starts afresh when another translation is opened', async () => {
    await mountView();
    await openPanel();
    await fireEvent.click(toggle('seguro'));
    await openPanel('assicurazione');
    await waitFor(() => expect(toggle('seguro')).toHaveAttribute('aria-expanded', 'true'));
  });

  it('offers no lines for an entry not in the texts, and asks nothing for it', async () => {
    inTexts = { 12: 2 };
    await mountView();
    await openPanel();
    await waitFor(() => expect(toggle('protección')).toHaveAttribute('aria-expanded', 'true'));
    expect(screen.queryByRole('button', { name: 'Lines of “seguro”' })).not.toBeInTheDocument();
    expect(sourceGroup()).toHaveTextContent('Not found in the texts to translate');
    expect(calls.some((c) => c.path === '/api/projects/7/translations/11/source-queries')).toBe(false);
  });

  it('asks for the source lines again when the documents change', async () => {
    await mountView();
    await openPanel();
    const asked = () => calls.filter((c) => c.path === '/api/projects/7/translations/11/source-queries').length;
    const fetched = () => calls.filter((c) => c.path === '/api/corpora/1/concordance').length;
    await waitFor(() => expect(fetched()).toBe(1));
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: 1 } }));
    await waitFor(() => expect(asked()).toBe(2));
    // The count is the same, the texts may not be: the lines are read again too.
    await waitFor(() => expect(fetched()).toBe(2));
  });

  const exampled = () => calls.some((c) => c.path === '/api/corpora/2/examples');

  it('shows one example sentence from the target documents', async () => {
    await mountView();
    await openPanel();
    await waitFor(() => expect(screen.getByText('La protezione è disponibile.')).toBeInTheDocument());
  });

  it('prefers the stored example of this translation, and no other', async () => {
    rows = rows.map((r) =>
      r.id === 3
        ? { ...r, tgt_context: 'Esempio salvato.' }
        : r.id === 5
          ? { ...r, tgt_context: 'Di un’altra traduzione.' }
          : r,
    );
    await mountView();
    await openPanel();
    expect(screen.getByText('Esempio salvato.')).toBeInTheDocument();
    expect(screen.queryByText('Di un’altra traduzione.')).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('Hits: 57 · target texts: 19/41')).toBeInTheDocument());
    expect(exampled()).toBe(false);
  });

  it('shows no example for a translation not found', async () => {
    await mountView();
    await openPanel('assicurazione');
    await waitFor(() => expect(screen.getByText('Not found in the target documents')).toBeInTheDocument());
    expect(exampled()).toBe(false);
  });

  it('asks for the example again when the documents change', async () => {
    await mountView();
    await openPanel();
    const asked = () => calls.filter((c) => c.path === '/api/corpora/2/examples').length;
    await waitFor(() => expect(asked()).toBe(1));
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 2, from: 2 } }));
    await waitFor(() => expect(asked()).toBe(2));
  });

  it('saves a status at once', async () => {
    await mountView();
    await openPanel();
    await fireEvent.change(screen.getByLabelText('Status of protezione: seguro'), { target: { value: 'forbidden' } });
    await waitFor(() => expect(within(listRow(/protezione/)).getByText('seguro')).toHaveClass('forbidden'));
    expect(calls.find((c) => c.method === 'PATCH')).toMatchObject({
      path: '/api/projects/7/translations/11/candidates/3',
      body: { status: 'forbidden' },
    });
  });

  it('removes the translation from one term, and closes the panel with the last', async () => {
    await mountView();
    await openPanel('abitazione');
    await fireEvent.click(screen.getByRole('button', { name: 'Remove abitazione: vivienda · domicilio' }));
    await waitFor(() => expect(panelHeading()).not.toBeInTheDocument());
    expect(calls.filter((c) => c.method === 'DELETE').map((c) => c.path)).toEqual([
      '/api/projects/7/translations/10/candidates/1',
      '/api/projects/7/translations/10/candidates/2',
    ]);
    expect(route.params.translation).toBeUndefined();
    await waitFor(() => expect(document.activeElement).toHaveTextContent('assicurazione'));
  });

  it('joins into the first listed on Same meaning?, offering to undo', async () => {
    await mountView();
    await openPanel();
    await fireEvent.click(screen.getByRole('button', { name: 'Same meaning?' }));
    await waitFor(() => expect(screen.getByText('Joined as synonyms')).toBeInTheDocument());
    expect(calls.find((c) => c.path.endsWith('/join'))!.body).toEqual({ concept_ids: [12] });
    await waitFor(() => expect(screen.getByRole('button', { name: 'seguro · protección' })).toBeInTheDocument());
    expect(panelHeading()).toHaveTextContent('protezione');
  });

  it('closes with Close or Esc, giving the focus back to the row', async () => {
    await mountView();
    await openPanel();
    await fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(panelHeading()).not.toBeInTheDocument();
    await waitFor(() => expect(document.activeElement).toHaveTextContent('protezione'));
    await openPanel();
    await fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => expect(panelHeading()).not.toBeInTheDocument());
    expect(route.params.translation).toBeUndefined();
  });

  it('shows one pane at a time when stacked', async () => {
    __setViewportForTests({ stacked: true });
    await mountView();
    await openPanel();
    expect(screen.queryByRole('row', { name: /abitazione/ })).not.toBeInTheDocument();
    expect(document.activeElement).toBe(panelHeading());
    await fireEvent.click(screen.getByRole('button', { name: /Back/ }));
    expect(screen.getByRole('row', { name: /abitazione/ })).toBeInTheDocument();
  });
});

describe('the translation panel: sides', () => {
  it('marks the panel Target then Source, and names the languages once known', async () => {
    await mountView();
    await openPanel();
    const groups = () => screen.getAllByRole('group', { name: /^(Source|Target) · / });
    expect(groups().map((g) => g.dataset.side)).toEqual(['target', 'source']);
    expect(within(groups()[0]).getByRole('heading', { level: 2 })).toHaveTextContent(/protezione/i);
    expect(within(groups()[1]).getByRole('table')).toBeInTheDocument();
    await ensureLanguageName();
    await waitFor(() => expect(screen.getAllByRole('group', { name: 'Target · Italian' })).toHaveLength(1));
  });
});
