import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Termbase from '../src/screens/Termbase.svelte';
import TermDialog from '../src/screens/TermDialog.svelte';
import { CORPUS_CHANGED, corpusStore } from '../src/lib/corpus.svelte';
import { messages } from '../src/lib/messages.svelte';
import { progressStore } from '../src/lib/progress.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go, route } from '../src/lib/router.svelte';
import { TERM_SAVED, termStore } from '../src/lib/term.svelte';
import { __setViewportForTests } from '../src/lib/viewport.svelte';
import type { JoinResult, Term } from '../src/lib/types';
import { project } from './fixtures';

const row = (
  id: number,
  concept_id: number,
  src_term: string,
  tgt_term: string,
  status = 'candidate',
  over: Partial<Term> = {},
): Term => ({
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
  updated: `2026-01-0${id}`,
  ...over,
});
const base = () => [
  row(1, 10, 'vivienda', 'abitazione'),
  row(2, 10, 'domicilio', 'Abitazione', 'approved'),
  row(3, 11, 'seguro', 'protezione'),
  row(4, 12, 'protección', 'protezione', 'approved'),
  row(5, 13, 'arnés', ''),
];

interface Call {
  method: string;
  path: string;
  params: URLSearchParams;
  body?: Record<string, unknown>;
}
let calls: Call[];
let rows: Term[];
let hits: Record<number, [number, number]>;
let listStatus: number;
let gate: Promise<void> | null;
let patchStatus: number;
let entryExample: string;
let joined: JoinResult;
let joinGate: Promise<void> | null;

const res = (status: number, body: unknown) => ({
  ok: status < 400,
  status,
  statusText: 'x',
  json: async () => body,
});

// Corpora 1 and 2 are the source and target sides of project 7; corpus 3 is the source side of project 8.
const corpus = (id: number, project_id: number, role: 'source' | 'target' = 'source') => ({
  id,
  name: `C${id}`,
  lang: role === 'source' ? 'es' : 'it',
  project_id,
  is_reference: 0,
  role,
  docs: 1,
  tokens: 10,
});

