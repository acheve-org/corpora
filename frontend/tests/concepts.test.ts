import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../src/lib/api';
import {
  byTranslation,
  filterConcepts,
  groupConcepts,
  sharedWith,
  sortConcepts,
  termDraft,
  type Filters,
} from '../src/lib/concepts';
import { setLang } from '../src/lib/i18n';
import {
  addSynonym,
  candidateError,
  joinConcepts,
  restoreConcepts,
  separateTerm,
  setStatus,
} from '../src/lib/translations.svelte';
import type { Term } from '../src/lib/types';

const row = (
  id: number,
  concept_id: number,
  src_term: string,
  tgt_term: string,
  status = 'candidate',
  over: Partial<Term> = {},
) => ({ id, concept_id, src_term, tgt_term, status, pos: '', domain: '', updated: `2026-01-0${id}`, ...over }) as Term;
const rows = [
  row(1, 10, 'vivienda', 'abitazione', 'candidate'),
  row(2, 10, 'domicilio', 'Abitazione', 'approved'),
  row(3, 11, 'seguro', 'protezione'),
  row(4, 12, 'protección', 'protezione', 'approved'),
  row(5, 13, 'arnés', ''),
];
const NONE: Filters = { q: '', status: '', domain: '', pos: '', since: '', toSettle: false };

describe('concept model', () => {
  it('groups synonyms and takes the strongest status', () => {
    const [v] = groupConcepts(rows, new Map([[10, { hits: 64, docs: 3 }]]));
    expect(v.terms).toEqual(['vivienda', 'domicilio']);
    expect(v.translations).toHaveLength(1);
    expect(v.translations[0]).toMatchObject({ key: 'abitazione', status: 'approved', ids: [1, 2] });
    expect(v).toMatchObject({ hits: 64, settled: true });
  });

  it('orders rows by id, names each term once and keeps the latest change', () => {
    const [c] = groupConcepts(
      [
        row(3, 1, 'Casa', 'dimora', 'forbidden'),
        row(2, 1, 'hogar', 'casa', 'superseded'),
        row(1, 1, 'casa', 'Casa', 'admitted'),
      ],
      new Map(),
    );
    expect(c.rows.map((r) => r.id)).toEqual([1, 2, 3]);
    expect(c.terms).toEqual(['casa', 'hogar']);
    expect(c.translations.map((x) => [x.term, x.status, x.first.id])).toEqual([
      ['Casa', 'admitted', 1],
      ['dimora', 'forbidden', 3],
    ]);
    expect(c).toMatchObject({ updated: '2026-01-03', hits: 0, docs: 0, settled: false });
  });

  it('keeps rows without a concept apart', () => {
    const cs = groupConcepts(
      [row(1, 7, 'a', ''), { ...row(2, 7, 'b', ''), concept_id: null }, { ...row(3, 7, 'c', ''), concept_id: null }],
      new Map(),
    );
    expect(cs.map((c) => c.terms)).toEqual([['a'], ['b'], ['c']]);
  });

  it('finds shared translations and pivots', () => {
    const cs = groupConcepts(rows, new Map());
    expect([...sharedWith(cs)]).toEqual([['protezione', [11, 12]]]);
    expect(
      byTranslation(cs)
        .find((r) => r.key === 'protezione')!
        .uses.map((u) => u.concept.id),
    ).toEqual([11, 12]);
    expect(byTranslation(cs).map((r) => r.key)).not.toContain('');
  });

  it('filters by any row and keeps the whole concept', () => {
    const cs = groupConcepts(rows, new Map());
    expect(filterConcepts(cs, { ...NONE, q: 'domic' }).map((c) => c.id)).toEqual([10]);
    expect(filterConcepts(cs, { ...NONE, toSettle: true }).map((c) => c.id)).toEqual([11, 13]);
    expect(sortConcepts(cs, 'term')[0].terms[0]).toBe('arnés');
  });

  it('searches both languages in any case; the other filters apply to one row, the search apart', () => {
    const cs = groupConcepts(
      [
        row(1, 1, 'casa', 'dimora', 'approved', { domain: 'Law', pos: 'noun' }),
        row(2, 1, 'hogar', 'focolare'),
        row(3, 2, 'pared', 'muro'),
      ],
      new Map(),
    );
    const ids = (f: Partial<Filters>) => filterConcepts(cs, { ...NONE, ...f }).map((c) => c.id);
    expect(ids({})).toEqual([1, 2]);
    expect(ids({ q: ' FOCO ' })).toEqual([1]);
    expect(ids({ status: 'approved' })).toEqual([1]);
    expect(ids({ domain: 'law' })).toEqual([1]);
    expect(ids({ pos: 'noun' })).toEqual([1]);
    expect(ids({ since: '2026-01-03' })).toEqual([2]);
    expect(ids({ status: 'approved', q: 'hogar' })).toEqual([1]);
    expect(ids({ status: 'approved', q: 'muro' })).toEqual([]);
    expect(ids({ status: 'approved', since: '2026-01-02' })).toEqual([]);
    expect(filterConcepts(cs, { ...NONE, domain: 'law' })[0].rows).toHaveLength(2);
  });

  it('filters by status on the translations, whatever an empty synonym row says', () => {
    const cs = groupConcepts(
      [
        row(1, 1, 'casa', 'dimora', 'approved'),
        row(2, 1, 'hogar', ''),
        row(3, 2, 'pared', 'muro', 'approved'),
        row(4, 2, 'muralla', 'Muro', 'candidate', { domain: 'law' }),
        row(5, 3, 'arnés', ''),
      ],
      new Map(),
    );
    const ids = (f: Partial<Filters>) => filterConcepts(cs, { ...NONE, ...f }).map((c) => c.id);
    expect(ids({ status: 'candidate' })).toEqual([3]); // only the concept without any translation
    expect(ids({ status: 'approved' })).toEqual([1, 2]);
    expect(ids({ status: 'approved', domain: 'law' })).toEqual([2]); // the row's translation is approved
  });

  it('sorts by hits then term, by term, or by last change', () => {
    const touched = rows.map((r) => (r.id === 3 ? { ...r, updated: '2026-02-01' } : r));
    const cs = groupConcepts(
      touched,
      new Map([
        [10, { hits: 9, docs: 1 }],
        [11, { hits: 5, docs: 1 }],
        [12, { hits: 5, docs: 1 }],
      ]),
    );
    expect(sortConcepts(cs, 'hits').map((c) => c.id)).toEqual([10, 12, 11, 13]);
    expect(sortConcepts(cs, 'term').map((c) => c.id)).toEqual([13, 12, 11, 10]);
    expect(sortConcepts(cs, 'updated').map((c) => c.id)).toEqual([11, 13, 12, 10]);
    expect(cs.map((c) => c.id)).toEqual([10, 11, 12, 13]);
  });

  it('makes the term dialog arguments of a row', () => {
    const r = row(4, 12, 'protección', 'protezione', 'approved', {
      context: 'x',
      context_source: 'doc',
      tgt_gender: 'feminine',
      src_lang: 'es',
    });
    expect(termDraft(r)).toMatchObject({
      id: 4,
      source: 'protección',
      target: 'protezione',
      status: 'approved',
      example: 'x',
      exampleSource: 'doc',
      tgtGender: 'feminine',
      srcLang: 'es',
    });
  });
});

