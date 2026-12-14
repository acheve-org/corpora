import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TermImport from '../src/screens/TermImport.svelte';
import { project } from './fixtures';

const res = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: 'x', json: async () => body });
let sent: { path: string; form: FormData }[];
let swapped: boolean;
let mapping: Record<string, number>;
let rows: string[][];
const report = (applied: boolean) => ({
  format: 'sheet',
  src_lang: 'es',
  tgt_lang: 'it',
  swapped,
  applied,
  to_add: 2,
  duplicates: 1,
  rejected: 1,
  total: 4,
  sample: [],
  duplicate_rows: [{ row: 3, src_term: 'a', tgt_term: 'b' }],
  rejected_rows: [{ row: 4, src_term: 'c', tgt_term: '', reason: 'A approved entry needs a translation' }],
});

beforeEach(() => {
  sent = [];
  swapped = false;
  mapping = { src_term: 0, tgt_term: 1 };
  rows = [
    ['Source', 'Translation'],
    ['a', 'b'],
  ];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url, 'http://x').pathname;
      sent.push({ path, form: init?.body as FormData });
      if (path.endsWith('/preview')) {
        return res(200, { kind: 'sheet', rows, columns: rows[0].length, total_rows: 1, header: true, mapping });
      }
      return res(200, report((init?.body as FormData).get('dry_run') === 'false'));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe('TermImport', () => {
  it('previews, runs a dry run, then applies the import', async () => {
    const onimported = vi.fn();
    render(TermImport, { open: true, project: project(), onimported });
    expect(screen.getByText('Into the termbase of Acme (es → it)')).toBeInTheDocument();
    const input = screen.getByLabelText(/File \(/) as HTMLInputElement;
    await fireEvent.change(input, { target: { files: [new File(['Source,Translation\na,b\n'], 'g.csv')] } });
    await waitFor(() => expect(screen.getByLabelText('Meaning of column 1')).toBeTruthy());
    expect((screen.getByLabelText('Meaning of column 2') as HTMLSelectElement).value).toBe('tgt_term');
    expect(sent[0].form.get('project_id')).toBe('7'); // the preview needs the project too
    // No project, general termbase or language pair to pick: the project decides.
    expect(screen.queryByLabelText('Import into')).toBeNull();
    expect(screen.queryByLabelText('Source language')).toBeNull();
    expect(screen.queryByLabelText('Target language')).toBeNull();
    const apply = screen.getByRole('button', { name: 'Import' }) as HTMLButtonElement;
    expect(apply.disabled).toBe(true); // nothing is stored before the check
    await fireEvent.click(screen.getByRole('button', { name: 'Check file' }));
    await waitFor(() => expect(screen.getByText(/2 to add/)).toBeTruthy());
    expect(screen.getByText(/needs a translation/)).toBeTruthy();
    const dry = sent.at(-1)!.form;
    expect(dry.get('dry_run')).toBe('true');
    expect(dry.get('project_id')).toBe('7');
    expect(dry.has('src_lang')).toBe(false);
    expect(dry.has('tgt_lang')).toBe(false);
    expect(screen.queryByText(/written the other way round/)).toBeNull();
    expect(JSON.parse(String(dry.get('mapping')))).toEqual({ src_term: 0, tgt_term: 1 });
    await fireEvent.click(screen.getByRole('button', { name: 'Import 2 entries' }));
    await waitFor(() => expect(onimported).toHaveBeenCalled());
    expect(sent.at(-1)!.form.get('dry_run')).toBe('false');
  });

  it('says so when the file was written the other way round and was swapped', async () => {
    swapped = true;
    render(TermImport, { open: true, project: project(), onimported: vi.fn() });
    const input = screen.getByLabelText(/File \(/) as HTMLInputElement;
    await fireEvent.change(input, { target: { files: [new File(['x'], 'g.tbx')] } });
    await waitFor(() => expect(screen.getByLabelText('Meaning of column 1')).toBeTruthy());
    await fireEvent.click(screen.getByRole('button', { name: 'Check file' }));
    await waitFor(() =>
      expect(
        screen.getByText('The file was written the other way round: its entries were swapped to es → it.'),
      ).toBeInTheDocument(),
    );
  });

  it('shows a guessed target example column and lets it be picked', async () => {
    rows = [
      ['Source', 'Translation', 'Target context'],
      ['a', 'b', 'una b'],
    ];
    mapping = { src_term: 0, tgt_term: 1, tgt_context: 2 };
    render(TermImport, { open: true, project: project(), onimported: vi.fn() });
    const input = screen.getByLabelText(/File \(/) as HTMLInputElement;
    await fireEvent.change(input, { target: { files: [new File(['x'], 'g.csv')] } });
    await waitFor(() => expect(screen.getByLabelText('Meaning of column 3')).toBeTruthy());
    const third = screen.getByLabelText('Meaning of column 3') as HTMLSelectElement;
    expect(third.value).toBe('tgt_context');
    expect(third.selectedOptions[0].textContent).toBe('Target example');
    const second = screen.getByLabelText('Meaning of column 2') as HTMLSelectElement;
    expect([...second.options].map((o) => o.value)).toContain('tgt_context');
  });
});
