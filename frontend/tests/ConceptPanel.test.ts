import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { tick } from 'svelte';
import Termbase from '../src/screens/Termbase.svelte';
import { lastBenchConcept, setLastBenchConcept } from '../src/lib/candidateFor.svelte';
import { syncBasket, type Candidate } from '../src/lib/candidates.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { fmtDateTime, setLang } from '../src/lib/i18n';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go, route } from '../src/lib/router.svelte';
import { termStore } from '../src/lib/term.svelte';
import type { Term } from '../src/lib/types';
import { project } from './fixtures';

const w = (item: string, freq: number): Candidate => ({
  item,
  freq,
  pos: '',
  origin: 'frequency',
  measure: 'frequency',
  score: freq,
  example: '',
});
const row = (
  id: number,
  concept_id: number | null,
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
  updated: `2026-01-0${id % 10} 12:00:00`,
  ...over,
});

interface Call {
  method: string;
  path: string;
  params: URLSearchParams;
  body?: Record<string, unknown>;
}
let calls: Call[];
let rows: Term[];
let refusal: { status: number; detail: unknown } | null;
let compareGate: Promise<void> | null;

const res = (status: number, body: unknown) => ({
  ok: status < 400,
  status,
  statusText: 'x',
  json: async () => structuredClone(body),
});

// What the Target corpus holds: hits, docs, domain and base form.
const MEASURE: Record<
  string,
  {
    base_form: string;
    hits: number;
    per_million: number;
    docs: number;
    domain: string;
    base_per_million: number | null;
  }
> = {
  protezione: {
    base_form: 'protezione',
    hits: 57,
    per_million: 120.5,
    docs: 19,
    domain: 'domain',
    base_per_million: 3,
  },
  assicurazioni: {
    base_form: 'assicurazione',
    hits: 3,
    per_million: 6.2,
    docs: 2,
    domain: 'general',
    base_per_million: 0.01,
  },
  'big-wall': { base_form: 'big - wall', hits: 4, per_million: 8, docs: 2, domain: 'general', base_per_million: 0 },
  nicchia: { base_form: 'nicchia', hits: 5, per_million: 2, docs: 1, domain: 'no base corpus', base_per_million: null },
  'sos*': { base_form: '', hits: 0, per_million: 0, docs: 0, domain: 'not found', base_per_million: null },
  'uno due tre quattro cinque sei sette': {
    base_form: 'uno due tre quattro cinque sei sette',
    hits: 0,
    per_million: 0,
    docs: 0,
    domain: 'not counted',
    base_per_million: null,
  },
};
const measure = (c: string) =>
  MEASURE[c] ?? { base_form: c, hits: 0, per_million: 0, docs: 0, domain: 'not found', base_per_million: null };

const corpus = (id: number, role: 'source' | 'target') => ({
  id,
  name: `C${id}`,
  lang: role === 'source' ? 'es' : 'it',
  project_id: 7,
  is_reference: 0,
  role,
  docs: 1,
  tokens: 10,
});

const basketKey = 'corpora.candidates.7.it';
const keep = (...words: Candidate[]) => localStorage.setItem(basketKey, JSON.stringify(words));