describe('concept API client', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setLang('en');
  });

  const mock = (status: number, body?: unknown) => {
    const fetch = vi.fn().mockResolvedValue(new Response(body === undefined ? null : JSON.stringify(body), { status }));
    vi.stubGlobal('fetch', fetch);
    return fetch;
  };
  const sent = (fetch: ReturnType<typeof mock>) => {
    const [url, init] = fetch.mock.calls[0] as [string, RequestInit];
    return [init.method, url, JSON.parse(init.body as string)];
  };
  const undo = [{ id: 3, concept_id: 11, status: 'candidate', joined_status: 'approved' }];
  const joined = { concept_id: 10, added_id: null, undo, clashes: [{ translation: 'protezione', status: 'approved' }] };

  it.each([
    [
      'sets a status',
      () => setStatus(1, 10, 2, 'approved'),
      'PATCH',
      '/api/projects/1/translations/10/candidates/2',
      { status: 'approved' },
    ],
    [
      'joins concepts',
      () => joinConcepts(1, 10, [11, 12]),
      'POST',
      '/api/projects/1/translations/10/join',
      { concept_ids: [11, 12] },
    ],
    [
      'adds a synonym',
      () => addSynonym(1, 10, 'hogar'),
      'POST',
      '/api/projects/1/translations/10/synonyms',
      { src_term: 'hogar' },
    ],
    [
      'separates a term',
      () => separateTerm(1, 10, 'hogar'),
      'POST',
      '/api/projects/1/translations/10/separate',
      { src_term: 'hogar' },
    ],
  ])('%s', async (_name, call, method, url, body) => {
    const fetch = mock(200, joined);
    expect(await call()).toEqual(joined);
    expect(sent(fetch)).toEqual([method, url, body]);
  });

  it('sends the undo rows back as they are', async () => {
    const fetch = mock(204);
    await restoreConcepts(1, undo);
    expect(sent(fetch)).toEqual(['POST', '/api/projects/1/translations/restore', { rows: undo }]);
  });

  it.each([
    ['synonym_exists', 'That term is already there'],
    ['one_term', 'The entry has no other term'],
  ])('words the refusal %s', (code, text) => {
    const err = new ApiError('server text', 409, code);
    expect(candidateError(err)).toBe(text);
  });
});
