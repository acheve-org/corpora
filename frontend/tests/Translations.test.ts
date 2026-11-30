import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Translations from '../src/screens/Translations.svelte';
import { loadLanguageNames } from '../src/lib/context.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { progressStore } from '../src/lib/progress.svelte';
import { setLang } from '../src/lib/i18n';
import { go, route } from '../src/lib/router.svelte';
import type { CompareRow, TranslationCandidate, Worklist, WorklistItem } from '../src/lib/types';

interface Call { method: string; path: string; params: URLSearchParams; body?: Record<string, unknown> }
let calls: Call[];
let worklist: Worklist;
let candidates: Record<number, TranslationCandidate[]>;
let addStatus: { status: number; detail?: unknown };
let compareGate: Promise<void> | null;
let next: number | null;

const res = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: 'x', json: async () => structuredClone(body) });

const item = (concept_id: number, src_term: string, over: Partial<WorklistItem> = {}): WorklistItem => ({
  concept_id, src_term, synonyms: [], pos: 'noun', src_gender: 'f', source_hits: 30, source_docs: 4, candidates: 0,
  settled: false, ...over,
});
const cand = (id: number, tgt_term: string, status = 'candidate'): TranslationCandidate => ({
  id, tgt_term, status, tgt_context: '', evidence: null,
});

// What the Target corpus holds of each candidate: hits, docs, domain, and its base form.
const MEASURE: Record<string, Omit<CompareRow, 'candidate' | 'share' | 'total_docs'>> = {
  portaledge: { base_form: 'portaledge', hits: 42, per_million: 120.5, docs: 11, domain: 'domain' },
  amache: { base_form: 'amaca', hits: 6, per_million: 17.2, docs: 3, domain: 'general' },
  'tenda pensile': { base_form: 'tenda pensile', hits: 0, per_million: 0, docs: 0, domain: 'not found' },
};
const measure = (c: string) => MEASURE[c] ?? { base_form: c.toLowerCase(), hits: 2, per_million: 5, docs: 1, domain: 'general' as const };

// Corpora 1 and 2 are the source (es) and target (it) sides of project 7.
const corpus = (id: number, role: 'source' | 'target') => ({
  id, name: `C${id}`, lang: role === 'source' ? 'es' : 'it', project_id: 7, is_reference: 0, role, docs: 1, tokens: 10,
});

beforeEach(async () => {
  setLang('en');
  calls = [];
  compareGate = null;
  addStatus = { status: 201 };
  next = 2;
  worklist = {
    settled: 12, total: 57,
    items: [item(1, 'hamaca', { candidates: 3, source_hits: 30 }), item(2, 'cuerda', { source_hits: 12 }), item(3, 'clavo', { source_hits: 5 })],
  };
  candidates = { 1: [cand(11, 'portaledge'), cand(12, 'amache'), cand(13, 'tenda pensile')], 2: [], 3: [] };
  corpusStore.list = [corpus(1, 'source'), corpus(2, 'target')];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  go('translations');
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const u = new URL(url, 'http://x');
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: u.pathname, params: u.searchParams, body });
    const p = u.pathname;
    if (p === '/api/projects/7/translations') return res(200, worklist);
    let m = /^\/api\/projects\/7\/translations\/(\d+)$/.exec(p);
    if (m) {
      const id = Number(m[1]);
      const head = worklist.items.find((i) => i.concept_id === id) ?? item(id, `t${id}`);
      return res(200, { entry: { ...head, example: `Una ${head.src_term} colgada.` }, candidates: candidates[id] ?? [] });
    }
    m = /^\/api\/projects\/7\/translations\/(\d+)\/candidates$/.exec(p);
    if (m && method === 'POST') {
      if (addStatus.status >= 400) return res(addStatus.status, { detail: addStatus.detail });
      const c = cand(100 + calls.length, body.candidate);
      candidates[Number(m[1])].push(c);
      return res(201, c);
    }
    m = /^\/api\/projects\/7\/translations\/(\d+)\/candidates\/(\d+)$/.exec(p);
    if (m && method === 'DELETE') {
      candidates[Number(m[1])] = candidates[Number(m[1])].filter((c) => c.id !== Number(m![2]));
      return { ok: true, status: 204, statusText: '', json: async () => null };
    }
    if (/\/save$/.test(p)) return res(200, { next });
    if (p === '/api/projects/7/compare') {
      if (compareGate) await compareGate;
      const rows = (body.candidates as string[]).map((c) => ({ candidate: c, total_docs: 41, share: 0, ...measure(c) }));
      const total = rows.reduce((s, r) => s + r.hits, 0);
      return res(200, { rows: rows.map((r) => ({ ...r, share: total ? r.hits / total : 0 })) });
    }
    if (p === '/api/corpora/2/concordance') {
      return res(200, { total: 1, lines: [{ doc_id: 5, doc: 'Guida', pos: 3, left: 'dormire sul', node: u.searchParams.get('q'), right: 'appeso' }] });
    }
    if (/^\/api\/corpora\/\d+\/parallel$/.test(p)) return res(200, { documents: 0 });
    if (p === '/api/languages') return res(200, { es: 'Spanish', it: 'Italian' });
    return res(404, { detail: 'nope' });
  }));
  await loadLanguageNames();
  calls = [];
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  go('translations');
});