beforeEach(() => {
  calls = [];
  rows = base();
  hits = { 10: [64, 7], 11: [42, 1], 12: [12, 2], 13: [18, 3] };
  listStatus = 200;
  gate = null;
  patchStatus = 200;
  entryExample = '';
  joinGate = null;
  joined = {
    concept_id: 10,
    added_id: null,
    clashes: [{ translation: 'abitazione', status: 'approved' }],
    undo: [{ id: 3, concept_id: 11, status: 'candidate', joined_status: 'approved' }],
  };
  corpusStore.list = [corpus(1, 7), corpus(2, 7, 'target'), corpus(3, 8)];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  projectStore.list = [project({ id: 7 }), project({ id: 8, name: 'Beta', source_corpus_id: 3, target_corpus_id: 4 })];
  messages.clear();
  termStore.open = false;
  go('termbase');
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      const u = new URL(url, 'http://x');
      calls.push({
        method,
        path: u.pathname,
        params: u.searchParams,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
      const p = u.pathname;
      if (p === '/api/terms' && method === 'GET') {
        // The answer is the one of the moment of the request, whenever it arrives.
        const answer = res(
          listStatus,
          listStatus < 400 ? (u.searchParams.get('project') === '7' ? rows : []) : { detail: 'boom' },
        );
        if (gate) await gate;
        return answer;
      }
      if (/^\/api\/projects\/\d+\/translations$/.test(p)) {
        const items = Object.entries(hits).map(([id, [h, d]]) => ({
          concept_id: Number(id),
          source_hits: h,
          source_docs: d,
        }));
        return res(200, { settled: 2, total: 4, items });
      }
      if (/^\/api\/projects\/7\/translations\/\d+$/.test(p))
        return res(200, { entry: { example: entryExample }, candidates: [] });
      if (/^\/api\/terms\/\d+$/.test(p) && method === 'PATCH') return res(200, { ok: true });
      if (p === '/api/terms' && method === 'PATCH')
        return res(patchStatus, patchStatus < 400 ? { updated: 3 } : { detail: 'refused' });
      if (p === '/api/terms/delete' && method === 'POST') return res(200, { deleted: 2 });
      if (p === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
      if (p === '/api/projects/7/compare') return res(200, { rows: [] });
      if (/^\/api\/projects\/7\/translations\/\d+\/join$/.test(p)) {
        if (joinGate) await joinGate;
        return res(200, joined);
      }
      if (p === '/api/projects/7/translations/restore')
        return { ok: true, status: 204, statusText: '', json: async () => null };
      return res(404, { detail: 'nope' });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  progressStore.total = 0;
  progressStore.loaded = false;
  __setViewportForTests({ stacked: false });
  go('termbase');
});

const listCalls = () => calls.filter((c) => c.path === '/api/terms' && c.method === 'GET');
// The panel's comparison is a POST that only reads.
const writes = () => calls.filter((c) => c.method !== 'GET' && !c.path.endsWith('/compare'));
const bodyRows = () => screen.queryAllByRole('row').slice(1);
/** The first source term of each row shown. */
const firstTerms = () => bodyRows().map((r) => r.querySelector('button')!.textContent!.trim());
const panelHeading = () => screen.queryByRole('heading', { level: 2 });
const open = (name: string) => fireEvent.click(screen.getByRole('button', { name }));
const tickTerm = (term: string) => fireEvent.click(screen.getByRole('checkbox', { name: `Select ${term}` }));
const bulk = () => screen.getByRole('group', { name: 'Bulk actions' });
const bulkStatus = (value: string) =>
  fireEvent.change(within(bulk()).getByLabelText('Set status…'), { target: { value } });

async function mount() {
  render(Termbase);
  await waitFor(() => expect(bodyRows().length).toBeGreaterThan(0));
}

describe('Termbase: the list', () => {
  it('lists one row per concept, no language pair', async () => {
    await mount();
    expect(screen.getAllByRole('row').slice(1)).toHaveLength(4);
    expect(screen.getByRole('row', { name: /vivienda/ })).toHaveTextContent('domicilio');
    expect(document.body).not.toHaveTextContent('es→it');
    expect(screen.getByRole('row', { name: /seguro/ })).toHaveTextContent('also: protección');
  });

  it('reads the whole termbase and the hits of the current project, and keeps the progress current', async () => {
    await mount();
    expect(listCalls()).toHaveLength(1);
    expect([listCalls()[0].params.get('project'), listCalls()[0].params.get('limit')]).toEqual(['7', '20000']);
    expect(calls.find((c) => c.path === '/api/projects/7/translations')!.params.get('filter')).toBe('all');
    expect(progressStore).toMatchObject({ total: 4, loaded: true });
    expect(progressStore.used).toContain('abitazione');
    expect(screen.getByText('2 of 4 settled')).toBeInTheDocument();
  });

  it('shows chips with the status in more than colour, the hits, and a term still to translate', async () => {
    rows.push(row(6, 12, 'protección', 'riparo', 'forbidden'));
    await mount();
    const protection = screen.getByRole('row', { name: /protección/ });
    expect(protection).toHaveTextContent('✓ protezione');
    expect(within(protection).getByText('riparo')).toHaveClass('forbidden');
    expect(within(protection).getByText('Forbidden')).toHaveClass('sr-only');
    expect(screen.getByRole('row', { name: /arnés/ })).toHaveTextContent('no translation yet');
    expect(screen.getByRole('row', { name: /vivienda/ })).toHaveTextContent('64');
  });

  it('sorts by hits, or by term or last change, from the address', async () => {
    await mount();
    expect(firstTerms()).toEqual(['vivienda', 'seguro', 'arnés', 'protección']);
    await fireEvent.change(screen.getByLabelText('Sort by'), { target: { value: 'term' } });
    expect(firstTerms()).toEqual(['arnés', 'protección', 'seguro', 'vivienda']);
    expect(route.params.sort).toBe('term');
    await fireEvent.change(screen.getByLabelText('Sort by'), { target: { value: 'updated' } });
    expect(firstTerms()).toEqual(['arnés', 'protección', 'seguro', 'vivienda']);
    expect(listCalls()).toHaveLength(1);
  });

  it('filters in the browser and keeps the filters in the address', async () => {
    await mount();
    await fireEvent.click(screen.getByRole('button', { name: 'To settle (2)' }));
    expect(firstTerms()).toEqual(['seguro', 'arnés']);
    expect(route.params.open).toBe('1');
    await fireEvent.click(screen.getByRole('button', { name: 'All' }));
    await fireEvent.input(screen.getByLabelText('Search terms'), { target: { value: 'domic' } });
    expect(firstTerms()).toEqual(['vivienda']);
    expect(route.params.q).toBe('domic');
    await fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    await fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'approved' } });
    expect(firstTerms()).toEqual(['vivienda', 'protección']);
    expect(route.params.status).toBe('approved');
    expect(listCalls()).toHaveLength(1);
  });

  it('filters by domain, part of speech and date', async () => {
    rows[2] = { ...rows[2], domain: 'climbing', pos: 'noun', updated: '2026-03-01' };
    await mount();
    for (const [label, value] of [
      ['Domain', 'climbing'],
      ['Part of speech', 'noun'],
      ['Modified since', '2026-02-01'],
    ]) {
      const field = screen.getByLabelText(label);
      await fireEvent.input(field, { target: { value } });
      await fireEvent.change(field);
      expect(firstTerms()).toEqual(['seguro']);
      await fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    }
    expect(termStore.domains).toEqual(['climbing']);
  });

  it('restores the filters from the address and loads once the corpus store has loaded', async () => {
    corpusStore.loaded = false;
    go('termbase', { status: 'approved', q: 'prot', sort: 'term', open: '' });
    render(Termbase);
    await Promise.resolve();
    expect(listCalls()).toHaveLength(0);
    corpusStore.loaded = true;
    await waitFor(() => expect(firstTerms()).toEqual(['protección']));
    expect((screen.getByLabelText('Status') as HTMLSelectElement).value).toBe('approved');
    expect((screen.getByLabelText('Search terms') as HTMLInputElement).value).toBe('prot');
  });

  it('says when no entry matches, and offers an import for an empty termbase', async () => {
    await mount();
    await fireEvent.input(screen.getByLabelText('Search terms'), { target: { value: 'zzz' } });
    expect(screen.getByText('No entry matches the filter')).toBeInTheDocument();
    expect(screen.queryByText('No entries here yet.')).toBeNull();
  });

  it('shows an empty state when there are no entries', async () => {
    rows = [];
    render(Termbase);
    await waitFor(() => expect(screen.getByText('No entries here yet.')).toBeInTheDocument());
  });

  it('renders 200 rows and then Show more', async () => {
    rows = Array.from({ length: 250 }, (_, i) => row(i + 1, i + 1, `term${i + 1}`, ''));
    await mount();
    expect(bodyRows()).toHaveLength(200);
    await open('Show more');
    expect(bodyRows()).toHaveLength(250);
    expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull();
  });

  it('asks for a project when there is none, and requests nothing', async () => {
    corpusStore.list = [];
    corpusStore.currentId = null;
    render(Termbase);
    expect(screen.getByText('Start or choose a project first.')).toBeInTheDocument();
    await Promise.resolve();
    expect(listCalls()).toHaveLength(0);
  });

  it('reloads after a saved term and a corpus change, keeping the rows when it fails', async () => {
    await mount();
    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    await waitFor(() => expect(listCalls()).toHaveLength(2));
    corpusStore.currentId = 2;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED));
    await waitFor(() => expect(listCalls()).toHaveLength(3));
    expect(listCalls()[2].params.get('project')).toBe('7');
    listStatus = 500;
    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    await waitFor(() => expect(messages.current?.text).toBe('boom'));
    expect(bodyRows()).toHaveLength(4);
  });

  it('ignores a stale response', async () => {
    await mount();
    let release: () => void = () => {};
    gate = new Promise<void>((r) => (release = r));
    rows = [row(8, 80, 'old', '')];
    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    gate = null;
    rows = [row(9, 90, 'new', '')];
    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    await waitFor(() => expect(firstTerms()).toEqual(['new']));
    release();
    await new Promise((r) => setTimeout(r, 10));
    expect(firstTerms()).toEqual(['new']);
  });

  it('export links carry the format, the project and the approved-only flag', async () => {
    await mount();
    const href = (name: string) => new URL(screen.getByRole('link', { name }).getAttribute('href')!, 'http://x');
    for (const [name, fmt] of [
      ['TBX (ISO 2019)', 'tbx'],
      ['TBX 2008 (most CAT tools)', 'tbx2'],
      ['Excel', 'xlsx'],
      ['CSV', 'csv'],
    ]) {
      const u = href(name);
      expect(u.pathname).toBe('/api/terms/export');
      expect(u.searchParams.get('format')).toBe(fmt);
      expect(u.searchParams.get('status')).toBe('approved,admitted');
      expect(u.searchParams.get('project')).toBe('7');
    }
    await fireEvent.click(screen.getByRole('switch', { name: 'Include candidates' }));
    expect(href('CSV').searchParams.get('status')).toBe('approved,admitted,candidate');
  });

  it('+ Term opens the dialog for the project, on the Target side too', async () => {
    corpusStore.currentId = 2;
    await mount();
    await open('+ Term');
    expect(termStore.open).toBe(true);
    expect(termStore.draft.src_term).toBe('');
    expect(termStore.ctx).toMatchObject({ project_id: 7, src_lang: 'es', tgt_lang: 'it' });
    expect(termStore.ctx).not.toHaveProperty('concept_id');
  });
});

