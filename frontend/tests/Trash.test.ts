import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Trash from '../src/screens/Trash.svelte';
import { reloadProgress } from '../src/lib/progress.svelte';

vi.mock('../src/lib/progress.svelte', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../src/lib/progress.svelte')>()),
  reloadProgress: vi.fn(async () => {}),
}));

const LIST = {
  retention_days: 30,
  projects: [
    { id: 5, name: 'Acme', src_lang: 'es', tgt_lang: 'it', docs: 12, terms: 40, deleted_at: '2026-01-03 10:00:00' },
  ],
  corpora: [{ id: 3, name: 'Old corpus', lang: 'es', docs: 2, deleted_at: '2026-01-01 10:00:00' }],
  documents: [
    { id: 9, title: 'Lease', corpus: 'ES', aligned: 1, partner: 'Contratto', deleted_at: '2026-01-02 10:00:00' },
  ],
  terms: [],
};

let calls: { url: string; method: string; body?: string }[] = [];

beforeEach(() => {
  calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method ?? 'GET', body: init?.body as string | undefined });
      const json = (x: unknown) => ({ ok: true, status: 200, json: async () => x }) as Response;
      if (url.startsWith('/api/trash') && (init?.method ?? 'GET') === 'GET') return json(LIST);
      if (url.startsWith('/api/projects')) return json([]);
      if (url.startsWith('/api/corpora')) return json([]);
      if (url === '/api/import') {
        return json({
          dry_run: true,
          created: {},
          existing: {},
          rejected: 0,
          conflicts: [],
          conflict_count: 0,
          jobs: [],
        });
      }
      return json({});
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe('Trash screen', () => {
  it('lists trashed items with their aligned partner and restores one', async () => {
    render(Trash);
    expect(await screen.findByText('Old corpus')).toBeInTheDocument();
    expect(screen.getByText(/aligned with “Contratto”/)).toBeInTheDocument();
    const restore = screen.getAllByRole('button', { name: 'Restore' });
    await fireEvent.click(restore[2]);
    await waitFor(() => expect(calls.some((c) => c.url === '/api/trash/restore')).toBe(true));
    const sent = calls.find((c) => c.url === '/api/trash/restore')!;
    expect(JSON.parse(sent.body!)).toEqual({ kind: 'document', ids: [9] });
  });

  it('asks before deleting forever', async () => {
    render(Trash);
    await screen.findByText('Old corpus');
    await fireEvent.click(screen.getAllByRole('button', { name: 'Delete forever' })[1]);
    expect(calls.some((c) => c.url === '/api/trash/delete')).toBe(false);
    const all = screen.getAllByRole('button', { name: 'Delete forever', hidden: true });
    await fireEvent.click(all[all.length - 1]); // the dialog's own button comes last
    await waitFor(() => expect(calls.some((c) => c.url === '/api/trash/delete')).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url === '/api/trash/delete')!.body!)).toEqual({ kind: 'corpus', ids: [3] });
  });
});

describe('Trashed projects', () => {
  it('refreshes the job progress after a restore (a restored term can change the number of entries)', async () => {
    vi.mocked(reloadProgress).mockClear();
    render(Trash);
    const row = (await screen.findByText('Acme')).closest('tr')!;
    await fireEvent.click(within(row).getByRole('button', { name: 'Restore' }));
    await waitFor(() => expect(reloadProgress).toHaveBeenCalled());
  });

  it('shows a trashed project as one row, with its pair, and restores it whole', async () => {
    render(Trash);
    const name = await screen.findByText('Acme');
    const row = name.closest('tr')!;
    expect(row).toHaveTextContent('(es → it)');
    expect(row).toHaveTextContent('12');
    expect(row).toHaveTextContent('40');
    expect(screen.getByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Base corpora' })).toBeInTheDocument();
    await fireEvent.click(within(row).getByRole('button', { name: 'Restore' }));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/trash/restore')).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url === '/api/trash/restore')!.body!)).toEqual({ kind: 'project', ids: [5] });
  });

  it('deletes a project forever after confirmation', async () => {
    render(Trash);
    const row = (await screen.findByText('Acme')).closest('tr')!;
    await fireEvent.click(within(row).getByRole('button', { name: 'Delete forever' }));
    const all = screen.getAllByRole('button', { name: 'Delete forever', hidden: true });
    await fireEvent.click(all[all.length - 1]);
    await waitFor(() => expect(calls.some((c) => c.url === '/api/trash/delete')).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url === '/api/trash/delete')!.body!)).toEqual({ kind: 'project', ids: [5] });
  });
});

describe('Backup passphrase', () => {
  it('without a passphrase the export is the plain download', async () => {
    const assign = vi.fn();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: {
        ...window.location,
        assign,
        set href(v: string) {
          assign(v);
        },
      },
    });
    render(Trash);
    await screen.findByText('Old corpus');
    await fireEvent.click(screen.getByRole('button', { name: 'Back up the whole database' }));
    expect(assign).toHaveBeenCalledWith('/api/backup');
    expect(calls.some((c) => c.url === '/api/backup/encrypted')).toBe(false);
  });

  it('with a passphrase the export is a POST, and a short one is refused first', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x');
    URL.revokeObjectURL = vi.fn();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, method: init?.method ?? 'GET', body: init?.body as string | undefined });
        if (url === '/api/backup/encrypted') {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ 'content-disposition': 'attachment; filename="b.zip.enc"' }),
            blob: async () => new Blob(['x']),
          } as Response;
        }
        const json = (x: unknown) => ({ ok: true, status: 200, json: async () => x }) as Response;
        return url.startsWith('/api/trash') ? json(LIST) : json([]);
      }),
    );
    render(Trash);
    await screen.findByText('Old corpus');
    const pass = screen.getByLabelText('Passphrase to encrypt the export');
    await fireEvent.input(pass, { target: { value: 'short' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Back up the whole database' }));
    expect(calls.some((c) => c.url === '/api/backup/encrypted')).toBe(false);
    await fireEvent.input(pass, { target: { value: 'a long passphrase' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Back up the whole database' }));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/backup/encrypted')).toBe(true));
    const sent = calls.find((c) => c.url === '/api/backup/encrypted')!;
    expect(sent.method).toBe('POST');
    expect(JSON.parse(sent.body!)).toEqual({ passphrase: 'a long passphrase' });
  });

  it('the import form sends the passphrase of an encrypted file', async () => {
    render(Trash);
    await screen.findByText('Old corpus');
    await fireEvent.change(screen.getByLabelText('Export file (.zip or .json)'), {
      target: { files: [new File(['x'], 'b.zip.enc')] },
    });
    await fireEvent.input(screen.getByLabelText('Passphrase (encrypted files)'), {
      target: { value: 'a long passphrase' },
    });
    await fireEvent.click(screen.getByRole('button', { name: 'Check (no changes)' }));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/import')).toBe(true));
    const form = calls.find((c) => c.url === '/api/import')!.body as unknown as FormData;
    expect(form.get('passphrase')).toBe('a long passphrase');
    expect(form.has('project_id')).toBe(false);
    expect(screen.queryByLabelText('Import into')).toBeNull();
  });
});
