import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import SynonymBar from '../src/lib/ui/SynonymBar.svelte';
import { groupConcepts } from '../src/lib/concepts';
import { setLang } from '../src/lib/i18n';
import { messages } from '../src/lib/messages.svelte';
import type { Term } from '../src/lib/types';

const row = (id: number, concept_id: number, src_term: string, src_lang = 'es'): Term => ({
  id,
  concept_id,
  project_id: 7,
  project: 'Acme',
  src_lang,
  tgt_lang: 'it',
  src_term,
  tgt_term: '',
  pos: '',
  status: 'candidate',
  domain: '',
  definition: '',
  notes: '',
  context: '',
  context_source: '',
  tgt_context: '',
  origin: 'manual',
  updated: '2026-01-01 12:00:00',
});

const all = groupConcepts(
  [
    row(1, 10, 'vivienda'),
    row(2, 10, 'domicilio'),
    row(3, 11, 'seguro'),
    row(4, 12, 'segmento'),
    row(5, 13, 'segnale', 'it'),
  ],
  new Map(),
);

let calls: { method: string; path: string; body?: unknown }[];
let addedId: number | null;
let refusal: { status: number; detail: unknown } | null;
let gate: Promise<void> | null;
const onchanged = vi.fn(async () => {});
const onjoined = vi.fn();

beforeEach(() => {
  setLang('en');
  calls = [];
  addedId = null;
  refusal = null;
  gate = null;
  messages.clear();
  onchanged.mockClear();
  onjoined.mockClear();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url, 'http://x').pathname;
      calls.push({ method: init?.method ?? 'GET', path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      if (gate) await gate;
      const answer = refusal
        ? { detail: refusal.detail }
        : path.endsWith('/separate')
          ? { concept_id: 20 }
          : { concept_id: 10, added_id: addedId, undo: [], clashes: [] };
      const status = refusal?.status ?? 200;
      return { ok: status < 400, status, statusText: 'x', json: async () => answer };
    }),
  );
});

afterEach(() => vi.unstubAllGlobals());

const mountBar = (id: number) =>
  render(SynonymBar, { project: 7, concept: all.find((c) => c.id === id)!, all, onchanged, onjoined });
const addButton = () => screen.getByRole('button', { name: '+ Add synonym' });
const box = () => screen.getByRole('combobox', { name: 'Synonym' });
const type = async (value: string) => {
  await fireEvent.click(addButton());
  await fireEvent.input(box(), { target: { value } });
};
const options = () => screen.queryAllByRole('option').map((o) => o.textContent!.replace(/\s+/g, ' ').trim());

describe('SynonymBar', () => {
  it('joins an existing term picked from the box', async () => {
    await mountBar(10);
    await fireEvent.click(screen.getByRole('button', { name: '+ Add synonym' }));
    await fireEvent.input(screen.getByRole('combobox', { name: 'Synonym' }), { target: { value: 'seg' } });
    await fireEvent.click(screen.getByRole('option', { name: /seguro/ }));
    await waitFor(() =>
      expect(calls.at(-1)).toMatchObject({
        path: '/api/projects/7/translations/10/join',
        body: { concept_ids: [11] },
      }),
    );
    await waitFor(() => expect(onjoined).toHaveBeenCalledWith(expect.objectContaining({ concept_id: 10 })));
    expect(onchanged).not.toHaveBeenCalled();
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(addButton()).toHaveFocus();
  });

  it('offers the terms of other concepts of the same languages, and the text as a new term', async () => {
    await mountBar(10);
    await type('seg');
    expect(options()).toEqual([
      'segmento in your termbase · join',
      'seguro in your termbase · join',
      'Add "seg" as a new term',
    ]);
    // A term already offered is not offered as new; its own terms are not offered.
    await fireEvent.input(box(), { target: { value: 'Seguro' } });
    expect(options()).toEqual(['seguro in your termbase · join']);
    await fireEvent.input(box(), { target: { value: 'domi' } });
    expect(options()).toEqual(['Add "domi" as a new term']);
  });

  it('adds a new term, which is no join', async () => {
    addedId = 99;
    await mountBar(10);
    await type(' morada ');
    await fireEvent.click(screen.getByRole('option', { name: 'Add "morada" as a new term' }));
    await waitFor(() => expect(onchanged).toHaveBeenCalled());
    expect(calls).toEqual([
      { method: 'POST', path: '/api/projects/7/translations/10/synonyms', body: { src_term: 'morada' } },
    ]);
    expect(onjoined).not.toHaveBeenCalled();
  });

  it('picks with the arrows and Enter; Escape closes the box only', async () => {
    await mountBar(10);
    await type('seg');
    await fireEvent.keyDown(box(), { key: 'ArrowDown' });
    const second = screen.getAllByRole('option')[1];
    expect(second).toHaveAttribute('aria-selected', 'true');
    expect(box()).toHaveAttribute('aria-activedescendant', second.id);
    await fireEvent.keyDown(box(), { key: 'Enter' });
    await waitFor(() => expect(calls.at(-1)).toMatchObject({ body: { concept_ids: [11] } }));

    await type('seg');
    // Not cancelled would mean the page also closes the panel.
    expect(await fireEvent.keyDown(box(), { key: 'Escape' })).toBe(false);
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(addButton()).toHaveFocus();
    expect(calls).toHaveLength(1);
  });

  it('separates a term with its ×', async () => {
    await mountBar(10);
    await fireEvent.click(screen.getByRole('button', { name: 'Separate domicilio' }));
    await waitFor(() => expect(onchanged).toHaveBeenCalled());
    expect(calls).toEqual([
      { method: 'POST', path: '/api/projects/7/translations/10/separate', body: { src_term: 'domicilio' } },
    ]);
  });

  it('has no × for a concept of one term', async () => {
    await mountBar(11);
    expect(screen.queryByRole('button', { name: /Separate/ })).toBeNull();
    expect(addButton()).toBeInTheDocument();
  });

  it('says a refusal in the interface language', async () => {
    refusal = { status: 409, detail: { message: 'x', code: 'synonym_exists' } };
    await mountBar(10);
    await type('morada');
    await fireEvent.keyDown(box(), { key: 'Enter' });
    await waitFor(() => expect(messages.current).toMatchObject({ text: 'That term is already there', kind: 'err' }));
    expect(onjoined).not.toHaveBeenCalled();
    expect(onchanged).not.toHaveBeenCalled();
  });

  it('reports a join that answers after the bar is gone, once', async () => {
    let answer!: () => void;
    gate = new Promise((r) => (answer = r));
    const { unmount } = await mountBar(10);
    await type('seguro');
    await fireEvent.keyDown(box(), { key: 'Enter' });
    await fireEvent.click(addButton());
    unmount();
    answer();
    await waitFor(() => expect(onjoined).toHaveBeenCalledTimes(1));
    expect(calls).toHaveLength(1);
  });
});