describe('Termbase: the panel', () => {
  it('opens and closes the panel', async () => {
    await mount();
    await fireEvent.click(screen.getByRole('button', { name: 'seguro' }));
    expect(screen.getByRole('heading', { level: 2, name: 'seguro' })).toBeVisible();
    await fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('heading', { level: 2 })).toBeNull();
  });

  it('ignores a link to a concept that is gone', async () => {
    go('termbase', { concept: '999' });
    await mount();
    expect(screen.queryByRole('heading', { level: 2 })).toBeNull();
    expect(messages.current?.kind).not.toBe('err');
  });

  it('opens the concept of the address and follows a later link', async () => {
    go('termbase', { concept: '10' });
    await mount();
    expect(screen.getByRole('heading', { level: 2, name: 'vivienda · domicilio' })).toBeVisible();
    go('termbase', { concept: '13' });
    expect(await screen.findByRole('heading', { level: 2, name: 'arnés' })).toBeVisible();
  });

  it('heads the panel with the grammar, the hits and the stored example; ✕ closes it', async () => {
    rows[0] = { ...rows[0], pos: 'noun', src_gender: 'feminine', context: 'Una vivienda nueva.' };
    await mount();
    await open('vivienda');
    expect(screen.getByText('noun, feminine')).toBeInTheDocument();
    expect(screen.getByText('64 in 7 texts to translate')).toBeInTheDocument();
    expect(screen.getByText('Una vivienda nueva.')).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/projects/7/translations/10')).toBe(false);
    await open('Close');
    expect(panelHeading()).toBeNull();
    expect(route.params.concept).toBeUndefined();
    expect(screen.getByRole('button', { name: 'vivienda' })).toHaveFocus();
  });

  it('takes an example from the source texts when no entry stores one', async () => {
    entryExample = 'Coloca un seguro.';
    await mount();
    await open('seguro');
    expect(await screen.findByText('Coloca un seguro.')).toBeInTheDocument();
  });

  it('never asks the concept endpoints about a row without a concept', async () => {
    rows = [row(1, 1, 'suelta', '', 'candidate', { concept_id: null })];
    hits = {};
    await mount();
    await open('suelta');
    expect(screen.getByRole('heading', { level: 2, name: 'suelta' })).toBeInTheDocument();
    expect(calls.some((c) => /\/translations\/-?\d+$/.test(c.path))).toBe(false);
  });

  it('leaves Escape to an open dialog and to a child that handled it', async () => {
    await mount();
    await open('seguro');
    await open('Delete');
    await fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.getByRole('heading', { level: 2, name: 'seguro' })).toBeInTheDocument();
    await fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }));
    const event = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    event.preventDefault();
    window.dispatchEvent(event);
    await Promise.resolve();
    expect(screen.getByRole('heading', { level: 2, name: 'seguro' })).toBeInTheDocument();
  });

  it('shows one or the other when stacked, with Back', async () => {
    __setViewportForTests({ stacked: true });
    await mount();
    await open('seguro');
    // The list is gone from view (the panel has a table of its own).
    expect(screen.queryByRole('checkbox', { name: 'Select seguro' })).toBeNull();
    expect(screen.queryByRole('toolbar')).toBeNull();
    await open('Back');
    expect(panelHeading()).toBeNull();
    expect(screen.getByRole('table')).toBeInTheDocument();
  });

  it('Delete asks first, then moves every entry of the concept to the Trash', async () => {
    await mount();
    await open('vivienda');
    await open('Delete');
    expect(writes()).toHaveLength(0);
    rows = rows.filter((r) => r.concept_id !== 10);
    await fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    expect(writes()).toMatchObject([{ method: 'POST', path: '/api/terms/delete', body: { ids: [1, 2] } }]);
    expect(panelHeading()).toBeNull();
    await waitFor(() => expect(route.params.concept).toBeUndefined());
  });

  it('closes on a project change, and a late answer of the old project does not come back', async () => {
    await mount();
    await open('seguro');
    let release: () => void = () => {};
    gate = new Promise<void>((r) => (release = r));
    window.dispatchEvent(new CustomEvent(TERM_SAVED)); // a load of project 7 that stays in flight
    gate = null;
    corpusStore.currentId = 3;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED));
    await waitFor(() => expect(screen.getByText('No entries here yet.')).toBeInTheDocument());
    expect(listCalls().map((c) => c.params.get('project'))).toEqual(['7', '7', '8']);
    expect(panelHeading()).toBeNull();
    expect(route.params.concept).toBeUndefined();
    release();
    await new Promise((r) => setTimeout(r, 10));
    expect(screen.queryByRole('table')).toBeNull();
  });
});