beforeEach(() => {
  setLang('en');
  localStorage.clear();
  calls = [];
  refusal = null;
  compareGate = null;
  rows = [
    row(3, 11, 'seguro', 'protezione'),
    row(7, 11, 'seguro', 'assicurazioni'),
    row(4, 12, 'protección', 'protezione', 'approved'),
    row(6, 14, 'arnés', 'imbracatura'),
  ];
  corpusStore.list = [corpus(1, 'source'), corpus(2, 'target')];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  projectStore.list = [project({ id: 7 })];
  messages.clear();
  termStore.open = false;
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      const u = new URL(url, 'http://x');
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path: u.pathname, params: u.searchParams, body });
      const p = u.pathname;
      if (p === '/api/terms') return res(200, rows);
      if (p === '/api/projects/7/translations') return res(200, { settled: 1, total: 3, items: [] });
      let m = /^\/api\/projects\/7\/translations\/(\d+)\/candidates$/.exec(p);
      if (m && method === 'POST') {
        if (refusal) return res(refusal.status, { detail: refusal.detail });
        rows = [...rows, row(100 + calls.length, Number(m[1]), 'seguro', body.candidate)];
        return res(201, { id: 100 + calls.length, tgt_term: body.candidate, status: 'candidate' });
      }
      m = /^\/api\/projects\/7\/translations\/\d+\/candidates\/(\d+)$/.exec(p);
      if (m) {
        if (refusal) return res(refusal.status, { detail: refusal.detail });
        const id = Number(m[1]);
        if (method === 'DELETE') {
          rows = rows.filter((r) => r.id !== id);
          return { ok: true, status: 204, statusText: '', json: async () => null };
        }
        rows = rows.map((r) => (r.id === id ? { ...r, status: body.status } : r));
        return res(200, { candidates: [] });
      }
      if (p === '/api/projects/7/compare') {
        if (compareGate) await compareGate;
        const found = (body.candidates as string[]).map((c) => ({ candidate: c, total_docs: 41, ...measure(c) }));
        const total = found.reduce((s, r) => s + r.hits, 0);
        return res(200, { rows: found.map((r) => ({ ...r, share: total ? r.hits / total : 0 })) });
      }
      if (p === '/api/corpora/2/concordance') {
        const q = u.searchParams.get('q');
        return res(200, {
          total: 57,
          lines: [{ doc_id: 5, doc: 'Guida', pos: 3, left: `prima di ${q}`, node: q, right: 'disponibile' }],
        });
      }
      if (/^\/api\/projects\/7\/translations\/\d+$/.test(p))
        return res(200, { entry: { example: '' }, candidates: [] });
      if (/^\/api\/corpora\/\d+\/parallel$/.test(p)) return res(200, { documents: 0 });
      return res(404, { detail: 'nope' });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
  localStorage.clear();
  syncBasket();
  go('termbase');
});

const compareCalls = () => calls.filter((c) => c.path === '/api/projects/7/compare');
const writes = () => calls.filter((c) => c.method !== 'GET' && c.path !== '/api/projects/7/compare');
const panel = () => screen.getByRole('heading', { level: 2 }).closest('section') as HTMLElement;
const table = () => within(panel()).getByRole('table');
const rowOf = (name: string) =>
  within(table())
    .getAllByRole('row')
    .find((r) => within(r).queryByText(name, { selector: '.cname' }))!;
const toggle = (term: string) => within(table()).getByRole('button', { name: `Lines of “${term}”` });
const linesOf = (term: string) => within(table()).queryByRole('region', { name: `Lines of “${term}”` });
const box = () => screen.getByRole('textbox', { name: 'Add a translation' }) as HTMLInputElement;
const status = (term: string) => screen.getByRole('combobox', { name: `Status of ${term}` }) as HTMLSelectElement;
const enter = async (value: string) => {
  await fireEvent.input(box(), { target: { value } });
  await fireEvent.keyDown(box(), { key: 'Enter' });
};

async function mount(concept: number) {
  go('termbase', { concept: String(concept) });
  render(Termbase);
  await screen.findByRole('heading', { level: 2 });
}