const compareCalls = () => calls.filter((c) => c.path === '/api/projects/7/compare');
const table = () => screen.getByRole('table');
const rowOf = (name: string) => within(table()).getAllByRole('row').find((r) => r.textContent?.includes(name))!;

async function ready() {
  render(Translations);
  await waitFor(() => expect(screen.getByRole('table')).toBeInTheDocument());
  await waitFor(() => expect(within(rowOf('portaledge')).getByText('42')).toBeInTheDocument());
}

describe('Translations', () => {
  it('lists the entries to settle with the progress, the filter and the first one open', async () => {
    await ready();
    expect(screen.getByText('12 of 57 settled')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /To settle/ })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'false');
    const list = screen.getByRole('navigation');
    expect(within(list).getByText('3 candidates')).toBeInTheDocument();
    expect(within(list).getAllByRole('button', { name: /cuerda/ })).toHaveLength(1);
    expect(within(list).getByRole('button', { name: /hamaca/ })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('heading', { name: 'hamaca' })).toBeInTheDocument();
    expect(screen.getByText('30 in 4 texts to translate')).toBeInTheDocument();
    expect(screen.getByText('Una hamaca colgada.')).toBeInTheDocument();
    expect(calls[0].params.get('filter')).toBe('open');
    expect(route.params.concept).toBe('1');
  });

  it('shows settled entries under All', async () => {
    worklist.items[2] = item(3, 'clavo', { settled: true, candidates: 2 });
    await ready();
    await fireEvent.click(screen.getByRole('button', { name: 'All' }));
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/projects/7/translations').at(-1)!.params.get('filter')).toBe('all'));
    expect(within(screen.getByRole('navigation')).getByText('settled')).toBeInTheDocument();
    expect(route.params.filter).toBe('all');
  });

  it('compares the candidates in the target corpus', async () => {
    await ready();
    expect(compareCalls()[0].body).toEqual({ candidates: ['portaledge', 'amache', 'tenda pensile'] });
    const top = rowOf('portaledge');
    expect(within(top).getByText('42')).toBeInTheDocument();
    expect(within(top).getByText('120.5')).toBeInTheDocument();
    expect(within(top).getByText('11/41')).toBeInTheDocument();
    expect(within(top).getByText('88%')).toBeInTheDocument();
    expect(within(top).getByText('domain')).toBeInTheDocument();
    // The base form only when it is not what was typed.
    expect(within(rowOf('amache')).getByText('amaca')).toBeInTheDocument();
    expect(within(top).queryByText('→')).toBeNull();
    expect(within(rowOf('amache')).getByText('general')).toBeInTheDocument();
    expect(within(rowOf('tenda pensile')).getByText('Not found in the target documents')).toBeInTheDocument();
    expect(
      screen.getByText('Domain: far more frequent here than in general Italian (base corpus). Counts include inflected forms.'),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Add a candidate')).toHaveAttribute('placeholder', 'Add a candidate');
  });

  it('adds a candidate with Enter and compares again; a refusal is shown', async () => {
    await ready();
    const input = screen.getByLabelText('Add a candidate');
    await fireEvent.input(input, { target: { value: 'amaca da parete' } });
    await fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() => expect(compareCalls()).toHaveLength(2));
    const post = calls.find((c) => c.method === 'POST' && c.path.endsWith('/candidates'))!;
    expect(post.path).toBe('/api/projects/7/translations/1/candidates');
    expect(post.body).toEqual({ candidate: 'amaca da parete' });
    expect(compareCalls()[1].body!.candidates).toContain('amaca da parete');
    await waitFor(() => expect(within(table()).getAllByRole('row')).toHaveLength(5));
    expect((input as HTMLInputElement).value).toBe('');

    addStatus = { status: 409, detail: 'At most 10 candidates per entry' };
    await fireEvent.input(input, { target: { value: 'eleventh' } });
    await fireEvent.keyDown(input, { key: 'Enter' });
    expect(await screen.findByRole('alert')).toHaveTextContent('At most 10 candidates per entry');
    expect(compareCalls()).toHaveLength(2);
  });

  it('a refusal with a known code reads in the interface language', async () => {
    setLang('es');
    await ready();
    addStatus = { status: 409, detail: { message: 'That candidate is already there', code: 'candidate_exists' } };
    const input = screen.getByLabelText('Añadir una candidata');
    await fireEvent.input(input, { target: { value: 'amache' } });
    await fireEvent.keyDown(input, { key: 'Enter' });
    expect(await screen.findByRole('alert')).toHaveTextContent('Esa candidata ya está');
  });

  it('removes a candidate and compares again', async () => {
    await ready();
    await fireEvent.click(screen.getByRole('button', { name: 'Remove amache' }));
    await waitFor(() => expect(compareCalls()).toHaveLength(2));
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/projects/7/translations/1/candidates/12')).toBe(true);
    expect(compareCalls()[1].body).toEqual({ candidates: ['portaledge', 'tenda pensile'] });
  });

  it('reloads the worklist totals after a removal (it can unsettle the entry)', async () => {
    await ready();
    // On the server, removing the approved candidate unsettled an entry.
    worklist = { ...worklist, settled: 11 };
    const before = calls.length;
    await fireEvent.click(screen.getByRole('button', { name: 'Remove amache' }));
    await waitFor(() =>
      expect(calls.slice(before).some((c) => c.method === 'GET' && c.path === '/api/projects/7/translations')).toBe(true),
    );
    await waitFor(() => expect(progressStore.settled).toBe(11));
  });

  it('shows the lines of the candidate clicked, with a way to all of them on the Target side', async () => {
    await ready();
    await fireEvent.click(screen.getByRole('button', { name: 'amache' }));
    await waitFor(() => expect(screen.getByText('appeso')).toBeInTheDocument());
    const conc = calls.filter((c) => c.path === '/api/corpora/2/concordance').at(-1)!;
    expect(conc.params.get('q')).toBe('amaca');
    expect(conc.params.get('unit')).toBe('lemma');
    expect(conc.params.get('limit')).toBe('20');
    expect(screen.queryByRole('link', { name: /All lines/ })).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: /All lines/ }));
    await waitFor(() => expect(route.screen).toBe('concordance'));
    expect(route.params).toEqual({ q: 'amaca', unit: 'lemma', side: 'target' });
    expect(corpusStore.currentId).toBe(2);
  });

  it('offers the five statuses and saves them, then opens the next entry', async () => {
    await ready();
    const select = screen.getByLabelText('Status of portaledge') as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(['candidate', 'approved', 'admitted', 'forbidden', 'superseded']);
    await fireEvent.change(select, { target: { value: 'approved' } });
    await fireEvent.change(screen.getByLabelText('Status of tenda pensile'), { target: { value: 'forbidden' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Save and next' }));
    await waitFor(() => expect(route.params.concept).toBe('2'));
    const save = calls.find((c) => c.path.endsWith('/save'))!;
    expect(save.path).toBe('/api/projects/7/translations/1/save');
    expect(save.body).toEqual({ statuses: { 11: 'approved', 12: 'candidate', 13: 'forbidden' }, filter: 'open' });
    await waitFor(() => expect(screen.getByRole('heading', { name: 'cuerda' })).toBeInTheDocument());
  });

  it('shows a translation held by several rows once, and saves its status on each', async () => {
    candidates[1] = [cand(11, 'portaledge'), cand(12, 'amache'), cand(14, 'Portaledge')];
    render(Translations);
    await waitFor(() => expect(compareCalls()).toHaveLength(1));
    expect(compareCalls()[0].body).toEqual({ candidates: ['portaledge', 'amache'] });
    await waitFor(() => expect(within(rowOf('portaledge')).getByText('42')).toBeInTheDocument());
    expect(within(table()).getAllByRole('row')).toHaveLength(3);
    expect(screen.getAllByRole('button', { name: /^Remove/ })).toHaveLength(2);
    await fireEvent.change(screen.getByLabelText('Status of portaledge'), { target: { value: 'approved' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Save and next' }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith('/save'))).toBe(true));
    expect(calls.find((c) => c.path.endsWith('/save'))!.body!.statuses).toEqual({ 11: 'approved', 12: 'candidate', 14: 'approved' });
  });

  it('compares only the first 10 translations, and says so', async () => {
    candidates[1] = Array.from({ length: 12 }, (_, i) => cand(200 + i, `word${i}`));
    render(Translations);
    await waitFor(() => expect(compareCalls()).toHaveLength(1));
    expect(compareCalls()[0].body!.candidates).toEqual(Array.from({ length: 10 }, (_, i) => `word${i}`));
    expect(await screen.findByText('Only the first 10 translations are compared.')).toBeInTheDocument();
    expect(within(table()).getAllByRole('row')).toHaveLength(13);
  });

  it('cannot save while the comparison loads', async () => {
    let open!: () => void;
    compareGate = new Promise((r) => (open = r));
    render(Translations);
    await waitFor(() => expect(compareCalls()).toHaveLength(1));
    expect(screen.getByRole('button', { name: 'Save and next' })).toBeDisabled();
    open();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save and next' })).toBeEnabled());
  });

  it('skips to the next entry without saving', async () => {
    await ready();
    await fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'cuerda' })).toBeInTheDocument());
    expect(calls.some((c) => c.path.endsWith('/save'))).toBe(false);
    expect(route.params.concept).toBe('2');
  });

  it('skips from the last entry back to the first', async () => {
    go('translations', { concept: '3' });
    render(Translations);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'clavo' })).toBeInTheDocument());
    await fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'hamaca' })).toBeInTheDocument());
    expect(route.params.concept).toBe('1');
  });

  it('cannot skip when the entry is the only one', async () => {
    worklist = { settled: 0, total: 1, items: [item(1, 'hamaca', { candidates: 3 })] };
    await ready();
    expect(screen.getByRole('button', { name: 'Skip' })).toBeDisabled();
  });

  it('opens the entry of the address', async () => {
    go('translations', { concept: '3' });
    render(Translations);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'clavo' })).toBeInTheDocument());
  });

  it('explains an empty termbase, with the way to the Source-side Frequency list', async () => {
    worklist = { settled: 0, total: 0, items: [] };
    corpusStore.currentId = 2;
    render(Translations);
    expect(await screen.findByText('No termbase entries yet')).toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: 'Open the Frequency list' }));
    await waitFor(() => expect(route.screen).toBe('frequency'));
    expect(corpusStore.currentId).toBe(1);
  });

  it('says so when everything is settled', async () => {
    worklist = { settled: 57, total: 57, items: [] };
    render(Translations);
    expect(await screen.findByText('Every entry is settled.')).toBeInTheDocument();
  });

  it('asks for a project when there is none', async () => {
    corpusStore.list = [];
    corpusStore.currentId = null;
    render(Translations);
    expect(screen.getByText('Start or choose a project first.')).toBeInTheDocument();
    await Promise.resolve();
    expect(calls).toHaveLength(0);
  });
});