describe('Termbase: bulk actions', () => {
  it('asks before a status reaches more translations than ticked terms, then sends exactly those rows', async () => {
    rows.push(row(6, 11, 'seguro', 'assicurazione'));
    await mount();
    expect(screen.queryByRole('group', { name: 'Bulk actions' })).toBeNull();
    await tickTerm('vivienda');
    await tickTerm('seguro');
    expect(within(bulk()).getByText('2 selected')).toBeInTheDocument();
    await bulkStatus('approved');
    const dlg = screen.getByRole('dialog');
    expect(dlg).toHaveTextContent('3 translations');
    expect(writes()).toHaveLength(0);
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Apply' }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toMatchObject({
      method: 'PATCH',
      path: '/api/terms',
      body: { ids: [1, 2, 3, 6], status: 'approved' },
    });
    await waitFor(() => expect(messages.current?.text).toBe('3 entries updated.'));
    expect(listCalls()).toHaveLength(2);
  });

  it('does not ask when each ticked term has one translation, however many rows carry it', async () => {
    await mount();
    await tickTerm('vivienda');
    await tickTerm('seguro');
    await bulkStatus('admitted');
    expect(screen.queryByRole('dialog')).toBeNull();
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0].body).toEqual({ ids: [1, 2, 3], status: 'admitted' });
  });

  it('cancelling the confirmation changes nothing and the status can be chosen again', async () => {
    rows.push(row(6, 11, 'seguro', 'assicurazione'));
    await mount();
    await tickTerm('seguro');
    await bulkStatus('approved');
    await fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }));
    expect(writes()).toHaveLength(0);
    expect((within(bulk()).getByLabelText('Set status…') as HTMLSelectElement).value).toBe('');
  });

  it('sends nothing when a ticked term has no translation, except for candidate', async () => {
    await mount();
    await tickTerm('vivienda');
    await tickTerm('arnés');
    await bulkStatus('approved');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(writes()).toHaveLength(0);
    expect(messages.current).toMatchObject({ kind: 'err' });
    expect(messages.current?.text).toContain('arnés');
    await bulkStatus('candidate');
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0].body).toEqual({ ids: [1, 2, 5], status: 'candidate' });
  });

  it('sends only the rows with a translation of a concept that has one', async () => {
    rows.push(row(6, 11, 'amarre', ''));
    await mount();
    await tickTerm('seguro');
    await bulkStatus('approved');
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0].body).toEqual({ ids: [3], status: 'approved' });
  });

  it('sets the domain and deletes with every row of the ticked terms; select all takes every match', async () => {
    await mount();
    await fireEvent.click(screen.getByRole('checkbox', { name: 'Select every matching term' }));
    expect(within(bulk()).getByText('4 selected')).toBeInTheDocument();
    await fireEvent.input(within(bulk()).getByLabelText('Set domain'), { target: { value: 'law' } });
    await fireEvent.click(within(bulk()).getByRole('button', { name: 'Apply' }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0].body).toEqual({ ids: [1, 2, 3, 5, 4], domain: 'law' });
    await waitFor(() => expect(within(bulk()).getByRole('button', { name: 'Delete selected' })).toBeEnabled());
    await fireEvent.click(within(bulk()).getByRole('button', { name: 'Delete selected' }));
    expect(writes()).toHaveLength(1);
    await fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete selected' }));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(writes()[1]).toMatchObject({ path: '/api/terms/delete', body: { ids: [1, 2, 3, 5, 4] } });
  });

  it('acts only on ticked terms that the filters show', async () => {
    await mount();
    await tickTerm('vivienda');
    await tickTerm('seguro');
    await fireEvent.input(screen.getByLabelText('Search terms'), { target: { value: 'segur' } });
    expect(within(bulk()).getByText('1 selected')).toBeInTheDocument();
    await bulkStatus('admitted');
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0].body).toEqual({ ids: [3], status: 'admitted' });
  });

  it('reports a refused change', async () => {
    patchStatus = 400;
    await mount();
    await tickTerm('seguro');
    await bulkStatus('forbidden');
    await waitFor(() => expect(messages.current?.text).toBe('refused'));
    expect((within(bulk()).getByLabelText('Set status…') as HTMLSelectElement).value).toBe('');
  });
});

