# Translation Panel Mirror Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The *By translation* side panel mirrors *By source term*: translation, hits and one example on top; below, the entries it translates, each opening its own Source lines.

**Architecture:** One new read endpoint tells which lemma queries count a concept's source terms. The lines come from the existing concordance endpoint, rendered by `TranslationLines.svelte`, which learns about sides. The target example uses stored rows or the existing examples endpoint.

**Tech Stack:** FastAPI + SQLite (pytest), Svelte 5 (Vitest, Testing Library).

**Spec:** [docs/superpowers/specs/2026-12-14-translation-panel-mirror-design.md](../specs/2026-12-14-translation-panel-mirror-design.md)

## Global Constraints

- Interface is English only; new copy goes in `frontend/src/lib/locales/en.ts`.
- The *By source term* panel, both left-hand lists and hit counting do not change.
- Status, remove, *Same meaning?* and clicking an entry keep behaving as now.
- Python tests: `mise run test`; lint: `mise run lint`; types: `uv run mypy`. UI: `mise run ui:test`, and `npm run check && npm run lint` in `frontend/`.

## Review Focus

- Switching translations quickly: an example or lines of the previous one must never appear in the new panel.
- Documents change while the panel is open: source lines and example are fetched again, not left stale.
- A stored target context belonging to *another* translation of the same entry must not be shown.
- Two source terms of an entry counted by the same query (*casa rural*, *casas rurales*): one group, not two.
- A row without a concept (negative id), or a project with no Source documents: no Lines button, no request.

---

### Task 1: Which queries count an entry's source terms

**Files:**
- Modify: `src/corpora/translations.py` (next to `entry`), `src/corpora/main.py` (next to `translations_entry`)
- Test: `tests/test_translations.py`

**Interfaces:**
- Produces: `translations.source_queries(conn, project, concept_id: int) -> list[dict]`, each `{"term": str, "query": str, "hits": int}`, in the concept's term order, only terms with hits, one per distinct `query`.
- Produces: `GET /api/projects/{project_id}/translations/{concept_id}/source-queries` → `{"queries": [...]}`; 404 as `translations_entry`.

- [ ] **Step 1: Failing test**

```python
def source_queries(client, project_id, concept_id):
    r = client.get(f"/api/projects/{project_id}/translations/{concept_id}/source-queries")
    assert r.status_code == 200, r.text
    return r.json()["queries"]


def test_source_queries_are_those_that_count_each_term_found(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "hamacas")["concept_id"]      # found under its base form
    term(client, p["id"], "hamaca", tgt_term="amaca", concept_id=concept)   # same query: one group
    term(client, p["id"], "candil", concept_id=concept)           # not in the texts

    assert source_queries(client, p["id"], concept) == [{"term": "hamacas", "query": "hamaca", "hits": 3}]


def test_source_queries_of_a_missing_entry(client):
    p = make_project(client)
    assert client.get(f"/api/projects/{p['id']}/translations/999/source-queries").status_code == 404
```

- [ ] **Step 2:** `uv run pytest tests/test_translations.py -k source_queries` → FAIL (404 / no route).
- [ ] **Step 3:** Implement with `_members`, `_header` and `_source_search`, deduplicating by query; add the route inside `_bench()`.
- [ ] **Step 4:** Same command → PASS; `mise run lint` and `uv run mypy` clean.
- [ ] **Step 5:** Commit `API: the queries that count an entry's source terms`.

### Task 2: Source lines under each entry

**Files:**
- Create: `frontend/src/lib/ui/UseLines.svelte`
- Modify: `frontend/src/lib/ui/TranslationLines.svelte`, `frontend/src/lib/ui/TranslationView.svelte`, `frontend/src/lib/translations.svelte.ts`, `frontend/src/lib/locales/en.ts`
- Test: `frontend/tests/TranslationView.test.ts`

**Interfaces:**
- Consumes: the Task 1 endpoint.
- Produces: `sourceQueries(project: number, concept: number): Promise<{ term: string; query: string; hits: number }[]>`; rename the parameter of `candidateLines(corpus: number, query: string)`.
- `TranslationLines` props: add `side?: Side` (default `'target'`); `row` becomes `Pick<CompareRow, 'hits' | 'base_form'> | undefined`. `source` reads `project.source_corpus_id`, opens the Concordance with `side: 'source'`, and colours the link `var(--accent)`.
- `UseLines` props: `{ project: Project; concept: number }`. Asks `sourceQueries` on mount and again on `CORPUS_CHANGED`, ignoring answers after destroy or a newer request; errors go to `messages.say(…, 'err')`. One `TranslationLines side="source"` per query (`term`, `row={{ hits, base_form: query }}`), `inline` only when there is a single query, so several show their term as a heading.

**Behaviour in `TranslationView`:**
- Remove the third `SideBlock` (target lines).
- In each entry's first cell: a **Lines** toggle like the one in `ConceptTranslations` (`tr.linesButton`, `aria-expanded`, `aria-label={t('tr.lines', { term: source })}`) when `concept.id > 0 && concept.hits > 0`; when `concept.hits === 0`, the text `tr.notInTexts` = `Not found in the texts to translate`.
- Open entries render `UseLines` in a following row spanning the three columns.
- The first entry with hits opens by itself once per translation shown (hits may arrive after the panel does); afterwards only the user opens and closes. Opening another translation starts afresh.

- [ ] **Step 1: Failing tests.** In the test's `fetch` stub: a `let inTexts: Record<number, number> = { 11: 3, 12: 2 }` (reset in `beforeEach`) feeds worklist `items` as `{ concept_id, source_hits, source_docs: 1 }`; `/api/projects/7/translations/{id}/source-queries` answers concept 11 with `seguro` and 12 with `protección` (hits from `inTexts`); `/api/corpora/1/concordance` answers one line whose `node` is the `q` parameter (record `q` in `calls`). Then:

