import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import DocumentReader from '../src/screens/DocumentReader.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { go, route } from '../src/lib/router.svelte';
import { messages } from '../src/lib/messages.svelte';
import type { DocBlocks } from '../src/lib/types';

const meta = (id: number, over: Partial<DocBlocks['document']> = {}): DocBlocks['document'] => ({
  id,
  corpus_id: 1,
  title: `Doc ${id}`,
  source: 'brochure.pdf',
  kind: 'file',
  author: '',
  date: '2023-11',
  text_type: 'Brochure',
  tags: [],
  tokens: 83991,
  aligned: false,
  ...over,
});

/** A page of the document: blocks `start`.. up to `total`, text "D<id> p<n>". */
const page = (
  id: number,
  start: number,
  limit: number,
  total: number,
  over: Partial<DocBlocks['document']> = {},
): DocBlocks => ({
  document: meta(id, over),
  blocks: Array.from({ length: Math.max(0, Math.min(limit, total - start)) }, (_, i) => ({
    n: start + i,
    text: `D${id} p${start + i}`,
    pair: over.aligned ? `T${id} p${start + i}` : '',
  })),
  total,
});

type Reply = { status: number; body: unknown } | Promise<{ status: number; body: unknown }>;
let urls: URL[];
let reply: (u: URL, method: string) => Reply;

let observers: { cb: IntersectionObserverCallback; targets: Element[]; live: boolean }[];

beforeEach(() => {
  urls = [];
  observers = [];
  reply = (u) => {
    const id = Number(u.pathname.split('/')[3]);
    const start = Number(u.searchParams.get('start') ?? 0);
    const limit = Number(u.searchParams.get('limit') ?? 100);
    return { status: 200, body: page(id, start, limit, 250) };
  };
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const u = new URL(url, 'http://x');
      urls.push(u);
      const r = await reply(u, init?.method ?? 'GET');
      return { ok: r.status < 400, status: r.status, statusText: 'x', json: async () => r.body };
    }),
  );
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      rec: { cb: IntersectionObserverCallback; targets: Element[]; live: boolean };
      constructor(cb: IntersectionObserverCallback) {
        this.rec = { cb, targets: [], live: true };
        observers.push(this.rec);
      }
      observe(el: Element) {
        this.rec.targets.push(el);
      }
      unobserve() {}
      disconnect() {
        this.rec.live = false;
      }
    },
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  corpusStore.currentId = null;
  go('sources');
});

const blockCalls = () => urls.filter((u) => u.pathname.endsWith('/blocks'));
/** Fire the live observer as if the sentinel scrolled into view. */
const reachEnd = async () => {
  const o = observers.filter((x) => x.live && x.targets.length).at(-1);
  expect(o).toBeDefined();
  o!.cb(
    [{ isIntersecting: true, target: o!.targets[0] } as unknown as IntersectionObserverEntry],
    {} as IntersectionObserver,
  );
  await tick();
};

const open = (doc: string) => {
  go('sources-read', { doc });
  return render(DocumentReader);
};