describe('Termbase: Edit details', () => {
  async function edit(over: Partial<Term> = {}) {
    rows = [row(1, 1, 'term1', 'tr1', 'candidate', { pos: 'noun', ...over })];
    render(Termbase);
    render(TermDialog);
    await waitFor(() => expect(bodyRows()).toHaveLength(1));
    await open('term1');
    await open('Edit details');
    return screen.getByRole('dialog');
  }
  const saved = async (dlg: HTMLElement) => {
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(writes().length).toBeGreaterThan(0));
    return writes()[0];
  };

  it('opens the dialog prefilled with the first entry, saves with PATCH, then reloads', async () => {
    const dlg = await edit({ definition: 'a def', domain: 'law', src_gender: 'feminine', src_note: 'Uso general.' });
    expect(within(dlg).getByRole('heading', { name: 'Edit term' })).toBeInTheDocument();
    expect((within(dlg).getByLabelText('Source term') as HTMLInputElement).value).toBe('term1');
    expect((within(dlg).getByLabelText('Domain') as HTMLInputElement).value).toBe('law');
    expect(termStore.draft).toMatchObject({ src_gender: 'feminine', src_note: 'Uso general.' });
    await fireEvent.input(within(dlg).getByLabelText('Translation'), { target: { value: 'nuevo' } });
    const c = await saved(dlg);
    expect(c).toMatchObject({ method: 'PATCH', path: '/api/terms/1' });
    expect(c.body).toMatchObject({ src_term: 'term1', tgt_term: 'nuevo', domain: 'law', definition: 'a def' });
    await waitFor(() => expect(listCalls()).toHaveLength(2));
  });

  it('shows the target example and saves a change to it', async () => {
    const dlg = await edit({ tgt_context: 'Il termine è scaduto.' });
    const field = within(dlg).getByLabelText('Target example') as HTMLTextAreaElement;
    expect(field.tagName).toBe('TEXTAREA');
    expect(field.value).toBe('Il termine è scaduto.');
    await fireEvent.input(field, { target: { value: 'Un altro termine.' } });
    expect((await saved(dlg)).body).toMatchObject({ tgt_context: 'Un altro termine.' });
  });

  it('a new translation clears the target example shown, the same word brings it back', async () => {
    const dlg = await edit({ tgt_context: 'Il termine è scaduto.' });
    const translation = within(dlg).getByLabelText('Translation');
    const example = within(dlg).getByLabelText('Target example') as HTMLTextAreaElement;
    await fireEvent.input(translation, { target: { value: 'nuevo' } });
    expect(example.value).toBe('');
    await fireEvent.input(translation, { target: { value: 'TR1' } }); // the opened word, any case
    expect(example.value).toBe('Il termine è scaduto.');
    await fireEvent.input(translation, { target: { value: 'nuevo' } });
    expect((await saved(dlg)).body).toMatchObject({ tgt_term: 'nuevo', tgt_context: '' });
  });

  it('emptying the target example sends it empty', async () => {
    const dlg = await edit({ tgt_context: 'Il termine è scaduto.' });
    await fireEvent.input(within(dlg).getByLabelText('Target example'), { target: { value: '' } });
    expect((await saved(dlg)).body).toMatchObject({ tgt_term: 'tr1', tgt_context: '' });
  });

  it('offers "Find examples" in the current corpus when it has the source language', async () => {
    type Fetch = (url: string, init?: RequestInit) => Promise<unknown>;
    const fetchMock = vi.mocked(globalThis.fetch as unknown as Fetch);
    const inner = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      const u = new URL(url, 'http://x');
      if (u.pathname === '/api/corpora/1/examples') {
        calls.push({ method: 'GET', path: u.pathname, params: u.searchParams });
        return res(200, [{ sentence: 'Un term1 aquí.', doc: 'Doc A' }]);
      }
      return inner(url, init);
    });
    const dlg = await edit();
    // nothing is searched until asked: the entry keeps its own example
    expect(calls.some((c) => c.path.endsWith('/examples'))).toBe(false);
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Find examples in this corpus' }));
    const ex = await within(dlg).findByRole('button', { name: /Un term1 aquí/ });
    expect(calls.find((c) => c.path.endsWith('/examples'))!.params.get('q')).toBe('term1');
    await fireEvent.click(ex);
    expect((within(dlg).getByLabelText('Example sentence') as HTMLTextAreaElement).value).toBe('Un term1 aquí.');
    expect((within(dlg).getByLabelText('Example source') as HTMLInputElement).value).toBe('Doc A');
  });

  it('hides "Find examples" when the current corpus is in another language than the entry', async () => {
    const dlg = await edit({ src_lang: 'it', tgt_lang: 'es' });
    expect(within(dlg).queryByRole('button', { name: 'Find examples in this corpus' })).toBeNull();
  });
});

