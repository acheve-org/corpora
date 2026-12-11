import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import CandidateForDialog from '../src/lib/ui/CandidateForDialog.svelte';
import { candidateFor, openCandidateFor, setLastBenchConcept } from '../src/lib/candidateFor.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { setLang } from '../src/lib/i18n';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import type { Worklist, WorklistItem } from '../src/lib/types';
import { project } from './fixtures';

interface Call { method: string; path: string; params: URLSearchParams; body?: Record<string, unknown> }
let calls: Call[];
let worklist: Worklist;
let addReply: { status: number; body: unknown };

const res = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: 'x', json: async () => body });
const item = (concept_id: number, src_term: string, over: Partial<WorklistItem> = {}): WorklistItem => ({
  concept_id, src_term, synonyms: [], pos: 'noun', src_gender: '', source_hits: 3, source_docs: 1, candidates: 0,
  settled: false, ...over,
});
const corpus = (id: number, role: 'source' | 'target') => ({
  id, name: `C${id}`, lang: role === 'source' ? 'es' : 'it', project_id: 7, is_reference: 0, role, docs: 1, tokens: 10,
});

beforeEach(() => {
  calls = [];
  worklist = {
    settled: 1, total: 3,
    items: [item(1, 'hamaca', { synonyms: ['coy'] }), item(2, 'cuerda', { settled: true, candidates: 2 }), item(3, 'clavo')],
  };
  addReply = { status: 201, body: { id: 50, tgt_term: 'portaledge', status: 'candidate', tgt_context: '', evidence: null } };
  corpusStore.list = [corpus(1, 'source'), corpus(2, 'target')];
  projectStore.list = [project()];
  corpusStore.currentId = 2;
  corpusStore.loaded = true;
  messages.clear();
  candidateFor.open = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const u = new URL(url, 'http://x');
    calls.push({ method, path: u.pathname, params: u.searchParams, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (u.pathname === '/api/projects/7/translations/entries') return res(200, { items: worklist.items });
    if (u.pathname === '/api/projects/7/translations/progress') return res(200, { settled: worklist.settled, total: worklist.total });
    if (/^\/api\/projects\/7\/translations\/\d+\/candidates$/.test(u.pathname) && method === 'POST') return res(addReply.status, addReply.body);
    if (u.pathname === '/api/corpora/1/reports') return res(200, []);
    return res(404, { detail: 'nope' });
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  candidateFor.open = false;
  setLastBenchConcept(0);
});

const dialog = () => screen.getByRole('dialog', { name: 'Add “portaledge” as a candidate for…' });
const entries = () => within(dialog()).queryAllByRole('button', { pressed: undefined }).filter((b) => b.hasAttribute('aria-pressed'));
const entry = (name: string) => within(dialog()).getByRole('button', { name: new RegExp(`^${name}`) });
const addCalls = () => calls.filter((c) => c.method === 'POST' && c.path.endsWith('/candidates'));

async function openFor(word = 'portaledge') {
  render(CandidateForDialog);
  openCandidateFor(word);
  await waitFor(() => expect(entries().length).toBeGreaterThan(0));
}

describe('CandidateForDialog', () => {
  it('lists every entry of the project A to Z, without the frequency worklist, and the search narrows them', async () => {
    await openFor();
    expect(calls.map((c) => c.path)).toEqual(['/api/projects/7/translations/entries']);
    expect(entries().map((b) => b.textContent)).toEqual([
      expect.stringContaining('clavo'), expect.stringContaining('cuerda'), expect.stringContaining('hamaca'),
    ]);
    const search = within(dialog()).getByPlaceholderText('Find an entry');
    await fireEvent.input(search, { target: { value: 'CUER' } });
    expect(entries()).toHaveLength(1);
    expect(entries()[0]).toHaveTextContent('cuerda');
    // A synonym finds its entry too.
    await fireEvent.input(search, { target: { value: 'coy' } });
    expect(entries()).toHaveLength(1);
    expect(entries()[0]).toHaveTextContent('hamaca');
  });

  it('sorts accented and capitalised terms by their letters', async () => {
    worklist.items = [item(1, 'zueco'), item(2, 'árbol'), item(3, 'Buril')];
    await openFor();
    expect(entries().map((b) => b.querySelector('.term')!.textContent)).toEqual(['árbol', 'Buril', 'zueco']);
  });

  it('chooses the entry last opened by default, when it is in the list', async () => {
    setLastBenchConcept(3);
    await openFor();
    await waitFor(() => expect(entry('clavo')).toHaveAttribute('aria-pressed', 'true'));
    expect(candidateFor.chosen).toBe(3);
  });

  it('chooses nothing when the last opened entry is not in the list; Add waits for a choice', async () => {
    setLastBenchConcept(99);
    await openFor();
    expect(candidateFor.chosen).toBeNull();
    expect(within(dialog()).getByRole('button', { name: 'Add' })).toBeDisabled();
  });

  it('Add posts the word as a candidate of the chosen entry, then says so with Open the term', async () => {
    await openFor();
    await fireEvent.click(entry('cuerda'));
    await fireEvent.click(within(dialog()).getByRole('button', { name: 'Add' }));
    await waitFor(() => expect(candidateFor.open).toBe(false));
    expect(addCalls()).toHaveLength(1);
    expect(addCalls()[0].path).toBe('/api/projects/7/translations/2/candidates');
    expect(addCalls()[0].body).toEqual({ candidate: 'portaledge' });
    expect(messages.current).toMatchObject({
      text: '“portaledge” added as a candidate for “cuerda”',
      kind: 'ok',
      action: { label: 'Open the term', href: '#/termbase?concept=2' },
    });
    // The counts changed: progress reloads.
    await waitFor(() => expect(calls.some((c) => c.path === '/api/projects/7/translations/progress')).toBe(true));
  });

  it.each([
    ['the 10-candidate limit', 'At most 10 candidates per entry'],
    ['a duplicate', 'That candidate is already there'],
  ])('on %s without a known code, says the server message as an error and stays open', async (_case, detail) => {
    addReply = { status: 409, body: { detail } };
    await openFor();
    await fireEvent.click(entry('hamaca'));
    await fireEvent.click(within(dialog()).getByRole('button', { name: 'Add' }));
    await waitFor(() => expect(messages.current).toEqual({ text: detail, kind: 'err' }));
    expect(candidateFor.open).toBe(true);
    expect(candidateFor.chosen).toBe(1);
    expect(dialog()).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/projects/7/translations/progress')).toBe(false);
  });

  describe('a refusal with a known code reads in the interface language', () => {
    afterEach(() => setLang('en'));

    it.each([
      ['candidate_exists', 'That candidate is already there', 'Esa candidata ya está'],
      ['too_many_candidates', 'At most 10 candidates per entry', 'Como máximo 10 candidatas por entrada'],
      ['term_exists', 'This term and translation are already in the termbase', 'Este término y esta traducción ya están en la base terminológica'],
    ])('%s', async (code, message, es) => {
      addReply = { status: 409, body: { detail: { message, code } } };
      await openFor();
      await fireEvent.click(entry('hamaca'));
      const add = within(dialog()).getByRole('button', { name: 'Add' });
      setLang('es');
      await fireEvent.click(add);
      await waitFor(() => expect(messages.current).toEqual({ text: es, kind: 'err' }));
      expect(candidateFor.open).toBe(true);
    });

    it('an unknown code keeps the server message', async () => {
      addReply = { status: 409, body: { detail: { message: 'Something new', code: 'brand_new' } } };
      await openFor();
      await fireEvent.click(entry('hamaca'));
      const add = within(dialog()).getByRole('button', { name: 'Add' });
      setLang('es');
      await fireEvent.click(add);
      await waitFor(() => expect(messages.current).toEqual({ text: 'Something new', kind: 'err' }));
    });
  });

  it('with an empty termbase, shows an empty state linking to the Source Frequency list', async () => {
    worklist = { settled: 0, total: 0, items: [] };
    render(CandidateForDialog);
    openCandidateFor('portaledge');
    await screen.findByRole('dialog', { name: 'Add “portaledge” as a candidate for…' });
    const link = await within(dialog()).findByRole('link', { name: 'Open the Frequency list' });
    expect(link).toHaveAttribute('href', '#/frequency?side=source');
    expect(within(dialog()).getByText('No termbase entries yet. Find terms on the Source side.')).toBeInTheDocument();
    expect(within(dialog()).queryByRole('button', { name: 'Add' })).toBeNull();
  });
});