describe('the concept panel: translations', () => {
  it('marks a base form only when it is another form, and says when a translation could not be counted', async () => {
    const long = 'uno due tre quattro cinque sei sette';
    rows.push(row(20, 15, 'pared', 'big-wall'), row(21, 15, 'pared', 'sos*'), row(22, 15, 'pared', long));
    await mount(15);
    await waitFor(() => expect(within(rowOf(long)).getByText('not counted')).toBeInTheDocument());
    for (const name of ['big-wall', 'sos*']) expect(within(rowOf(name)).queryByText('→')).toBeNull();
  });

  const why = (verdict: string, term: string) =>
    within(table()).getByRole('button', { name: `${verdict}: why, for ${term}` });
  const notes = () => screen.queryAllByRole('note');

  it('explains a verdict with the figures behind it, one at a time', async () => {
    await mount(11);
    await waitFor(() => expect(why('domain', 'protezione')).toBeInTheDocument());
    await fireEvent.click(why('domain', 'protezione'));
    expect(why('domain', 'protezione')).toHaveAttribute('aria-expanded', 'true');
    expect(notes()).toHaveLength(1);
    expect(notes()[0]).toHaveTextContent(/More frequent here than in general (Italian|it)\./);
    expect(notes()[0]).toHaveTextContent(/Your target documents\s*120\.5 per million/);
    expect(notes()[0]).toHaveTextContent(/Base corpus\s*3 per million/);
    expect(why('domain', 'protezione')).toHaveAccessibleDescription(/More frequent here/);

    await fireEvent.click(why('general', 'assicurazioni'));
    expect(notes()).toHaveLength(1);
    expect(notes()[0]).toHaveTextContent(
      /Not clearly more frequent here than in general (Italian|it)\. With few hits there may be too little to tell\./,
    );
    expect(notes()[0]).toHaveTextContent(/Base corpus\s*< 0\.1 per million/);
    expect(why('domain', 'protezione')).toHaveAttribute('aria-expanded', 'false');

    await fireEvent.click(why('general', 'assicurazioni'));
    expect(notes()).toHaveLength(0);
  });

  it('shows only the figures there is something to compare with', async () => {
    const long = 'uno due tre quattro cinque sei sette';
    rows.push(
      row(20, 15, 'pared', 'big-wall'),
      row(21, 15, 'pared', 'sos*'),
      row(22, 15, 'pared', long),
      row(23, 15, 'pared', 'nicchia'),
    );
    await mount(15);
    await waitFor(() => expect(why('not counted', long)).toBeInTheDocument());
    await fireEvent.click(why('general', 'big-wall'));
    expect(notes()[0]).toHaveTextContent(/Base corpus\s*0 per million/);
    await fireEvent.click(why('not found', 'sos*'));
    expect(notes()[0]).toHaveTextContent('Not found in the target documents, so there is nothing to compare.');
    expect(notes()[0]).not.toHaveTextContent('per million');
    await fireEvent.click(why('not counted', long));
    expect(notes()[0]).toHaveTextContent('The search could not be run (too many words, or it took too long).');
    expect(notes()[0]).not.toHaveTextContent('per million');
    await fireEvent.click(why('no base corpus', 'nicchia'));
    expect(notes()[0]).toHaveTextContent(/(Italian|it) has no base corpus to compare with\./);
    expect(notes()[0]).toHaveTextContent(/Your target documents\s*2 per million/);
    expect(notes()[0]).not.toHaveTextContent('Base corpus');
  });

  it('closes the explanation on Escape, an outside press and focus leaving, keeping the panel', async () => {
    await mount(11);
    await waitFor(() => expect(why('domain', 'protezione')).toBeInTheDocument());
    const chip = () => why('domain', 'protezione');
    const open = async () => {
      chip().focus();
      await fireEvent.click(chip());
      expect(notes()).toHaveLength(1);
    };
    await open();
    await fireEvent.keyDown(chip(), { key: 'Escape' });
    expect(notes()).toHaveLength(0);
    expect(table()).toBeInTheDocument();
    expect(chip()).toHaveFocus();

    await open();
    await fireEvent.pointerDown(document.body);
    expect(notes()).toHaveLength(0);

    await open();
    box().focus();
    await tick();
    expect(notes()).toHaveLength(0);
  });

  it('drops the explanation with its translation', async () => {
    await mount(11);
    await waitFor(() => expect(why('domain', 'protezione')).toBeInTheDocument());
    await fireEvent.click(why('domain', 'protezione'));
    await fireEvent.click(within(table()).getByRole('button', { name: 'Remove protezione' }));
    await waitFor(() => expect(within(table()).queryByText('protezione')).toBeNull());
    expect(notes()).toHaveLength(0);
  });

  it('measures the translations in the target texts and shows the lines of the first one found', async () => {
    await mount(11);
    await waitFor(() => expect(within(rowOf('protezione')).getByText('57')).toBeInTheDocument());
    expect(compareCalls()[0].body).toEqual({ candidates: ['protezione', 'assicurazioni'] });
    const top = rowOf('protezione');
    for (const text of ['120.5', '19/41', '95%', 'domain']) expect(within(top).getByText(text)).toBeInTheDocument();
    // The base form only when it is not what was typed.
    expect(within(rowOf('assicurazioni')).getByText('assicurazione')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('disponibile')).toBeInTheDocument());
    const lines = calls.find((c) => c.path === '/api/corpora/2/concordance')!;
    expect([lines.params.get('q'), lines.params.get('unit'), lines.params.get('limit')]).toEqual([
      'protezione',
      'lemma',
      '20',
    ]);
    expect(panel()).not.toHaveTextContent('Saved:');
    expect(panel()).not.toHaveTextContent('(base corpus)');
    expect([...status('protezione').options].map((o) => o.value)).toEqual([
      'candidate',
      'approved',
      'admitted',
      'forbidden',
      'superseded',
    ]);
  });

  it('shows a translation held by several rows once, and one the target texts lack as not found', async () => {
    rows = [row(3, 11, 'seguro', 'riparo'), row(7, 11, 'cierre', 'Riparo')];
    await mount(11);
    await waitFor(() =>
      expect(within(rowOf('riparo')).getByText('Not found in the target documents')).toBeInTheDocument(),
    );
    expect(compareCalls()[0].body).toEqual({ candidates: ['riparo'] });
    expect(within(table()).getAllByRole('row')).toHaveLength(2);
  });

  it('opens the first translation found; others open beside it, with a way to all their lines on the Target side', async () => {
    await mount(11);
    await waitFor(() => expect(screen.getByText('disponibile')).toBeInTheDocument());
    expect(toggle('protezione')).toHaveAttribute('aria-expanded', 'true');
    expect(toggle('protezione')).toHaveTextContent('Lines');
    expect(toggle('assicurazioni')).toHaveAttribute('aria-expanded', 'false');
    // Directly under its translation.
    expect(rowOf('protezione').nextElementSibling).toContainElement(linesOf('protezione'));
    await fireEvent.click(toggle('assicurazioni'));
    await waitFor(() => expect(screen.getByText('prima di assicurazione')).toBeInTheDocument());
    expect(screen.getByText('prima di protezione')).toBeInTheDocument();
    await fireEvent.click(
      within(linesOf('assicurazioni')!).getByRole('button', { name: 'All lines (57) in the Concordance' }),
    );
    await waitFor(() => expect(route.screen).toBe('concordance'));
    expect(route.params).toEqual({ q: 'assicurazione', unit: 'lemma', side: 'target' });
    expect(corpusStore.currentId).toBe(2);
  });

  it('keeps what is open, and what is closed, when the translations are measured again', async () => {
    await mount(11);
    await waitFor(() => expect(linesOf('protezione')).not.toBeNull());
    await fireEvent.click(toggle('assicurazioni'));
    await enter('sicura');
    await waitFor(() => expect(compareCalls()).toHaveLength(2));
    await waitFor(() => expect(rowOf('sicura')).toHaveTextContent('Not found'));
    expect(linesOf('protezione')).not.toBeNull();
    expect(linesOf('assicurazioni')).not.toBeNull();
    await fireEvent.click(toggle('protezione'));
    await fireEvent.click(toggle('assicurazioni'));
    expect(linesOf('protezione')).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: 'Remove sicura' }));
    await waitFor(() => expect(compareCalls()).toHaveLength(3));
    await new Promise((r) => setTimeout(r, 0));
    expect(linesOf('protezione')).toBeNull();
    expect(linesOf('assicurazioni')).toBeNull();
  });

  it('leaves the open lines alone, without asking again, when another translation is added', async () => {
    await mount(11);
    await waitFor(() => expect(linesOf('protezione')).not.toBeNull());
    await fireEvent.click(toggle('assicurazioni'));
    await waitFor(() => expect(screen.getByText('prima di assicurazione')).toBeInTheDocument());
    const asked = () => calls.filter((c) => c.path === '/api/corpora/2/concordance').length;
    expect(asked()).toBe(2);
    await enter('sicura');
    await waitFor(() => expect(rowOf('sicura')).toHaveTextContent('Not found'));
    expect(asked()).toBe(2);
    expect(screen.getByText('prima di protezione')).toBeInTheDocument();
    expect(screen.getByText('prima di assicurazione')).toBeInTheDocument();
  });

  it('offers no lines for a translation the target texts lack', async () => {
    rows = [row(3, 11, 'seguro', 'riparo')];
    await mount(11);
    await waitFor(() => expect(rowOf('riparo')).toHaveTextContent('Not found in the target documents'));
    expect(within(table()).queryByRole('button', { name: /^Lines of/ })).toBeNull();
    expect(within(panel()).queryByRole('region', { name: /^Lines of/ })).toBeNull();
  });

  it('says which other terms a translation serves, and opens them', async () => {
    await mount(11);
    expect(lastBenchConcept).toBe(11);
    await fireEvent.click(within(rowOf('protezione')).getByRole('button', { name: /protección/ }));
    await waitFor(() => expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('protección'));
    expect(route.params.concept).toBe('12');
    expect(lastBenchConcept).toBe(12);
    await waitFor(() => expect(screen.getByRole('heading', { level: 2 })).toHaveFocus());
  });

  it('saves a status at once, with no Save button', async () => {
    await mount(11);
    await fireEvent.change(screen.getByRole('combobox', { name: 'Status of protezione' }), {
      target: { value: 'approved' },
    });
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: 'PATCH',
          path: '/api/projects/7/translations/11/candidates/3',
          body: { status: 'approved' },
        }),
      ),
    );
    expect(screen.queryByRole('button', { name: /save|skip/i })).toBeNull();
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/terms')).toHaveLength(2));
    // A status is no reason to measure again.
    expect(compareCalls()).toHaveLength(1);
  });

  it('puts the status back and says why when it is refused', async () => {
    await mount(11);
    refusal = { status: 409, detail: 'Not that one' };
    await fireEvent.change(status('protezione'), { target: { value: 'approved' } });
    await waitFor(() => expect(status('protezione').value).toBe('candidate'));
    expect(messages.current).toMatchObject({ text: 'Not that one', kind: 'err' });
  });

  it('removes every row of a translation, then measures what is left', async () => {
    rows.push(row(8, 11, 'cierre', 'Protezione'));
    await mount(11);
    await fireEvent.click(screen.getByRole('button', { name: 'Remove protezione' }));
    await waitFor(() => expect(compareCalls()).toHaveLength(2));
    expect(writes().map((c) => [c.method, c.path])).toEqual([
      ['DELETE', '/api/projects/7/translations/11/candidates/3'],
      ['DELETE', '/api/projects/7/translations/11/candidates/8'],
    ]);
    expect(compareCalls()[1].body).toEqual({ candidates: ['assicurazioni'] });
    // A removal can unsettle the concept: the totals, and with them the job's progress, are read again.
    expect(calls.filter((c) => c.path === '/api/projects/7/translations')).toHaveLength(2);
  });

  it('edits the row of a translation in the term dialog', async () => {
    await mount(11);
    await fireEvent.click(screen.getByRole('button', { name: 'Edit assicurazioni' }));
    expect(termStore.open).toBe(true);
    expect(termStore).toMatchObject({ editingId: 7 });
  });

  it('compares only the first 10 translations, and says so', async () => {
    rows = Array.from({ length: 12 }, (_, i) => row(20 + i, 11, 'seguro', `word${i}`));
    await mount(11);
    await waitFor(() => expect(compareCalls()).toHaveLength(1));
    expect(compareCalls()[0].body!.candidates).toEqual(Array.from({ length: 10 }, (_, i) => `word${i}`));
    expect(screen.getByText('Only the first 10 translations are compared.')).toBeInTheDocument();
    expect(within(table()).getAllByRole('row')).toHaveLength(13);
  });

  it('adds a translation with Enter; a refusal is said in the interface language', async () => {
    await mount(11);
    await enter('  sicura ');
    await waitFor(() => expect(rowOf('sicura')).toBeDefined());
    expect(writes()[0]).toMatchObject({
      method: 'POST',
      path: '/api/projects/7/translations/11/candidates',
      body: { candidate: 'sicura' },
    });
    expect(box().value).toBe('');
    refusal = { status: 409, detail: { message: 'x', code: 'candidate_exists' } };
    await new Promise((r) => setTimeout(r, 0)); // the first add is over
    await enter('sicura');
    expect(await screen.findByRole('alert')).toHaveTextContent('That candidate is already there');
    expect(box().value).toBe('sicura');
  });

  it('shows where the concept comes from and when it last changed', async () => {
    rows[1] = { ...rows[1], origin: 'keyness' };
    await mount(11);
    expect(within(panel()).getByText('Origin: manual, keyness')).toBeInTheDocument();
    expect(within(panel()).getByText(`Modified: ${fmtDateTime('2026-01-07 12:00:00')}`)).toBeInTheDocument();
  });
});