describe('Term dialog data', () => {
  it('saves gender, number and notes, and joins the concept when adding a synonym', async () => {
    calls.length = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? 'GET';
        calls.push({
          method,
          path: new URL(url, 'http://x').pathname,
          params: new URL(url, 'http://x').searchParams,
          body: init?.body ? JSON.parse(String(init.body)) : undefined,
        });
        if (url === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
        return res(201, { id: 9, concept_id: 5 });
      }),
    );
    render(TermDialog);
    const { openTerm } = await import('../src/lib/term.svelte');
    openTerm({
      source: 'domicilio',
      target: 'abitazione',
      conceptId: 5,
      projectId: 7,
      srcLang: 'es',
      tgtLang: 'it',
      status: 'approved',
    });
    await screen.findByRole('dialog');
    await fireEvent.change(screen.getByLabelText('Gender (source)'), { target: { value: 'masculine' } });
    await fireEvent.change(screen.getByLabelText('Number (target)'), { target: { value: 'plural' } });
    await fireEvent.input(screen.getByLabelText('Usage note (target)'), { target: { value: 'Più formale.' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/terms')).toBe(true));
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({
      src_term: 'domicilio',
      tgt_term: 'abitazione',
      concept_id: 5,
      project_id: 7,
      src_gender: 'masculine',
      tgt_number: 'plural',
      tgt_note: 'Più formale.',
    });
    expect(calls.find((c) => c.method === 'POST')!.body).not.toHaveProperty('src_lang');
  });

  it('adding a term offers an empty target example and posts it', async () => {
    calls.length = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? 'GET';
        calls.push({
          method,
          path: new URL(url, 'http://x').pathname,
          params: new URL(url, 'http://x').searchParams,
          body: init?.body ? JSON.parse(String(init.body)) : undefined,
        });
        if (url === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
        return res(201, { id: 9, concept_id: 5 });
      }),
    );
    render(TermDialog);
    const { openTerm } = await import('../src/lib/term.svelte');
    openTerm({ source: 'domicilio', target: 'abitazione', conceptId: 5, projectId: 7, srcLang: 'es', tgtLang: 'it' });
    await screen.findByRole('dialog');
    const field = screen.getByLabelText('Target example') as HTMLTextAreaElement;
    expect(field.value).toBe('');
    await fireEvent.input(field, { target: { value: 'Una abitazione nuova.' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/terms')).toBe(true));
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ tgt_context: 'Una abitazione nuova.' });
  });
});

