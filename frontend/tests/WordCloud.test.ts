import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WordCloud from '../src/screens/WordCloud.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { keynessMemo } from '../src/lib/explore.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go } from '../src/lib/router.svelte';
import type { CloudItem } from '../src/lib/cloud';
import { project } from './fixtures';

const drawn: string[][] = [];
vi.mock('../src/lib/cloud', () => ({
  layoutCloud: (list: CloudItem[]) => {
    drawn.push(list.map((i) => i.word));
    return [];
  },
}));

// `a` is dropped; eleven others follow it.
const WORDS = 'abcdefghijkl'.split('');
let calls: URL[];

beforeEach(() => {
  drawn.length = 0;
  calls = [];
  corpusStore.list = [
    { id: 1, name: 'ES', lang: 'es', project_id: 7, is_reference: 0, role: 'source', docs: 2, tokens: 10 } as never,
  ];
  projectStore.list = [project()];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  go('cloud');
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    fillRect() {},
    fillText() {},
    measureText: () => ({ width: 1 }),
  } as never);
  vi.stubGlobal(
    'fetch',
    vi.fn(async (path: string) => {
      const url = new URL(path, 'http://x');
      calls.push(url);
      const rows = WORDS.map((item, i) => ({ item, freq: 100 - i, ll: 100 - i, dropped: item === 'a' }));
      const body = url.pathname.endsWith('/rejections')
        ? [{ term: 'a', created: '' }]
        : url.pathname.endsWith('/frequency') || url.pathname.endsWith('/keyness')
          ? rows.slice(0, Number(url.searchParams.get('limit')))
          : {};
      return { ok: true, status: 200, statusText: 'OK', json: async () => body } as Response;
    }),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  keynessMemo.last = null;
  projectStore.list = [];
  corpusStore.list = [];
  corpusStore.currentId = null;
});

describe('the Word cloud', () => {
  it.each(['frequency', 'keyness'])('leaves dropped words out and stays full (%s)', async (source) => {
    if (source === 'keyness') keynessMemo.last = { min_freq: 3 };
    render(WordCloud);
    await fireEvent.change(screen.getByLabelText('Source'), { target: { value: source } });
    await fireEvent.input(screen.getByLabelText('Words'), { target: { value: '10' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Draw' }));
    await waitFor(() => expect(drawn.length).toBeGreaterThan(0));
    expect(drawn.at(-1)).toEqual(WORDS.slice(1, 11));
    const asked = calls.find((u) => u.pathname.endsWith(`/${source}`))!;
    expect(asked.searchParams.get('limit')).toBe('11');
  });
});
