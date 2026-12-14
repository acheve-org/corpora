import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import CorrectLemmaDialog from '../src/lib/ui/CorrectLemmaDialog.svelte';
import LemmaFixes from '../src/lib/ui/LemmaFixes.svelte';
import { setLang } from '../src/lib/i18n';
import { messages } from '../src/lib/messages.svelte';
import type { LemmaFix, LemmaForm } from '../src/lib/types';

interface Call {
  method: string;
  path: string;
  params: URLSearchParams;
  body?: Record<string, unknown>;
}
let calls: Call[];
let fixes: LemmaFix[];
let forms: LemmaForm[];

const res = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: 'x', json: async () => body });

beforeEach(() => {
  setLang('en');
  calls = [];
  fixes = [];
  forms = [{ form: 'petates', upos: 'NOUN', lemma: 'petat', freq: 2, rule: null }];
  messages.clear();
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
      if (u.pathname === '/api/languages/es/lemma-fixes') {
        if (method === 'GET') return res(200, fixes);
        if (method === 'PUT') {
          const b = calls.at(-1)!.body as unknown as LemmaFix;
          fixes = [{ ...b, tokens: 2 }];
          forms = [
            {
              form: 'petates',
              upos: 'NOUN',
              lemma: b.lemma,
              freq: 2,
              rule: { form: b.form, upos: b.upos, lemma: b.lemma },
            },
          ];
          return res(200, { changed: 2 });
        }
        if (method === 'DELETE') {
          fixes = [];
          forms = [{ form: 'petates', upos: 'NOUN', lemma: 'petat', freq: 2, rule: null }];
          return res(200, { changed: 2 });
        }
      }
      if (u.pathname === '/api/corpora/3/lemma-forms') return res(200, { lang: 'es', forms });
      return res(404, { detail: 'nope' });
    }),
  );
});

afterEach(() => vi.unstubAllGlobals());

describe('LemmaFixes (Languages screen)', () => {
  it('adds a correction and lists it', async () => {
    render(LemmaFixes, { lang: 'es', name: 'Spanish' });
    await screen.findByText('No corrections for Spanish yet.');
    await fireEvent.input(screen.getByLabelText('Word form'), { target: { value: 'Petates' } });
    await fireEvent.input(screen.getByLabelText('Lemma'), { target: { value: 'petate' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Add correction' }));
    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    const put = calls.find((c) => c.method === 'PUT')!;
    expect(put.body).toEqual({ form: 'Petates', upos: '', lemma: 'petate' });
    const row = within(screen.getByRole('table')).getAllByRole('row')[1];
    expect(row.textContent).toContain('petate');
    expect(row.textContent).toContain('Any');
    expect(messages.current?.text).toBe('Correction saved. 2 words updated.');
  });

  it('removes a correction', async () => {
    fixes = [{ form: 'petates', upos: 'NOUN', lemma: 'petate', tokens: 2 }];
    render(LemmaFixes, { lang: 'es', name: 'Spanish' });
    await fireEvent.click(await screen.findByRole('button', { name: 'Remove the correction for petates' }));
    await screen.findByText('No corrections for Spanish yet.');
    const del = calls.find((c) => c.method === 'DELETE')!;
    expect(del.params.get('form')).toBe('petates');
    expect(del.params.get('upos')).toBe('NOUN');
  });
});

describe('CorrectLemmaDialog (Frequency)', () => {
  it('shows the forms of a lemma and saves a correction, refreshing the results on close', async () => {
    const onchanged = vi.fn();
    render(CorrectLemmaDialog, { open: true, corpusId: 3, item: 'petat', unit: 'lemma', onchanged });
    const input = await screen.findByLabelText('Lemma of petates (NOUN)');
    expect(calls[0].params.get('lemma')).toBe('petat');
    const save = screen.getByRole('button', { name: 'Save the lemma of petates' }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await fireEvent.input(input, { target: { value: 'petate' } });
    expect(save.disabled).toBe(false);
    await fireEvent.click(save);
    await screen.findByText('Corrected');
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ form: 'petates', upos: '', lemma: 'petate' });
    // reloaded by the forms it showed: they no longer have the lemma it was opened for
    const reload = calls.filter((c) => c.path === '/api/corpora/3/lemma-forms').at(-1)!;
    expect(reload.params.getAll('form')).toEqual(['petates']);
    expect(reload.params.get('lemma')).toBeNull();
    expect(onchanged).not.toHaveBeenCalled();
    // the footer's Close (the header's × has the same name)
    await fireEvent.click(screen.getAllByRole('button', { name: 'Close' }).at(-1)!);
    await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(1));
  });

  it('limits a correction to the part of speech when asked, and can remove it', async () => {
    render(CorrectLemmaDialog, { open: true, corpusId: 3, item: 'petates', unit: 'form' });
    const input = await screen.findByLabelText('Lemma of petates (NOUN)');
    expect(calls[0].params.get('form')).toBe('petates');
    await fireEvent.input(input, { target: { value: 'petate' } });
    await fireEvent.click(screen.getByLabelText('Only as NOUN'));
    await fireEvent.click(screen.getByRole('button', { name: 'Save the lemma of petates' }));
    await screen.findByText('Corrected');
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ form: 'petates', upos: 'NOUN', lemma: 'petate' });
    await fireEvent.click(screen.getByRole('button', { name: 'Remove the correction for petates' }));
    await waitFor(() => expect(screen.queryByText('Corrected')).toBeNull());
  });
});