describe('DocumentReader', () => {
  it('shows the title, the metadata and the first page as paragraphs', async () => {
    open('7');
    expect(await screen.findByRole('heading', { level: 2, name: 'Doc 7' })).toBeInTheDocument();
    expect(blockCalls()[0].pathname).toBe('/api/documents/7/blocks');
    expect(blockCalls()[0].searchParams.get('start')).toBe('0');
    expect(blockCalls()[0].searchParams.get('limit')).toBe('100');
    expect(screen.getByText('Brochure')).toBeInTheDocument();
    expect(screen.getByText('2023-11')).toBeInTheDocument();
    expect(screen.getByText('83,991 words')).toBeInTheDocument();
    expect(screen.getByText('brochure.pdf')).toBeInTheDocument();
    expect(screen.queryByText('aligned')).not.toBeInTheDocument();
    const paras = document.querySelectorAll('.prose p');
    expect(paras).toHaveLength(100);
    expect(paras[0].textContent).toBe('D7 p0');
    expect(screen.getByRole('button', { name: 'Edit details' })).toBeInTheDocument();
  });

  it('loads the next page when the end comes into view, and stops at the total', async () => {
    open('7');
    await screen.findByText('D7 p99');
    await reachEnd();
    await screen.findByText('D7 p199');
    expect(blockCalls()[1].searchParams.get('start')).toBe('100');
    await reachEnd();
    await screen.findByText('D7 p249');
    expect(blockCalls()[2].searchParams.get('start')).toBe('200');
    expect(document.querySelectorAll('.prose p')).toHaveLength(250);
    // Everything is loaded: no sentinel left to watch, no further request.
    expect(observers.filter((x) => x.live && x.targets.length)).toHaveLength(0);
    expect(blockCalls()).toHaveLength(3);
  });

  it('says it is loading more while the next page is on its way', async () => {
    open('7');
    await screen.findByText('D7 p99');
    let release!: () => void;
    reply = (u) =>
      new Promise((res) => {
        release = () => res({ status: 200, body: page(7, Number(u.searchParams.get('start')), 100, 250) });
      });
    await reachEnd();
    expect(screen.getByRole('status')).toHaveTextContent('Loading more…');
    release();
    await screen.findByText('D7 p199');
    expect(screen.getByRole('status')).toHaveTextContent('');
  });

  it('shows aligned segments as numbered rows with their pairs', async () => {
    reply = () => ({ status: 200, body: page(9, 0, 100, 2, { aligned: true }) });
    open('9');
    await screen.findByText('D9 p0');
    const rows = document.querySelectorAll('.pairs .row');
    expect(rows).toHaveLength(2);
    // The backend numbers segments from 0; the reader shows them from 1.
    expect(rows[0].querySelector('.n')!.textContent).toBe('1');
    expect(rows[1].querySelector('.n')!.textContent).toBe('2');
    expect(rows[1].textContent).toContain('D9 p1');
    expect(rows[1].textContent).toContain('T9 p1');
    expect(screen.getByText('aligned')).toBeInTheDocument();
    expect(document.querySelector('.prose')).toBeNull();
  });

  it('keeps a long unbroken string in an aligned row from widening the page', async () => {
    reply = () => ({ status: 200, body: page(9, 0, 100, 1, { aligned: true }) });
    open('9');
    await screen.findByText('D9 p0');
    const row = document.querySelector<HTMLElement>('.pairs .row')!;
    expect(getComputedStyle(row).gridTemplateColumns).toBe('40px minmax(0px, 1fr) minmax(0px, 1fr)');
    const spans = row.querySelectorAll<HTMLElement>('span:not(.n)');
    expect(spans).toHaveLength(2);
    for (const s of spans) expect(getComputedStyle(s).overflowWrap).toBe('anywhere');
  });

  it('offers Retry when a later page fails, and loads that page again', async () => {
    open('7');
    await screen.findByText('D7 p99');
    reply = () => ({ status: 500, body: { detail: 'Server down' } });
    await reachEnd();
    expect(await screen.findByText('Server down')).toBeInTheDocument();
    reply = (u) => ({ status: 200, body: page(7, Number(u.searchParams.get('start')), 100, 250) });
    await fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await screen.findByText('D7 p199');
    const calls = blockCalls();
    expect(calls.at(-1)!.searchParams.get('start')).toBe('100');
    expect(calls.at(-2)!.searchParams.get('start')).toBe('100');
    expect(screen.queryByText('Server down')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
  });

  it('shows Document not found for a 404', async () => {
    reply = () => ({ status: 404, body: { detail: 'Document not found' } });
    open('7');
    expect(await screen.findByText('Document not found')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { level: 2 })).not.toBeInTheDocument();
  });

  it.each(['', 'abc', '-3', '1.5'])('shows Document not found for doc=%j without asking the server', async (doc) => {
    go('sources-read', doc ? { doc } : {});
    render(DocumentReader);
    expect(await screen.findByText('Document not found')).toBeInTheDocument();
    expect(blockCalls()).toHaveLength(0);
  });

  it('drops the answer for a document left behind', async () => {
    const pending: Record<number, () => void> = {};
    reply = (u) => {
      const id = Number(u.pathname.split('/')[3]);
      return new Promise((res) => {
        pending[id] = () => res({ status: 200, body: page(id, 0, 100, 3) });
      });
    };
    open('7');
    await waitFor(() => expect(pending[7]).toBeDefined());
    go('sources-read', { doc: '8' });
    await waitFor(() => expect(pending[8]).toBeDefined());
    pending[8]();
    await screen.findByRole('heading', { level: 2, name: 'Doc 8' });
    pending[7]();
    await tick();
    await tick();
    expect(screen.getByRole('heading', { level: 2, name: 'Doc 8' })).toBeInTheDocument();
    expect(screen.queryByText('D7 p0')).not.toBeInTheDocument();
    expect(document.querySelectorAll('.prose p')).toHaveLength(3);
  });

  it('edits the details and shows the new metadata after saving', async () => {
    // Saving runs in the working corpus, whichever corpus the document belongs to.
    corpusStore.currentId = 2;
    let title = 'Doc 7';
    reply = (u, method) => {
      if (method === 'PATCH') {
        title = 'Renamed';
        return { status: 200, body: {} };
      }
      if (u.pathname.endsWith('/facets'))
        return { status: 200, body: { tags: [], text_types: [], date_min: '', date_max: '' } };
      if (u.pathname === '/api/documents/7') {
        return {
          status: 200,
          body: {
            id: 7,
            corpus_id: 1,
            title,
            source: 'brochure.pdf',
            kind: 'file',
            text_type: 'Brochure',
            doc_date: '2023-11',
            author: '',
            n_tokens: 83991,
            pipeline: '',
            lang_check: '',
            added: '',
            segmented: 0,
            pair_doc_id: null,
            chars: 0,
            tags: [],
            stale: false,
          },
        };
      }
      return { status: 200, body: page(7, 0, 100, 3, { title }) };
    };
    open('7');
    await screen.findByRole('heading', { level: 2, name: 'Doc 7' });
    await fireEvent.click(screen.getByRole('button', { name: 'Edit details' }));
    const input = await screen.findByDisplayValue('Doc 7');
    expect(urls.some((u) => u.pathname === '/api/corpora/1/facets')).toBe(true);
    await fireEvent.input(input, { target: { value: 'Renamed' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'Renamed' })).toBeInTheDocument();
  });

  it('Remove asks first, then deletes the document and goes back to Sources', async () => {
    open('7');
    await screen.findByText('D7 p0');
    await fireEvent.click(screen.getByRole('button', { name: 'Remove' }));
    const dialog = screen.getByRole('dialog', { name: 'Remove this document?' });
    expect(within(dialog).getByText(/Move “Doc 7” to the Trash/)).toBeInTheDocument();
    await fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(route.screen).toBe('sources'));
    expect(urls.some((u) => u.pathname === '/api/documents/7')).toBe(true);
    expect(messages.current?.text).toBe('Document removed.');
  });

  it('cancelling Remove deletes nothing', async () => {
    open('7');
    await screen.findByText('D7 p0');
    await fireEvent.click(screen.getByRole('button', { name: 'Remove' }));
    await fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }));
    expect(urls.some((u) => u.pathname === '/api/documents/7')).toBe(false);
    expect(route.screen).toBe('sources-read');
  });

  describe('Find in document', () => {
    let scrolled: Element[];
    beforeEach(() => {
      scrolled = [];
      Element.prototype.scrollIntoView = vi.fn(function (this: Element) {
        scrolled.push(this);
      });
      // Three pages of "D7 p<n>"; the word "Razón" is in blocks 5, 150 and 240 (one per page).
      reply = (u) => {
        const start = Number(u.searchParams.get('start') ?? 0);
        const body = page(7, start, 100, 250);
        body.blocks = body.blocks.map((b) => ([5, 150, 240].includes(b.n) ? { ...b, text: `${b.text} la Razón` } : b));
        return { status: 200, body };
      };
    });
    afterEach(() => {
      delete (Element.prototype as Partial<Element>).scrollIntoView;
    });

    const findBox = () => screen.getByRole('searchbox', { name: 'Find in document' });
    const count = () => document.querySelector('.find-count')!;
    const current = () => document.querySelector('mark.current');

    it('loads the remaining pages, counts the matches and moves between them', async () => {
      open('7');
      await screen.findByText(/D7 p99/);
      expect(blockCalls()).toHaveLength(1);
      await fireEvent.input(findBox(), { target: { value: 'razon' } });
      await waitFor(() => expect(count()).toHaveTextContent('1 of 3'));
      // One request per remaining page, in order.
      expect(blockCalls().map((u) => u.searchParams.get('start'))).toEqual(['0', '100', '200']);
      const marks = document.querySelectorAll('mark');
      expect(marks).toHaveLength(3);
      expect([...marks].map((m) => m.textContent)).toEqual(['Razón', 'Razón', 'Razón']);
      expect(current()).toBe(marks[0]);
      await waitFor(() => expect(scrolled.at(-1)).toBe(marks[0]));

      await fireEvent.keyDown(findBox(), { key: 'Enter' });
      expect(count()).toHaveTextContent('2 of 3');
      expect(current()).toBe(document.querySelectorAll('mark')[1]);
      await waitFor(() => expect(scrolled.at(-1)).toBe(document.querySelectorAll('mark')[1]));

      await fireEvent.keyDown(findBox(), { key: 'Enter', shiftKey: true });
      await fireEvent.keyDown(findBox(), { key: 'Enter', shiftKey: true });
      expect(count()).toHaveTextContent('3 of 3');
      expect(current()).toBe(document.querySelectorAll('mark')[2]);
      await waitFor(() => expect(scrolled.at(-1)).toBe(document.querySelectorAll('mark')[2]));

      await fireEvent.keyDown(findBox(), { key: 'Enter' });
      expect(count()).toHaveTextContent('1 of 3');

      // A new query starts again from its first match.
      await fireEvent.keyDown(findBox(), { key: 'Enter' });
      expect(count()).toHaveTextContent('2 of 3');
      await fireEvent.input(findBox(), { target: { value: 'RAZÓN' } });
      expect(count()).toHaveTextContent('1 of 3');
      expect(current()).toBe(document.querySelectorAll('mark')[0]);

      // Clearing the field removes the highlights.
      await fireEvent.input(findBox(), { target: { value: '' } });
      expect(document.querySelectorAll('mark')).toHaveLength(0);
      expect(count()).toHaveTextContent('');
      expect(blockCalls()).toHaveLength(3);
    });

    it('says No matches when nothing is found', async () => {
      open('7');
      await screen.findByText(/D7 p99/);
      await fireEvent.input(findBox(), { target: { value: 'zzz' } });
      await waitFor(() => expect(count()).toHaveTextContent('No matches'));
      expect(blockCalls()).toHaveLength(3);
      expect(document.querySelectorAll('mark')).toHaveLength(0);
    });

    /** Later pages of document 7 wait until released; everything else answers at once. */
    const holdLaterPages = () => {
      const held: (() => void)[] = [];
      const answer = reply;
      reply = (u, method) => {
        const r = answer(u, method);
        if (u.pathname !== '/api/documents/7/blocks' || u.searchParams.get('start') === '0') return r;
        return new Promise((res) => held.push(() => res(r)));
      };
      return held;
    };

    it('says it is loading the whole document until the matches can be counted', async () => {
      const held = holdLaterPages();
      open('7');
      await screen.findByText(/D7 p99/);
      await fireEvent.input(findBox(), { target: { value: 'razon' } });
      await waitFor(() => expect(held).toHaveLength(1));
      expect(count()).toHaveTextContent('Loading the whole document…');
      held[0]();
      await waitFor(() => expect(held).toHaveLength(2));
      expect(count()).toHaveTextContent('Loading the whole document…');
      held[1]();
      await waitFor(() => expect(count()).toHaveTextContent('1 of 3'));
    });

    it('stops loading pages when the reader is left', async () => {
      const held = holdLaterPages();
      const { unmount } = open('7');
      await screen.findByText(/D7 p99/);
      await fireEvent.input(findBox(), { target: { value: 'razon' } });
      await waitFor(() => expect(held).toHaveLength(1));
      unmount();
      held[0]();
      await new Promise((r) => setTimeout(r, 20));
      expect(blockCalls().map((u) => u.searchParams.get('start'))).toEqual(['0', '100']);
    });

    it('finds in the next document while the last one was still loading', async () => {
      reply = (u) => {
        const id = Number(u.pathname.split('/')[3]);
        return { status: 200, body: page(id, Number(u.searchParams.get('start')), 100, 250) };
      };
      const held = holdLaterPages();
      open('7');
      await screen.findByText(/D7 p99/);
      await fireEvent.input(findBox(), { target: { value: 'p1' } });
      await waitFor(() => expect(held).toHaveLength(1));
      go('sources-read', { doc: '8' });
      await screen.findByText('D8 p99');
      await fireEvent.input(findBox(), { target: { value: 'p24' } });
      await waitFor(() => expect(count()).toHaveTextContent('1 of 11'));
      const doc8 = blockCalls().filter((u) => u.pathname === '/api/documents/8/blocks');
      expect(doc8.map((u) => u.searchParams.get('start'))).toEqual(['0', '100', '200']);
      // Document 7's page, answered late, changes nothing.
      held[0]();
      await new Promise((r) => setTimeout(r, 20));
      expect(screen.queryByText(/D7 p/)).not.toBeInTheDocument();
      expect(count()).toHaveTextContent('1 of 11');
    });

    it('does not move between matches on an Enter that ends a composition', async () => {
      open('7');
      await screen.findByText(/D7 p99/);
      await fireEvent.input(findBox(), { target: { value: 'razon' } });
      await waitFor(() => expect(count()).toHaveTextContent('1 of 3'));
      await fireEvent.keyDown(findBox(), { key: 'Enter', isComposing: true });
      expect(count()).toHaveTextContent('1 of 3');
      await fireEvent.keyDown(findBox(), { key: 'Enter' });
      expect(count()).toHaveTextContent('2 of 3');
    });

    it('highlights matches in both sides of aligned rows', async () => {
      reply = () => ({
        status: 200,
        body: {
          ...page(9, 0, 100, 2, { aligned: true }),
          blocks: [
            { n: 0, text: 'The dose', pair: 'La dosis' },
            { n: 1, text: 'No match', pair: 'Dosis alta' },
          ],
        },
      });
      open('9');
      await screen.findByText('The dose');
      await fireEvent.input(findBox(), { target: { value: 'dos' } });
      await waitFor(() => expect(count()).toHaveTextContent('1 of 3'));
      expect([...document.querySelectorAll('mark')].map((m) => m.textContent)).toEqual(['dos', 'dos', 'Dos']);
      expect(blockCalls()).toHaveLength(1);
    });
  });
});