describe('Translate now', () => {
  afterEach(() => {
    projectStore.list = [];
  });

  it('saving a new term says Translate now, linking to its panel; an edit has no action', async () => {
    projectStore.list = [project({ id: 7 })];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = init?.method ?? 'GET';
        const p = new URL(url, 'http://x').pathname;
        if (p === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
        if (p === '/api/terms' && method === 'POST') return res(201, { id: 9, concept_id: 42 });
        if (/^\/api\/terms\/\d+$/.test(p) && method === 'PATCH') return res(200, { ok: true });
        return res(200, []);
      }),
    );
    render(TermDialog);
    const { openTerm } = await import('../src/lib/term.svelte');
    openTerm({ source: 'plazo', origin: 'frequency' });
    await screen.findByRole('dialog');
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(messages.current?.kind).toBe('ok'));
    expect(messages.current).toMatchObject({
      text: 'Term added to the termbase.',
      action: { label: 'Translate now', href: '#/termbase?concept=42' },
    });

    messages.clear();
    openTerm({ id: 9, source: 'plazo', target: 'termine', srcLang: 'es', tgtLang: 'it', projectId: 7 });
    await screen.findByRole('dialog');
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(messages.current?.kind).toBe('ok'));
    expect(messages.current?.action).toBeUndefined();
  });
});

