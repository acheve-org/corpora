import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import CheckText from '../src/screens/CheckText.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';

// The two sides of an es → it project.
const SOURCE = {
  id: 7,
  name: 'Acme · source',
  lang: 'es',
  project_id: 3,
  is_reference: 0,
  role: 'source',
  docs: 1,
  tokens: 10,
};
const TARGET = {
  id: 8,
  name: 'Acme · target',
  lang: 'it',
  project_id: 3,
  is_reference: 0,
  role: 'target',
  docs: 1,
  tokens: 10,
};

describe('CheckText', () => {
  let calls: { url: string; body: Record<string, unknown> }[];
  beforeEach(() => {
    calls = [];
    corpusStore.list = [SOURCE, TARGET] as never;
    corpusStore.currentId = 7;
    corpusStore.loaded = true;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, body: JSON.parse(String(init?.body)) });
        return new Response(
          JSON.stringify({
            lang: 'it',
            lines: [
              {
                text: 'Il contratto e l’accordo.',
                marks: [
                  {
                    start: 3,
                    end: 12,
                    kind: 'term',
                    term: 'contratto',
                    of: 'contrato',
                    translations: [],
                    forbidden: [],
                    ids: [1],
                  },
                  {
                    start: 17,
                    end: 24,
                    kind: 'forbidden',
                    term: 'accordo',
                    of: 'contrato',
                    translations: ['contratto'],
                    forbidden: [],
                    ids: [2],
                  },
                ],
              },
            ],
            summary: { hits: 1, forbidden: 1 },
          }),
          { status: 200, headers: { 'content-type': 'application/json' } },
        );
      }),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    corpusStore.list = [];
    corpusStore.currentId = null;
  });

  it('on the Target side checks a draft translation in the target language, with non-colour cues', async () => {
    corpusStore.currentId = 8;
    render(CheckText);
    expect(screen.getByText('A draft translation (it)')).toBeInTheDocument();
    await fireEvent.input(screen.getByLabelText('Text to check'), { target: { value: 'Il contratto e l’accordo.' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Check' }));
    await waitFor(() => expect(screen.getByText('1 termbase hits, 1 forbidden translations')).toBeInTheDocument());
    expect(calls[0].url).toContain('/api/corpora/8/check-text');
    expect(calls[0].body).toEqual({ text: 'Il contratto e l’accordo.', lang: 'it' });
    const ok = document.querySelector('.hit-term');
    const bad = document.querySelector('.hit-forbidden');
    expect(ok?.textContent).toBe('contratto');
    expect(bad?.textContent).toBe('accordo');
    expect(bad).toHaveAttribute('title', 'Forbidden translation: “accordo”. Use: contratto');
  });

  it('on the Source side checks a source segment in the source language', async () => {
    render(CheckText);
    expect(screen.getByText('A source segment (es)')).toBeInTheDocument();
    await fireEvent.input(screen.getByLabelText('Text to check'), { target: { value: 'El contrato.' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Check' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toContain('/api/corpora/7/check-text');
    expect(calls[0].body).toEqual({ text: 'El contrato.', lang: 'es' });
  });

  it('has no language choice: the side decides', () => {
    render(CheckText);
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(screen.queryByText(/A draft translation/)).toBeNull();
  });

  it('asks for text first', async () => {
    render(CheckText);
    await fireEvent.click(screen.getByRole('button', { name: 'Check' }));
    expect(calls).toHaveLength(0);
  });
});