```ts
const toggle = (term: string) => screen.getByRole('button', { name: `Lines of “${term}”` });
const sourceGroup = () => screen.getAllByRole('group', { name: /^Source · / })[0];

it('opens the lines of the first entry found, and the others on demand', async () => {
  await mountView();
  await openPanel();
  await waitFor(() => expect(within(sourceGroup()).getByText('seguro', { selector: 'mark' })).toBeInTheDocument());
  expect(toggle('seguro')).toHaveAttribute('aria-expanded', 'true');
  expect(toggle('protección')).toHaveAttribute('aria-expanded', 'false');
  await fireEvent.click(toggle('seguro'));
  expect(within(sourceGroup()).queryByText('seguro', { selector: 'mark' })).not.toBeInTheDocument();
  await fireEvent.click(toggle('protección'));
  await waitFor(() => expect(within(sourceGroup()).getByText('protección', { selector: 'mark' })).toBeInTheDocument());
});

it('offers no lines for an entry not in the texts, and asks nothing for it', async () => {
  inTexts = { 12: 2 };
  await mountView();
  await openPanel();
  await waitFor(() => expect(toggle('protección')).toHaveAttribute('aria-expanded', 'true'));
  expect(screen.queryByRole('button', { name: 'Lines of “seguro”' })).not.toBeInTheDocument();
  expect(sourceGroup()).toHaveTextContent('Not found in the texts to translate');
  expect(calls.some((c) => c.path === '/api/projects/7/translations/11/source-queries')).toBe(false);
});

it('asks for the source lines again when the documents change', async () => {
  await mountView();
  await openPanel();
  const asked = () => calls.filter((c) => c.path === '/api/projects/7/translations/11/source-queries').length;
  await waitFor(() => expect(asked()).toBe(1));
  window.dispatchEvent(new CustomEvent(CORPUS_CHANGED, { detail: { id: 1, from: 1 } }));
  await waitFor(() => expect(asked()).toBe(2));
});
```

Update the two tests that describe the old layout: the sides are now `['target', 'source']` with one `Target · Italian` group, and the KWIC assertion (`disponibile`) goes (Task 3 replaces it).

- [ ] **Step 2:** `mise run ui:test` → the new tests FAIL.
- [ ] **Step 3:** Implement as above.
- [ ] **Step 4:** `mise run ui:test`, `npm run check`, `npm run lint` → PASS (`ConceptTranslations` unchanged).
- [ ] **Step 5:** Commit `Translation panel: each entry opens its own source lines`.

### Task 3: The example under the translation, and the docs

**Files:**
- Create: `frontend/src/lib/ui/TranslationExample.svelte`
- Modify: `frontend/src/lib/ui/TranslationView.svelte` (in the target `header`, after the hits note), `frontend/src/lib/translations.svelte.ts`, `docs/termbase.md`
- Test: `frontend/tests/TranslationView.test.ts`

**Interfaces:**
- Produces: `targetExample(corpus: number, query: string): Promise<string>`: `GET /api/corpora/{corpus}/examples?q=&unit=lemma&limit=1`, the first `sentence` or `''`.
- `TranslationExample` props: `{ project: Project; row: TranslationRow; measure: CompareRow | undefined }`. Shows the `tgt_context` of the first of `row.uses.flatMap((u) => u.concept.rows)` whose `tgt_term.toLowerCase() === row.key` and has one; else, once `measure.hits > 0`, `targetExample(project.target_corpus_id, measure.base_form)`; else nothing. Same paragraph style as `.example` in `ConceptPanel`. It asks again on `CORPUS_CHANGED`, ignores stale answers, and lives inside the panel's `{#key open.key}`.

- [ ] **Step 1: Failing tests.** The stub answers `/api/corpora/2/examples` with `[{ sentence: 'La protezione è disponibile.', doc: 'a.txt', doc_id: 1 }]`.

```ts
it('shows one example sentence from the target documents', async () => {
  await mountView();
  await openPanel();
  await waitFor(() => expect(screen.getByText('La protezione è disponibile.')).toBeInTheDocument());
});

it('prefers the stored example of this translation, and no other', async () => {
  rows = rows.map((r) => (r.id === 3 ? { ...r, tgt_context: 'Esempio salvato.' }
    : r.id === 5 ? { ...r, tgt_context: 'Di un’altra traduzione.' } : r));
  await mountView();
  await openPanel();
  expect(screen.getByText('Esempio salvato.')).toBeInTheDocument();
  expect(screen.queryByText('Di un’altra traduzione.')).not.toBeInTheDocument();
  expect(calls.some((c) => c.path === '/api/corpora/2/examples')).toBe(false);
});

it('shows no example for a translation not found', async () => {
  await mountView();
  await openPanel('assicurazione');
  await waitFor(() => expect(screen.getByText('Not found in the target documents')).toBeInTheDocument());
  expect(calls.some((c) => c.path === '/api/corpora/2/examples')).toBe(false);
});
```

- [ ] **Step 2:** `mise run ui:test` → FAIL.
- [ ] **Step 3:** Implement as above.
- [ ] **Step 4:** `mise run ui:test`, `npm run check`, `npm run lint` → PASS.
- [ ] **Step 5:** In `docs/termbase.md`, rewrite the panel sentences of the **By translation** paragraph to the new layout. Then run `mise run ui:build`, open the panel in the app and check it against the spec's sketch.
- [ ] **Step 6:** Commit `Translation panel: one target example under the translation`.