describe('Termbase: synonyms', () => {
  const markSynonyms = () => within(bulk()).queryByRole('button', { name: 'Mark as synonyms' });
  const notice = () => screen.queryByText('Joined as synonyms');
  async function join(first = 'vivienda', second = 'seguro') {
    await tickTerm(first);
    await tickTerm(second);
    await fireEvent.click(markSynonyms()!);
    await waitFor(() => expect(notice()).toBeInTheDocument());
  }

  it('marks two ticked rows as synonyms of the first in list order', async () => {
    await mount();
    await tickTerm('seguro');
    expect(markSynonyms()).toBeNull();
    await tickTerm('vivienda'); // ticked second, listed first
    await fireEvent.click(markSynonyms()!);
    await waitFor(() => expect(notice()).toBeInTheDocument());
    expect(writes()).toEqual([
      expect.objectContaining({
        method: 'POST',
        path: '/api/projects/7/translations/10/join',
        body: { concept_ids: [11] },
      }),
    ]);
    expect(screen.getByText('abitazione is now approved')).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Bulk actions' })).toBeNull();
    expect(listCalls()).toHaveLength(2);
    expect(panelHeading()).toBeNull();
    // The bulk bar is gone: the focus is on the joined row, not lost.
    await waitFor(() => expect(screen.getByRole('button', { name: 'vivienda' })).toHaveFocus());
  });

  it('offers no synonyms for a ticked row without a concept', async () => {
    rows.push({ ...row(9, 9, 'clavo', 'chiodo'), concept_id: null });
    await mount();
    await tickTerm('vivienda');
    await tickTerm('clavo');
    expect(markSynonyms()).toBeNull();
  });

  it('undoes a join with the rows of its answer, then reloads', async () => {
    await mount();
    await join();
    await fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(notice()).toBeNull());
    expect(writes().at(-1)).toMatchObject({
      method: 'POST',
      path: '/api/projects/7/translations/restore',
      body: { rows: joined.undo },
    });
    await waitFor(() => expect(listCalls()).toHaveLength(3));
  });

  it('drops the notice when dismissed, and on a project change', async () => {
    await mount();
    await join();
    await fireEvent.click(screen.getByRole('button', { name: 'Dismiss message' }));
    expect(notice()).toBeNull();
    await join();
    corpusStore.currentId = 3;
    await waitFor(() => expect(notice()).toBeNull());
  });

  it('keeps the joined concept open when the one shown is taken into it', async () => {
    await mount();
    await open('seguro');
    await join();
    expect(route.params.concept).toBe('10');
    expect(panelHeading()).toHaveTextContent('vivienda');
  });

  it('joins another concept sharing a translation when asked: Same meaning?', async () => {
    await mount();
    await open('seguro');
    const same = screen.getByRole('button', { name: 'Same meaning?' });
    expect(same).toHaveAccessibleDescription(/protección/);
    expect(writes()).toEqual([]);
    joined = { ...joined, concept_id: 11 };
    await fireEvent.click(same);
    await waitFor(() => expect(notice()).toBeInTheDocument());
    expect(writes()).toEqual([
      expect.objectContaining({
        path: '/api/projects/7/translations/11/join',
        body: { concept_ids: [12] },
      }),
    ]);
    expect(route.params.concept).toBe('11');
  });

  it('closes only the synonym box on Escape, then the panel', async () => {
    await mount();
    await open('seguro');
    await fireEvent.click(screen.getByRole('button', { name: '+ Add synonym' }));
    await fireEvent.keyDown(screen.getByRole('combobox', { name: 'Synonym' }), { key: 'Escape' });
    expect(screen.queryByRole('combobox', { name: 'Synonym' })).toBeNull();
    expect(panelHeading()).toHaveTextContent('seguro');
    await fireEvent.keyDown(screen.getByRole('button', { name: '+ Add synonym' }), { key: 'Escape' });
    await waitFor(() => expect(panelHeading()).toBeNull());
  });

  it('leaves another concept open when a join answers after the panel moved on', async () => {
    let answer!: () => void;
    joinGate = new Promise((r) => (answer = r));
    await mount();
    await open('seguro');
    await fireEvent.click(screen.getByRole('button', { name: 'Same meaning?' }));
    await open('arnés');
    joined = { ...joined, concept_id: 11 };
    answer();
    await waitFor(() => expect(notice()).toBeInTheDocument());
    expect(panelHeading()).toHaveTextContent('arnés');
  });
});
