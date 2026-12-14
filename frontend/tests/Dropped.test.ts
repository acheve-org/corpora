import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Dropped from '../src/screens/Dropped.svelte';
import { CORPUS_CHANGED, corpusStore } from '../src/lib/corpus.svelte';
import { fmtDateTime } from '../src/lib/i18n';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import type { Corpus } from '../src/lib/types';
import { project } from './fixtures';

type Word = { term: string; created: string };
const PLAZO: Word = { term: 'plazo', created: '2026-12-02 10:00:00' };
const VIVIENDA: Word = { term: 'vivienda', created: '2026-12-08 10:00:00' };

// The store keeps each corpus's list: every test uses its own corpus ids.
let src = 0;
let tgt = 0;
let lists: Record<number, Word[]>;
let fail: 'get' | 'restore' | null;
let posts: { path: string; body: { terms: string[] } }[];
/** Holds a corpus's next GET until released. */
let hold: { id: number; release: Promise<void> } | null;

const answer = (ok: boolean, body: unknown) => ({
  ok,
  status: ok ? 200 : 500,
  statusText: ok ? 'ok' : 'Server error',
  json: async () => body,
});

beforeEach(() => {
  src += 10;
  tgt = src + 1;
  lists = { [src]: [PLAZO, VIVIENDA], [tgt]: [{ term: 'obra', created: '2026-12-03 10:00:00' }] };
  fail = null;
  posts = [];
  hold = null;
  vi.stubGlobal('fetch', async (path: string, init?: RequestInit) => {
    const id = Number(/corpora\/(\d+)/.exec(path)?.[1]);
    if (init?.body) {
      const body = JSON.parse(String(init.body));
      posts.push({ path, body });
      if (fail === 'restore') return answer(false, { detail: 'not now' });
      lists[id] = lists[id].filter((w) => !body.terms.includes(w.term));
      return answer(true, {});
    }
    if (hold?.id === id) await hold.release;
    return fail === 'get' ? answer(false, { detail: 'down' }) : answer(true, lists[id]);
  });
  corpusStore.list = [
    { id: src, name: 'c', lang: 'es', project_id: 5, role: 'source' },
    { id: tgt, name: 't', lang: 'it', project_id: 5, role: 'target' },
  ] as unknown as Corpus[];
  projectStore.list = [project({ id: 5 })];
  corpusStore.currentId = src;
  corpusStore.loaded = true;
  window.location.hash = '#/dropped?side=source';
  messages.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  projectStore.list = [];
  corpusStore.list = [];
  corpusStore.currentId = null;
});

const words = () =>
  screen
    .queryAllByRole('row')
    .filter((r) => r.querySelector('[data-restore]'))
    .map((r) => r.textContent!);
const restoreButton = (word: string) => screen.getByRole('button', { name: `Restore ${word}` });

describe('the Dropped words screen', () => {
  it('lists the dropped words, newest first', async () => {
    render(Dropped);
    await screen.findByText('vivienda');
    expect(words()[0]).toContain('vivienda');
    expect(words()[0]).toContain(fmtDateTime(VIVIENDA.created));
    expect(words()[1]).toContain('plazo');
    expect(screen.getByText('2 words')).toBeInTheDocument();
  });

  it('filters the list', async () => {
    render(Dropped);
    await screen.findByText('vivienda');
    await fireEvent.input(screen.getByRole('searchbox'), { target: { value: 'pla' } });
    await waitFor(() => expect(screen.queryByText('vivienda')).not.toBeInTheDocument());
    expect(screen.getByText('plazo')).toBeInTheDocument();
  });

  it('restores one word and moves focus on', async () => {
    render(Dropped);
    await screen.findByText('vivienda');
    await fireEvent.click(restoreButton('vivienda'));
    await waitFor(() => expect(screen.queryByText('vivienda')).not.toBeInTheDocument());
    expect(posts[0]).toEqual({ path: `/api/corpora/${src}/rejections/restore`, body: { terms: ['vivienda'] } });
    await waitFor(() => expect(restoreButton('plazo')).toHaveFocus());
    await fireEvent.click(restoreButton('plazo'));
    await waitFor(() => expect(screen.getByRole('link', { name: 'Open the Frequency list' })).toHaveFocus());
  });

  it('keeps a word the server refuses to restore', async () => {
    render(Dropped);
    await screen.findByText('vivienda');
    fail = 'restore';
    await fireEvent.click(restoreButton('vivienda'));
    await waitFor(() => expect(messages.current?.text).toContain('not now'));
    expect(screen.getByText('vivienda')).toBeInTheDocument();
  });

  it('says when the list cannot be loaded, and retries', async () => {
    fail = 'get';
    render(Dropped);
    expect(await screen.findByText('The dropped words could not be loaded.')).toBeInTheDocument();
    expect(screen.queryByText('Nothing dropped yet')).not.toBeInTheDocument();
    fail = null;
    await fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('vivienda')).toBeInTheDocument();
  });

  it('shows the empty card', async () => {
    lists[src] = [];
    render(Dropped);
    expect(await screen.findByText('Nothing dropped yet')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open the Frequency list' })).toHaveAttribute(
      'href',
      '#/frequency?side=source',
    );
  });

  it("never shows one side's words under the other", async () => {
    let release = () => {};
    hold = { id: src, release: new Promise<void>((r) => (release = r)) };
    render(Dropped);
    corpusStore.currentId = tgt;
    window.dispatchEvent(new CustomEvent(CORPUS_CHANGED));
    await screen.findByText('obra');
    release();
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByText('obra')).toBeInTheDocument();
    expect(screen.queryByText('vivienda')).not.toBeInTheDocument();
  });
});