describe('the concept panel: adding', () => {
  it('has the box above the translations, so a long list never pushes it out of sight', async () => {
    await mount(11);
    expect(box().compareDocumentPosition(table()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('proposes nothing: the Target terms do not show, only the box to type in', async () => {
    keep(w('sicura', 40));
    await mount(11);
    expect(screen.queryByRole('button', { name: '+ sicura' })).toBeNull();
    expect(box()).toBeInTheDocument();
  });
});

describe('the concept panel: edges', () => {
  it('offers nothing that needs a concept for a row without one', async () => {
    rows = [row(9, null, 'clavo', 'chiodo')];
    keep(w('sicura', 40));
    setLastBenchConcept(11);
    await mount(-9);
    await waitFor(() => expect(compareCalls()).toHaveLength(1));
    expect(within(table()).getByText('Candidate')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Edit chiodo' })).toBeInTheDocument();
    for (const name of ['Remove chiodo']) expect(screen.queryByRole('button', { name })).toBeNull();
    expect(within(panel()).queryByRole('combobox')).toBeNull();
    expect(within(panel()).queryByRole('textbox')).toBeNull();
    expect(lastBenchConcept).toBe(11);
    expect(calls.some((c) => c.path.includes('-9'))).toBe(false);
  });

  it('ignores what arrives for a concept no longer shown', async () => {
    let answer!: () => void;
    compareGate = new Promise((r) => (answer = r));
    await mount(11);
    await waitFor(() => expect(compareCalls()).toHaveLength(1));
    compareGate = null;
    await fireEvent.click(screen.getByRole('button', { name: 'arnés' }));
    await waitFor(() => expect(compareCalls()).toHaveLength(2));
    answer();
    await new Promise((r) => setTimeout(r, 0));
    // The first concept's lines are never asked for.
    expect(calls.filter((c) => c.path === '/api/corpora/2/concordance')).toHaveLength(0);
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('arnés');
  });
});

describe('the concept panel: from Target terms', () => {
  const dialog = () => screen.getByRole('dialog', { name: 'Add a translation for “seguro”' });
  const items = () => within(dialog()).getAllByRole('listitem');
  const item = (word: string) => items().find((li) => li.querySelector('.word')!.textContent === word)!;
  const search = () => within(dialog()).getByRole('searchbox', { name: 'Search target terms' });
  async function open(concept = 11) {
    await mount(concept);
    await fireEvent.click(within(panel()).getByRole('button', { name: 'From Target terms…' }));
  }

  it('lists the words kept in Target terms A to Z, and the search narrows them ignoring accents', async () => {
    keep(w('moschettone', 2), w('èlica', 1), w('cordino', 5));
    await open();
    expect(items().map((li) => li.querySelector('.word')!.textContent)).toEqual(['cordino', 'èlica', 'moschettone']);
    await fireEvent.input(search(), { target: { value: 'ELI' } });
    expect(items()).toHaveLength(1);
    await fireEvent.input(search(), { target: { value: 'zzz' } });
    expect(within(dialog()).getByText('No target term matches.')).toBeInTheDocument();
  });

  it('says which other terms use a word, and offers no Add for a word already on this term', async () => {
    keep(w('Imbracatura', 3), w('Protezione', 2), w('cordino', 1));
    await open();
    expect(item('Imbracatura')).toHaveTextContent('Used by: arnés');
    expect(within(item('Imbracatura')).getByRole('button', { name: 'Add Imbracatura' })).toBeEnabled();
    expect(item('Protezione')).toHaveTextContent('Already on this term');
    expect(within(item('Protezione')).queryByRole('button')).toBeNull();
    expect(item('cordino')).not.toHaveTextContent('Used by');
  });

  it('marks the terms that approved the word', async () => {
    keep(w('protezione', 2));
    await mount(14);
    await fireEvent.click(within(panel()).getByRole('button', { name: 'From Target terms…' }));
    expect(screen.getByRole('listitem')).toHaveTextContent('Used by: seguro, protección (approved)');
  });

  it('Add saves the word as a candidate and stays open for another', async () => {
    keep(w('cordino', 1), w('moschettone', 1));
    await open();
    await fireEvent.click(within(item('cordino')).getByRole('button', { name: 'Add cordino' }));
    await waitFor(() => expect(item('cordino')).toHaveTextContent('Already on this term'));
    expect(writes()).toHaveLength(1);
    expect(writes()[0].path).toBe('/api/projects/7/translations/11/candidates');
    expect(writes()[0].body).toEqual({ candidate: 'cordino' });
    expect(dialog()).toBeInTheDocument();
    await waitFor(() => expect(search()).toHaveFocus());
    expect(within(item('moschettone')).getByRole('button', { name: 'Add moschettone' })).toBeEnabled();
  });

  it('says a refusal inside the window', async () => {
    keep(w('cordino', 1));
    refusal = { status: 409, detail: 'At most 10 candidates per entry' };
    await open();
    await fireEvent.click(within(item('cordino')).getByRole('button', { name: 'Add cordino' }));
    await waitFor(() =>
      expect(within(dialog()).getByRole('alert')).toHaveTextContent('At most 10 candidates per entry'),
    );
  });

  it('with no target terms, links to the Target Frequency list', async () => {
    await open();
    expect(within(dialog()).getByRole('link', { name: 'Open the Target Frequency list' })).toHaveAttribute(
      'href',
      '#/frequency?side=target',
    );
  });
});

const side = (name: 'Source' | 'Target') => within(panel()).getByRole('group', { name: new RegExp(`^${name} · `) });

describe('the concept panel: sides', () => {
  it('puts the term in the Source section, the translations in the Target one, and entry actions in neither', async () => {
    await mount(11);
    const [source, target] = [side('Source'), side('Target')];
    expect(within(source).getByRole('heading', { level: 2 })).toHaveTextContent('seguro');
    expect(within(source).getByRole('button', { name: '+ Add synonym' })).toBeInTheDocument();
    expect(within(target).getByRole('table')).toBeInTheDocument();
    expect(target.querySelector('input, select, button')).toBe(box()); // the add box comes first
    for (const name of ['Edit details', 'Delete', 'Close']) {
      const button = within(panel()).getByRole('button', { name });
      expect(button.closest('[role="group"]')).toBeNull();
    }
  });

  it('keeps both sections for a row without a concept', async () => {
    rows = [row(3, null, 'seguro', 'protezione')];
    await mount(-3);
    expect(side('Source')).toHaveTextContent('seguro');
    expect(side('Target')).toHaveTextContent('protezione');
    expect(screen.queryByRole('textbox', { name: 'Add a translation' })).toBeNull();
  });
});
