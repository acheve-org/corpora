import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Candidates from '../src/screens/Candidates.svelte';
import DroppedLink from '../src/lib/ui/DroppedLink.svelte';
import ReviewActions from '../src/lib/ui/ReviewActions.svelte';
import {
  accept,
  basket,
  dropTerms,
  inTermbase,
  isDropped,
  restoreTerms,
  review,
  sendToCandidates,
  STOPLIST_CHANGED,
  syncBasket,
  visible,
  waitingCount,
} from '../src/lib/candidates.svelte';
import { CANDIDATE_ADDED, candidateFor } from '../src/lib/candidateFor.svelte';
import { CORPUS_CHANGED, corpusStore } from '../src/lib/corpus.svelte';
import { t } from '../src/lib/i18n';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { TERM_SAVED, termStore } from '../src/lib/term.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

let calls: { path: string; body: unknown }[];

beforeEach(() => {
  calls = [];
  vi.stubGlobal('fetch', async (path: string, init?: RequestInit) => {
    calls.push({ path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    return { ok: true, status: 200, statusText: 'ok', json: async () => ({}) };
  });
  localStorage.clear();
  corpusStore.list = [
    { id: 1, name: 'c', lang: 'es', project_id: 5, role: 'source' },
    { id: 2, name: 't', lang: 'it', project_id: 5, role: 'target' },
  ] as unknown as Corpus[];
  projectStore.list = [project({ id: 5 })];
  corpusStore.currentId = 1;
  window.dispatchEvent(new CustomEvent(CORPUS_CHANGED));
  review.showDropped = false;
  review.onlyNew = false;
  basket.key = '';
  basket.items = [];
  syncBasket();
});
afterEach(() => {
  vi.unstubAllGlobals();
  projectStore.list = [];
});

const row = (item: string, extra = {}) => ({ item, ...extra });

describe('candidate flags', () => {
  it('hides dropped rows unless asked, and in-termbase rows on request', () => {
    const rows = [row('plazo', { dropped: true }), row('contrato', { in_termbase: 'approved' }), row('garantía')];
    expect(visible(rows).map((r) => r.item)).toEqual(['contrato', 'garantía']);
    review.showDropped = true;
    expect(visible(rows)).toHaveLength(3);
    review.onlyNew = true;
    expect(visible(rows).map((r) => r.item)).toEqual(['plazo', 'garantía']);
  });

  it('drop and restore call the stop list of the corpus and take effect at once, case-insensitively', async () => {
    const r = row('Plazo');
    expect(isDropped(r)).toBe(false);
    expect(await dropTerms(['Plazo'])).toBe(true);
    expect(calls[0]).toEqual({ path: '/api/corpora/1/rejections', body: { terms: ['Plazo'] } });
    expect(isDropped(row('plazo'))).toBe(true);
    await restoreTerms(['plazo']);
    expect(calls[1].path).toBe('/api/corpora/1/rejections/restore');
    expect(isDropped(r)).toBe(false);
  });

  it('a saved term counts as in the termbase', () => {
    window.dispatchEvent(new CustomEvent('term-saved', { detail: { src_term: 'Fianza' } }));
    expect(inTermbase(row('fianza'))).toBe('candidate');
  });
});

describe('the Candidates table', () => {
  const entry = (item: string) => ({
    item,
    pos: 'NOUN',
    origin: 'keyness',
    measure: 'log-likelihood',
    score: 12,
    freq: 3,
    example: '',
  });

  it('keeps terms once per project and language, in the browser', () => {
    expect(sendToCandidates([entry('plazo'), entry('Plazo'), entry('fianza')])).toBe(2);
    expect(sendToCandidates([entry('plazo')])).toBe(0);
    expect(JSON.parse(localStorage.getItem('corpora.candidates.5.es') ?? '[]')).toHaveLength(2);
  });

  it('counts only unused words', () => {
    corpusStore.currentId = 2;
    sendToCandidates([entry('Imbracatura'), entry('rinvio')]);
    expect(waitingCount(5, 'it', [])).toBe(2);
    expect(waitingCount(5, 'it', ['imbracatura'])).toBe(1);
  });

  it('accept on the Target side opens Add as candidate for… with the word, and creates no term', async () => {
    corpusStore.currentId = 2;
    sendToCandidates([entry('termine')]);
    accept(basket.items[0]);
    expect(candidateFor).toMatchObject({ open: true, word: 'termine' });
    candidateFor.open = false;
    expect(calls.some((c) => c.path === '/api/terms')).toBe(false);
    expect(termStore.open).toBe(false);
  });
});

describe('the row actions of an analysis table', () => {
  const props = { item: 'anclaje', pos: 'NOUN', origin: 'frequency', flags: { item: 'anclaje' } };
  const addButton = () => screen.getByRole('button', { name: '+ Term' });
  const terms = () => calls.filter((c) => c.path === '/api/terms');
  // What each button shows: its text, or its icon's name.
  const names = () =>
    screen
      .getAllByRole('button')
      .map((b) => b.querySelector('svg')?.getAttribute('data-icon') ?? b.textContent?.trim());
  afterEach(() => vi.restoreAllMocks());

  it('+ Term on the Source side saves a candidate entry with no translation, without a dialog', async () => {
    termStore.open = false;
    render(ReviewActions, props);
    await fireEvent.click(addButton());
    await waitFor(() => expect(terms()).toHaveLength(1));
    expect(terms()[0].body).toMatchObject({
      project_id: 5,
      src_term: 'anclaje',
      tgt_term: '',
      status: 'candidate',
      pos: 'noun',
      origin: 'frequency',
    });
    expect(termStore.open).toBe(false);
    await waitFor(() => expect(inTermbase({ item: 'anclaje' })).toBe('candidate'));
    await waitFor(() => expect(screen.queryByRole('button', { name: '+ Term' })).toBeNull());
  });

  it('says the term was saved and offers to translate it', async () => {
    vi.stubGlobal('fetch', async () => ({
      ok: true,
      status: 200,
      statusText: 'ok',
      json: async () => ({ id: 9, concept_id: 4 }),
    }));
    const say = vi.spyOn(messages, 'say');
    render(ReviewActions, props);
    await fireEvent.click(addButton());
    await waitFor(() =>
      expect(say).toHaveBeenCalledWith('Term added to the termbase.', 'ok', {
        label: 'Translate now',
        href: '#/termbase?concept=4',
      }),
    );
  });

  it('two quick clicks save one entry', async () => {
    render(ReviewActions, props);
    const button = addButton();
    await Promise.all([fireEvent.click(button), fireEvent.click(button)]);
    await waitFor(() => expect(inTermbase({ item: 'anclaje' })).toBe('candidate'));
    expect(terms()).toHaveLength(1);
  });

  it('a word already in the termbase has no + Term', () => {
    render(ReviewActions, { ...props, flags: { item: 'anclaje', in_termbase: 'approved' } });
    expect(screen.queryByRole('button', { name: '+ Term' })).toBeNull();
  });

  it('a refusal is said and the row is not marked', async () => {
    vi.stubGlobal('fetch', async (path: string) => {
      calls.push({ path, body: undefined });
      return { ok: false, status: 409, statusText: 'Conflict', json: async () => ({ detail: 'already there' }) };
    });
    const say = vi.spyOn(messages, 'say');
    render(ReviewActions, props);
    await fireEvent.click(addButton());
    await waitFor(() => expect(say).toHaveBeenCalledWith('already there', 'err'));
    expect(terms()).toHaveLength(1);
    expect(inTermbase({ item: 'anclaje' })).toBe('');
    expect(addButton()).toBeInTheDocument();
  });

  it('the Source side has no → Terms button', () => {
    render(ReviewActions, props);
    expect(names()).toEqual(['term', 'drop']);
    expect(addButton()).toHaveAttribute('title', 'Add this word to the termbase');
  });

  it('the Target side has Add as candidate for…, → Terms and Drop', () => {
    corpusStore.currentId = 2;
    render(ReviewActions, props);
    // Icons, still named as before; the tooltips say what each does.
    expect(names()).toEqual(['candidate', 'keep', 'drop']);
    expect(screen.getByRole('button', { name: 'Add as candidate for…' })).toHaveAttribute(
      'title',
      'Add this word as a candidate translation of a termbase entry',
    );
    expect(screen.getByRole('button', { name: '→ Terms' })).toHaveAttribute(
      'title',
      'Keep this word in Target terms to review it later',
    );
  });

  it('each button name contains the text it shows (label in name)', () => {
    corpusStore.currentId = 2;
    render(ReviewActions, props);
    for (const button of screen.getAllByRole('button')) {
      const shown = button.textContent!.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      expect(button).toHaveAccessibleName(new RegExp(shown, 'i'));
    }
    // The empty Target terms page names the button as the rows show it.
    expect(t('cand.emptyHint')).toContain(t('cand.sendShort'));
  });
});

describe('the link to the dropped words', () => {
  it("counts the side's list, follows the stop list and the corpus, and links to that side's view", async () => {
    let words = [{ term: 'plazo', created: '' }];
    vi.stubGlobal('fetch', async (path: string) => {
      calls.push({ path, body: undefined });
      return { ok: true, status: 200, statusText: 'ok', json: async () => words };
    });
    window.location.hash = '#/frequency?side=source';
    render(DroppedLink);
    const link = await screen.findByRole('link', { name: 'Dropped words (1)' });
    expect(link).toHaveAttribute('href', '#/dropped?side=source');
    expect(calls.at(-1)!.path).toBe('/api/corpora/1/rejections');
    words = [
      { term: 'fianza', created: '' },
      { term: 'obra', created: '' },
    ];
    window.dispatchEvent(new CustomEvent(STOPLIST_CHANGED));
    expect(await screen.findByRole('link', { name: 'Dropped words (2)' })).toBeInTheDocument();
    words = [];
    corpusStore.currentId = 2;
    expect(await screen.findByRole('link', { name: 'Dropped words (0)' })).toBeInTheDocument();
    expect(calls.at(-1)!.path).toBe('/api/corpora/2/rejections');
  });
});

describe('the Candidates screen', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', async (path: string) => {
      const body = path.endsWith('/term-status') ? [{ item: 'plazo' }] : [];
      return { ok: true, status: 200, statusText: 'ok', json: async () => body };
    });
  });
  const entry = {
    item: 'plazo',
    pos: 'NOUN',
    origin: 'keyness',
    measure: 'log-likelihood',
    score: 12,
    freq: 3,
    example: '',
  };

  it('leaves the dropped words to their own view', async () => {
    corpusStore.currentId = 2;
    syncBasket();
    sendToCandidates([entry]);
    render(Candidates);
    await screen.findByRole('button', { name: 'Remove' });
    expect(screen.queryByText(/Dropped words/)).not.toBeInTheDocument();
  });

  it('on the Target side Use for… adds the word as a candidate for an entry (one at a time), and Drop stays', async () => {
    corpusStore.currentId = 2;
    syncBasket();
    sendToCandidates([entry]);
    render(Candidates);
    expect(await screen.findByRole('button', { name: 'Drop' })).toBeInTheDocument();
    const acc = screen.getByRole('button', { name: 'Use for…' });
    expect(acc.title).toContain('candidate translation of a termbase entry (one at a time)');
    await fireEvent.click(acc);
    await waitFor(() => expect(candidateFor).toMatchObject({ open: true, word: 'plazo' }));
    candidateFor.open = false;
  });

  it('keeps a word added through the picker, and links what it is used for', async () => {
    const term = (id: number, concept_id: number, src_term: string, tgt_term: string) => ({
      id,
      concept_id,
      src_term,
      tgt_term,
      status: 'candidate',
    });
    let terms: unknown[] = [];
    const asked: string[] = [];
    vi.stubGlobal('fetch', async (path: string) => {
      asked.push(path);
      const body = path.startsWith('/api/terms') ? terms : [];
      return { ok: true, status: 200, statusText: 'ok', json: async () => body };
    });
    corpusStore.currentId = 2;
    syncBasket();
    sendToCandidates([{ ...entry, item: 'Imbracatura' }]);
    render(Candidates);
    expect(await screen.findByRole('columnheader', { name: /Used for/ })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Translation' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'arnés' })).toBeNull();

    terms = [term(1, 3, 'arnés', 'imbracatura'), term(2, 4, 'cinturón', 'imbracatura'), term(3, 3, 'arneses', '')];
    window.dispatchEvent(new CustomEvent(CANDIDATE_ADDED, { detail: { word: 'Imbracatura', concept: 3 } }));

    expect(await screen.findByRole('link', { name: 'arnés' })).toHaveAttribute('href', '#/termbase?concept=3');
    expect(screen.getByRole('link', { name: 'cinturón' })).toHaveAttribute('href', '#/termbase?concept=4');
    expect(screen.getByRole('link', { name: 'Imbracatura' })).toBeInTheDocument(); // still listed
    expect(basket.items.map((c) => c.item)).toEqual(['Imbracatura']);
    expect(asked).toContain('/api/terms?project=5&limit=20000');

    terms = [];
    window.dispatchEvent(new CustomEvent(TERM_SAVED));
    await waitFor(() => expect(screen.queryByRole('link', { name: 'arnés' })).toBeNull());
  });
});
