# Terms & translations Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the *Entries* and *Translations* screens with one page where terms and translations are many-to-many, saved as you go.

**Architecture:** Storage does not change: `terms` rows stay (source term, translation) pairs grouped by `concept_id`; no migration. The server gains concept operations (set status, join, separate, restore) and reads translations per concept. The page groups the rows of `GET /api/terms` in the browser, and takes source hits from the existing worklist endpoint.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, pytest; Svelte 5 (runes), TypeScript, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-10-termbase-page-design.md`. Mockup (git-ignored): `.superpowers/brainstorm/55761-1796919080/content/all-decisions.html`.

## Global Constraints

- No queue, wizard or Save button on the page; every action saves at once.
- No language pair on rows or panels.
- Never join two terms without the user asking.
- Suggestions come only from *Target terms*.
- Status order, strongest first: `approved, forbidden, admitted, superseded, candidate`.
- Settled = the concept has an `approved` translation. At most 10 translations per concept when adding; no duplicates (any case).
- Nothing users can do today is lost: filters, bulk actions, import, export, concordance lines, evidence.
- Status never shown by colour alone; keyboard operable; colours only from `frontend/src/lib/styles/tokens.css`.
- Every new interface string in `en.ts`, `es.ts` and `it.ts` (a unit test enforces it). Delete strings that lose their last use.
- Existing import/export formats and the database schema do not change.
- Checks: `mise run test`, `mise run lint`, `uv run mypy`, `mise run ui:test`, `mise run ui:lint`, `mise run ui:e2e`.

## Review Focus

1. Undo a join after another term was created: the new term must not be swallowed (Task 3).
2. Imported data where synonyms give one translation two statuses: strongest shows, an approved one is never flagged forbidden (Tasks 1, 4).
3. A link to a concept that no longer exists (joined away, deleted): list shows, panel closed, no error (Task 5).
4. Switching project while the panel is open: panel closes, a late answer for the old project is ignored (Task 5).
5. A termbase with thousands of concepts: the list renders in pages and stays usable (Tasks 5, 8).

## File Structure

| File | Responsibility |
|---|---|
| `src/corpora/termhits.py` | Translations of a hit come from the whole concept |
| `src/corpora/translations.py` | Concept operations: hits, status, join, separate, restore |
| `src/corpora/main.py` | Their routes |
| `frontend/src/lib/concepts.ts` (new) | Pure model: group, pivot, filter, sort |
| `frontend/src/lib/translations.svelte.ts` | API client |
| `frontend/src/screens/Termbase.svelte` | Page: loading, top bar, layout, route, notices |
| `frontend/src/lib/ui/ConceptList.svelte` (new) | Rows by source term, ticking, bulk bar |
| `frontend/src/lib/ui/ConceptPanel.svelte` (new) | One concept: translations, evidence, lines, suggestions |
| `frontend/src/lib/ui/SynonymBar.svelte` (new) | Synonym chips and the add box |
| `frontend/src/lib/ui/TranslationView.svelte` (new) | *By translation*: list and its panel |

---

### Task 1: Matches and exports follow the concept

**Files:** Modify `src/corpora/termhits.py` (`_index`), `src/corpora/termbase.py`, `src/corpora/main.py` (`export_terms`); Test `tests/test_termhits.py`, `tests/test_concepts.py`.

**Interfaces:** `find`, `check`, `mark_kwic` give `translations` / `forbidden` of the concept. New `termbase.concept_rows(rows: list[dict]) -> list[dict]`: one row per (distinct source term × distinct translation) of each concept; a stored pair is returned as it is, a missing one takes the source term's fields from a row of that term and `tgt_term`, `status`, `tgt_*` from a row of that translation. A concept with no translation keeps its empty rows; empty rows are otherwise dropped. `export_terms` loads **all** statuses, expands, then filters by status, so a synonym without its own pair is exported.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_synonym_shows_the_translations_of_its_concept(client):
    cid = make_corpus(client, "es", "syn")
    concept = term(client, cid, src_term="vivienda", tgt_term="abitazione")["concept_id"]
    term(client, cid, src_term="domicilio", tgt_term="", status="candidate", concept_id=concept)
    [mark] = check(client, cid, "El domicilio está cerrado.")["lines"][0]["marks"]
    assert mark["translations"] == ["abitazione"]


def test_approved_beats_forbidden_for_one_translation_of_a_concept(client):
    cid = make_corpus(client, "es", "clash")
    concept = term(client, cid, src_term="vivienda", tgt_term="alloggio")["concept_id"]
    term(client, cid, src_term="domicilio", tgt_term="Alloggio", status="forbidden", concept_id=concept)
    [mark] = check(client, cid, "El domicilio está cerrado.")["lines"][0]["marks"]
    assert mark["translations"] == ["alloggio"] and mark["forbidden"] == []
```

And in `tests/test_concepts.py`:

```python
def test_export_gives_every_synonym_the_concepts_translations(client):
    p = make_project(client)
    base = {"project_id": p["id"], "src_term": "vivienda", "tgt_term": "abitazione", "status": "approved"}
    concept = client.post("/api/terms", json=base).json()["concept_id"]
    client.post("/api/terms", json={"project_id": p["id"], "src_term": "domicilio", "concept_id": concept})
    text = client.get("/api/terms/export", params={"format": "csv", "project": p["id"]}).text
    assert "domicilio" in text and text.count("abitazione") == 2
```

- [ ] **Step 2:** `uv run pytest tests/test_termhits.py tests/test_concepts.py -q` → the new tests FAIL.
- [ ] **Step 3:** In `_index`, select `concept_id` (it joins the cache fingerprint by being selected) and key `approved` / `forbidden` by `(src_lang, tgt_lang, concept_id or src_term.lower())`; drop from `forbidden` any translation also approved (any case). Add `concept_rows` and use it in `export_terms`.
- [ ] **Step 4:** `uv run pytest tests/test_termhits.py tests/test_concepts.py tests/test_validation.py tests/test_tbx_schema.py tests/test_termimport.py -q` → PASS.
- [ ] **Step 5:** Commit `feat(termbase): term matches show the whole concept's translations`.

---

### Task 2: Server saves each action at once

**Files:** Modify `src/corpora/translations.py`, `src/corpora/main.py`; Test `tests/test_translations.py`.

**Interfaces (Produces):**
- `STATUS_ORDER = ("approved", "forbidden", "admitted", "superseded", "candidate")`
- `concept_source_hits(conn, project, terms: list[str]) -> tuple[int, int]`: hits and documents of all the terms, each position counted once.
- `set_status(conn, project, concept_id: int, term_id: int, status: str) -> list[dict]`: sets `status` on every row of the concept with that row's translation (any case), stores evidence and target example on them, returns `candidates(...)`. 404 unknown row, 400 bad status.
- `PATCH /api/projects/{pid}/translations/{concept_id}/candidates/{term_id}` body `{"status": str}` → `{"candidates": [...]}`.
- `POST .../candidates` also stores evidence and example for the added row.
- `PATCH /api/terms/{id}` with `status` applies it to the concept's other rows with the same translation (not when the translation is empty).
- `progress(...)` → `{"settled", "total", "used": list[str]}`, `used` = distinct non-empty translations, lower-case, sorted.

`save` and its route stay until Task 9.

- [ ] **Step 1: Write the failing tests**

```python
def set_status(client, project_id, concept_id, term_id, status):
    return client.patch(f"/api/projects/{project_id}/translations/{concept_id}/candidates/{term_id}",
                        json={"status": status})


def test_adding_a_candidate_stores_its_evidence(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón")["concept_id"]
    added = add_candidate(client, p["id"], concept, "moschettone").json()
    assert added["evidence"]["hits"] == 4 and "moschettone" in added["tgt_context"].lower()


def test_set_status_applies_to_every_synonym_row_of_that_translation(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón", tgt_term="moschettone")["concept_id"]
    term(client, p["id"], "mosqueta", tgt_term="Moschettone", concept_id=concept)
    first = bench(client, p["id"], concept)["candidates"][0]["id"]

    r = set_status(client, p["id"], concept, first, "approved")

    assert r.status_code == 200, r.text
    assert [c["status"] for c in r.json()["candidates"]] == ["approved", "approved"]
    assert r.json()["candidates"][1]["evidence"]["hits"] == 4
    assert set_status(client, p["id"], concept, first, "nope").status_code == 400
    assert set_status(client, p["id"], concept, 999999, "approved").status_code == 404


def test_source_hits_add_up_the_synonyms(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "hamaca")["concept_id"]
    term(client, p["id"], "reunión", concept_id=concept)
    assert worklist(client, p["id"])["items"][0]["source_hits"] == 4
    assert bench(client, p["id"], concept)["entry"]["source_hits"] == 4
```

Also: a test that `PATCH /api/terms/{id}` `{"status": "forbidden"}` changes the synonym row with the same translation, and change the assertion of `test_progress_counts_like_the_worklist_without_searching` to `{"settled": 1, "total": 2, "used": ["sosta"]}`.

- [ ] **Step 2:** `uv run pytest tests/test_translations.py -q` → new tests FAIL.
- [ ] **Step 3:** Implement. Factor the measure-and-store loop of `save` into `_store(conn, project, rows, statuses)` and use it from `save`, `set_status` and `add_candidate`.
- [ ] **Step 4:** `uv run pytest tests/test_translations.py tests/test_termbase.py -q` → PASS.
- [ ] **Step 5:** Commit `feat(termbase): save translation status and evidence per action`.

---

### Task 3: Join, separate and undo synonyms

**Files:** Modify `src/corpora/translations.py`, `src/corpora/main.py`; Create `tests/test_synonyms.py`.

**Interfaces (Produces):** all under `/api/projects/{pid}/translations`.

| Route | Body | Answer |
|---|---|---|
| `POST /{concept_id}/join` | `{"concept_ids": [int]}` | `JoinResult` |
| `POST /{concept_id}/synonyms` | `{"src_term": str}` | `JoinResult` |
| `POST /{concept_id}/separate` | `{"src_term": str}` | `{"concept_id": int}` (the new one) |
| `POST /restore` | `{"rows": [{"id", "concept_id", "status"}]}` | 204 |

`JoinResult = {"concept_id": int, "added_id": int | None, "undo": [{"id", "concept_id", "status"}], "clashes": [{"translation": str, "status": str}]}`

- `join`: rows of the other concepts take `concept_id`; where one translation (any case) now has several statuses, all take the strongest by `STATUS_ORDER` and it is listed in `clashes`. `undo` holds the previous values of every row changed.
- `synonyms`: if live rows with the same lemmas exist elsewhere (`termbase.lemma_matches`), join their concepts; else insert an empty `candidate` row in this concept (`added_id`). Already in this concept → 409 code `synonym_exists`.
- `separate`: rows whose source term has the same lemmas as `src_term` get a new concept id. If that is every row of the concept → 409 code `one_term`.
- `restore`: only rows of this project (else 400). If an old concept id is now used by rows outside the request, those rows being restored get one fresh id together.
- Unknown concept or one of another project → 404.

- [ ] **Step 1: Write the failing tests** (reuse `term`, `rows_of` from `tests.test_translations`)

```python
def post(client, project_id, path, **body):
    return client.post(f"/api/projects/{project_id}/translations/{path}", json=body)


def concepts(client, project_id) -> dict[str, int]:
    return {r["src_term"]: r["concept_id"] for r in rows_of(client, project_id)}


def test_join_pools_rows_and_keeps_the_strongest_status(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="alloggio", status="approved")["concept_id"]
    b = term(client, p["id"], "domicilio", tgt_term="Alloggio", status="forbidden")["concept_id"]
    r = post(client, p["id"], f"{a}/join", concept_ids=[b])
    assert r.status_code == 200, r.text
    assert concepts(client, p["id"]) == {"vivienda": a, "domicilio": a}
    assert {x["status"] for x in rows_of(client, p["id"])} == {"approved"}
    assert [c["status"] for c in r.json()["clashes"]] == ["approved"]

    assert post(client, p["id"], "restore", rows=r.json()["undo"]).status_code == 204
    assert concepts(client, p["id"]) == {"vivienda": a, "domicilio": b}
    assert {x["src_term"]: x["status"] for x in rows_of(client, p["id"])}["domicilio"] == "forbidden"


def test_undo_does_not_swallow_a_term_added_after_the_join(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    b = term(client, p["id"], "domicilio")["concept_id"]
    undo = post(client, p["id"], f"{a}/join", concept_ids=[b]).json()["undo"]
    assert term(client, p["id"], "ancla")["concept_id"] == b          # the freed id is reused
    assert post(client, p["id"], "restore", rows=undo).status_code == 204
    after = concepts(client, p["id"])
    assert len(set(after.values())) == 3


def test_add_synonym_joins_an_existing_term_or_creates_it(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    term(client, p["id"], "domicilio", tgt_term="domicilio")
    assert post(client, p["id"], f"{a}/synonyms", src_term="domicilios").json()["added_id"] is None
    assert post(client, p["id"], f"{a}/synonyms", src_term="morada").json()["added_id"] is not None
    assert set(concepts(client, p["id"]).values()) == {a}
    assert post(client, p["id"], f"{a}/synonyms", src_term="morada").status_code == 409


def test_separate_takes_the_terms_own_translations(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="abitazione")["concept_id"]
    term(client, p["id"], "domicilio", tgt_term="domicilio", concept_id=a)
    new = post(client, p["id"], f"{a}/separate", src_term="domicilio").json()["concept_id"]
    assert new != a and concepts(client, p["id"]) == {"vivienda": a, "domicilio": new}
    assert post(client, p["id"], f"{a}/separate", src_term="vivienda").status_code == 409
```

- [ ] **Step 2:** `uv run pytest tests/test_synonyms.py -q` → FAIL (404/405).
- [ ] **Step 3:** Implement `join`, `add_synonym`, `separate`, `restore` in `translations.py`, routes in `main.py` through `_bench()`.
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `feat(termbase): join, separate and undo synonyms`.

---

### Task 4: Browser model and API client

**Files:** Create `frontend/src/lib/concepts.ts`, `frontend/tests/concepts.test.ts`; Modify `frontend/src/lib/translations.svelte.ts`, `frontend/src/lib/types.ts`.

**Interfaces (Produces):**

```ts
// concepts.ts
export interface Translation { key: string; term: string; status: string; ids: number[]; first: Term }
export interface Concept { id: number; terms: string[]; translations: Translation[]; rows: Term[]; hits: number; docs: number; settled: boolean; updated: string }
export interface TranslationRow { key: string; term: string; uses: { concept: Concept; translation: Translation }[] }
export interface Filters { q: string; status: string; domain: string; pos: string; since: string; toSettle: boolean }
export type SortKey = 'hits' | 'term' | 'updated'
export function groupConcepts(rows: Term[], hits: Map<number, { hits: number; docs: number }>): Concept[]
export function sharedWith(concepts: Concept[]): Map<string, number[]>   // translation key -> concept ids, only if 2+
export function byTranslation(concepts: Concept[]): TranslationRow[]
export function filterConcepts(concepts: Concept[], f: Filters): Concept[]
export function sortConcepts(concepts: Concept[], key: SortKey): Concept[]
export function termDraft(row: Term): Parameters<typeof openTerm>[0]     // moved from Termbase.svelte `edit`

// translations.svelte.ts
export const setStatus: (project: number, concept: number, termId: number, status: string) => Promise<{ candidates: TranslationCandidate[] }>
export const joinConcepts: (project: number, concept: number, others: number[]) => Promise<JoinResult>
export const addSynonym: (project: number, concept: number, srcTerm: string) => Promise<JoinResult>
export const separateTerm: (project: number, concept: number, srcTerm: string) => Promise<{ concept_id: number }>
export const restoreConcepts: (project: number, rows: JoinResult['undo']) => Promise<void>
```

`JoinResult` in `types.ts`, as in Task 3. `candidateError` also words `synonym_exists` and `one_term`.

Rules: rows ordered by id; `terms` distinct any case; empty translations make no `Translation`; status = strongest by the global order; `updated` = latest row. Filters keep a concept if **any** row matches (`q` searches both languages, case-insensitive). Sort: hits descending then term; term A–Z; updated newest first.

- [ ] **Step 1: Write the failing tests**

```ts
const row = (id: number, concept_id: number, src_term: string, tgt_term: string, status = 'candidate', over: Partial<Term> = {}) =>
  ({ id, concept_id, src_term, tgt_term, status, pos: '', domain: '', updated: `2026-01-0${id}`, ...over }) as Term;
const rows = [
  row(1, 10, 'vivienda', 'abitazione', 'candidate'), row(2, 10, 'domicilio', 'Abitazione', 'approved'),
  row(3, 11, 'seguro', 'protezione'), row(4, 12, 'protección', 'protezione', 'approved'), row(5, 13, 'arnés', ''),
];
const NONE: Filters = { q: '', status: '', domain: '', pos: '', since: '', toSettle: false };

it('groups synonyms and takes the strongest status', () => {
  const [v] = groupConcepts(rows, new Map([[10, { hits: 64, docs: 3 }]]));
  expect(v.terms).toEqual(['vivienda', 'domicilio']);
  expect(v.translations).toHaveLength(1);
  expect(v.translations[0]).toMatchObject({ key: 'abitazione', status: 'approved', ids: [1, 2] });
  expect(v).toMatchObject({ hits: 64, settled: true });
});
it('finds shared translations and pivots', () => {
  const cs = groupConcepts(rows, new Map());
  expect([...sharedWith(cs)]).toEqual([['protezione', [11, 12]]]);
  expect(byTranslation(cs).find((r) => r.key === 'protezione')!.uses.map((u) => u.concept.id)).toEqual([11, 12]);
  expect(byTranslation(cs).map((r) => r.key)).not.toContain('');
});
it('filters by any row and keeps the whole concept', () => {
  const cs = groupConcepts(rows, new Map());
  expect(filterConcepts(cs, { ...NONE, q: 'domic' }).map((c) => c.id)).toEqual([10]);
  expect(filterConcepts(cs, { ...NONE, toSettle: true }).map((c) => c.id)).toEqual([11, 13]);
  expect(sortConcepts(cs, 'term')[0].terms[0]).toBe('arnés');
});
```

- [ ] **Step 2:** `cd frontend && npx vitest run tests/concepts.test.ts` → FAIL (module missing).
- [ ] **Step 3:** Implement both files.
- [ ] **Step 4:** Same command → PASS; `mise run ui:lint` clean.
- [ ] **Step 5:** Commit `feat(ui): concept model and API client`.

---

### Task 5: The page and its list by source term

**Files:** Rewrite `frontend/src/screens/Termbase.svelte`; Create `frontend/src/lib/ui/ConceptList.svelte`, `ConceptPanel.svelte` (header and Close only here); Rewrite `frontend/tests/Termbase.test.ts`; locales.

**Interfaces:**
- Consumes: Task 4.
- Data: `GET /api/terms?project=P&limit=20000` and `loadWorklist(P, 'all')` (hits). Filtering and sorting in the browser.
- Route `termbase` params: `concept`, `view` (`translation`, else by source), `open=1` (to settle), `q`, `status`, `domain`, `pos`, `since`, `sort`.
- Produces: `ConceptList { concepts: Concept[]; shared: Map<string, number[]>; all: Concept[]; openId: number | null; checked: SvelteSet<number>; onopen(id: number): void; onchanged(): void; onjoined(r: JoinResult): void }` (`onjoined` is used from Task 7);
  `ConceptPanel { project: Project; concept: Concept; all: Concept[]; shared: Map<string, number[]>; onchanged(): Promise<void>; onopen(id: number): void; onclose(): void; onjoined(r: JoinResult): void }` (`Project` = what `projectOf` returns).

Behaviour:
- Panel closed: list takes the full width. Open: list left (about 42%), panel right. `viewport.stacked`: one or the other, with Back. ✕ and Esc close (Esc ignored while a dialog is open or when a child handled it).
- Row: checkbox, terms stacked (each opens the panel), chips (approved `✓ `, forbidden struck through plus visually hidden status text), `⇄ <translation> also: <other first term>` under shared ones, source hits. No translation: *no translation yet*.
- Top bar: *All / To settle (n)*, search, status, domain, part of speech, modified since, sort (hits, term, last change), *n of m settled*, *+ Term*, *Import*, export links and *include candidates* as today.
- 200 rows rendered, then *Show more*.
- Bulk bar on ticked rows: *Status*, *Domain*, *Delete*. Status sends the ids of rows **with** a translation (all ids for `candidate`) to `PATCH /api/terms`; a ticked concept with none blocks other statuses with a message. If ids affected outnumber ticked concepts, confirm first. Domain and delete send all ids.
- Panel header: terms joined with ` · `, part of speech, gender, hits and texts, example, *Edit details* (`openTerm(termDraft(concept.rows[0]))`), *Delete* (confirm, then all ids).
- Empty termbase and filtered-empty states as today. `TERM_SAVED` and `CORPUS_CHANGED` reload.

- [ ] **Step 1: Write the failing tests** (fetch stub in the style of today's `Termbase.test.ts`, with `rows` of Task 4)

```ts
it('lists one row per concept, no language pair', async () => {
  await mount();
  expect(screen.getAllByRole('row').slice(1)).toHaveLength(4);
  expect(screen.getByRole('row', { name: /vivienda/ })).toHaveTextContent('domicilio');
  expect(document.body).not.toHaveTextContent('es→it');
  expect(screen.getByRole('row', { name: /seguro/ })).toHaveTextContent('also: protección');
});
it('opens and closes the panel', async () => {
  await mount();
  await fireEvent.click(screen.getByRole('button', { name: 'seguro' }));
  expect(screen.getByRole('heading', { level: 2, name: 'seguro' })).toBeVisible();
  await fireEvent.keyDown(window, { key: 'Escape' });
  expect(screen.queryByRole('heading', { level: 2 })).toBeNull();
});
it('ignores a link to a concept that is gone', async () => {
  go('termbase', { concept: '999' });
  await mount();
  expect(screen.queryByRole('heading', { level: 2 })).toBeNull();
  expect(messages.current?.kind).not.toBe('err');
});
```

Plus, in the same file: switching `corpusStore.currentId` to a corpus of another project closes the panel and a delayed answer of the old project does not repopulate the list; 250 concepts render 200 rows and *Show more* shows the rest; bulk `approved` over two concepts with three translated rows asks first and then sends exactly those ids; bulk `approved` including `arnés` sends nothing.

- [ ] **Step 2:** `npx vitest run tests/Termbase.test.ts` → FAIL.
- [ ] **Step 3:** Implement. A semantic `<table>`, not `DataTable` (rows vary in height).
- [ ] **Step 4:** Same command → PASS; `mise run ui:lint` clean.
- [ ] **Step 5:** Commit `feat(ui): one row per concept with a closable panel`.

---

### Task 6: The concept panel

**Files:** Modify `frontend/src/lib/ui/ConceptPanel.svelte`, `frontend/src/lib/candidates.svelte.ts`; Create `frontend/tests/ConceptPanel.test.ts`; locales.

**Interfaces (Produces):**
- `targetWords(project: number, lang: string): Candidate[]` in `candidates.svelte.ts` (reactive, any current side).
- `suggestions(words: Candidate[], concept: Concept, all: Concept[]): { item: string; usedFor: string }[]` in `concepts.ts`: words not already a translation of `concept` (any case); `usedFor` = first term of another concept using it, else `''`; unused first, then by `freq` descending.

Behaviour (move the measuring, lines and styles from `Translations.svelte`):
- Table: translation, hits · /M, docs, share, domain, *Also translates* (links calling `onopen`), status select, edit (`openTerm(termDraft(t.first))`), ×. Measured with `compare`, first 10.
- Status select → `setStatus(project, concept, t.ids[0], status)`, then `onchanged()`.
- × → `removeCandidate` for every id, then `onchanged()`.
- Click a translation → its first 20 lines and *All lines (N) in the Concordance* (Target side).
- Add box (Enter) → `addCandidate`; refusals via `candidateError`.
- Suggestions as buttons (*used for X* label) → `addCandidate`. None: *No suggestions yet. Save words with "→ Terms" on the Target side and they appear here.* with a link to Target word list (`frequency`, `side=target`).
- Opening a concept calls `setLastBenchConcept(id)`.
- No *Saved: N hits on date* line.

- [ ] **Step 1: Write the failing tests**

```ts
it('orders suggestions: unused first, by frequency; its own translations left out', () => {
  const words = [w('imbracatura', 34), w('rinvio', 29), w('protezione', 90), w('sicura', 40)];
  const cs = groupConcepts([row(3, 11, 'seguro', 'protezione'), row(6, 14, 'arnés', 'imbracatura')], new Map());
  expect(suggestions(words, cs[0], cs)).toEqual([
    { item: 'sicura', usedFor: '' }, { item: 'rinvio', usedFor: '' }, { item: 'imbracatura', usedFor: 'arnés' },
  ]);
});
it('saves a status at once, with no Save button', async () => {
  await mount(11);
  await fireEvent.change(screen.getByRole('combobox', { name: 'Status of protezione' }), { target: { value: 'approved' } });
  await waitFor(() => expect(calls).toContainEqual(expect.objectContaining({
    method: 'PATCH', path: '/api/projects/7/translations/11/candidates/3', body: { status: 'approved' } })));
  expect(screen.queryByRole('button', { name: /save|skip/i })).toBeNull();
});
```

(`w(item, freq)` builds a `Candidate`; the stub follows `Translations.test.ts`.) Plus: clicking a suggestion POSTs `{ candidate: 'sicura' }`; empty basket shows the hint and link.

- [ ] **Step 2:** `npx vitest run tests/ConceptPanel.test.ts` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** PASS; `mise run ui:lint` clean.
- [ ] **Step 5:** Commit `feat(ui): decide translations in the concept panel`.

---

### Task 7: Synonyms in the interface

**Files:** Create `frontend/src/lib/ui/SynonymBar.svelte`, `frontend/tests/SynonymBar.test.ts`; Modify `ConceptPanel.svelte`, `ConceptList.svelte`, `Termbase.svelte`; locales.

**Interfaces:** Consumes Task 4 client. `SynonymBar { project: number; concept: Concept; all: Concept[]; onchanged(): Promise<void>; onjoined(r: JoinResult): void }`.

Behaviour:
- Chips of the concept's terms with × (`separateTerm`) when there are 2+.
- *+ Add synonym* opens a combobox over other concepts' terms (picking → `joinConcepts`) plus *Add "x" as a new term* (→ `addSynonym`). Enter picks, Esc closes the box only.
- Bulk bar: *Mark as synonyms* with 2+ ticked → `joinConcepts(first ticked in list order, rest)`.
- *Same meaning?* beside each *Also translates* link → `joinConcepts(open concept, [other])`.
- `Termbase` shows a notice after any join: *Joined as synonyms* [**Undo**] (→ `restoreConcepts`, then reload), naming each clash: *abitazione is now approved*. It goes when dismissed or on the next join. The joined concept stays open.

- [ ] **Step 1: Write the failing tests**

```ts
it('joins an existing term picked from the box', async () => {
  await mountBar(10);
  await fireEvent.click(screen.getByRole('button', { name: '+ Add synonym' }));
  await fireEvent.input(screen.getByRole('combobox', { name: 'Synonym' }), { target: { value: 'seg' } });
  await fireEvent.click(screen.getByRole('option', { name: /seguro/ }));
  await waitFor(() => expect(calls.at(-1)).toMatchObject({
    path: '/api/projects/7/translations/10/join', body: { concept_ids: [11] } }));
});
```

Plus: *Add "morada" as a new term* POSTs `{ src_term: 'morada' }`; × on `domicilio` POSTs `separate`; a one-term concept has no ×; in `Termbase.test.ts`, *Undo* in the notice POSTs `restore` with the `undo` rows of the join answer.

- [ ] **Step 2:** `npx vitest run tests/SynonymBar.test.ts tests/Termbase.test.ts` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** PASS; lint clean.
- [ ] **Step 5:** Commit `feat(ui): join and separate synonyms`.

---

### Task 8: By translation

**Files:** Create `frontend/src/lib/ui/TranslationView.svelte`, `frontend/tests/TranslationView.test.ts`; Modify `Termbase.svelte`, `translations.svelte.ts`; locales.

**Interfaces (Produces):** `targetHits(project: number, terms: string[], onrows: (rows: CompareRow[]) => void): Promise<void>` — `compare` in batches of 10, one after another.

Behaviour:
- Top-bar switch *By source term / By translation* (route `view`).
- Rows (A–Z): translation, a chip per concept (first term, status marked as in the list), hits in the target texts (`…` until known). Only rendered rows are measured; 200 then *Show more*.
- Same filters; concepts without translation never appear; no checkboxes.
- Panel: translation, hits and docs, table of concepts (name opens it in *By source term*; status → `setStatus`; × → `removeCandidate`; *Same meaning?* joins into the first listed), and the concordance lines. Close and Esc as before.

- [ ] **Step 1: Write the failing tests**

```ts
it('measures in batches of ten', async () => {
  await targetHits(7, Array.from({ length: 23 }, (_, i) => `t${i}`), () => {});
  expect(calls.filter((c) => c.path === '/api/projects/7/compare').map((c) => c.body.candidates.length)).toEqual([10, 10, 3]);
});
it('shows each translation once with the terms it serves', async () => {
  await mountView();
  const r = screen.getByRole('row', { name: /protezione/ });
  expect(r).toHaveTextContent('seguro');
  expect(r).toHaveTextContent('protección');
  await fireEvent.click(within(r).getByRole('button', { name: 'protezione' }));
  await fireEvent.click(screen.getByRole('button', { name: 'seguro' }));
  expect(route.params).toMatchObject({ concept: '11' });
  expect(route.params.view).toBeUndefined();
});
```

- [ ] **Step 2:** `npx vitest run tests/TranslationView.test.ts` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** PASS; lint clean.
- [ ] **Step 5:** Commit `feat(ui): list the termbase by translation`.

---

### Task 9: One place in the app

**Files:** Delete `frontend/src/screens/Translations.svelte`, `frontend/tests/Translations.test.ts`. Modify `lib/routes.ts`, `router.svelte.ts`, `nav.ts`, `ui/StepTree.svelte`, `ui/PageHeader.svelte`, `App.svelte`, `candidateFor.svelte.ts`, `term.svelte.ts`, `screens/Validate.svelte`, `translations.svelte.ts` (drop `saveEntry`), `translations.py` (drop `save`, `_next`), `main.py` (drop the save route), locales, their tests, and `frontend/e2e/*.spec.ts` and `helpers.ts`.

Rules:
- `translations` leaves `ScreenId`; `#/translations?concept=N` parses to `termbase` with `concept=N` (`BY_PATH`).
- Tree, *Termbase* group: one area `entries` labelled *Terms & translations* (es *Términos y traducciones*, it *Termini e traduzioni*), with the settled count the *Translations* link had.
- *Translate now*, the *Candidate for…* message (relabel *Open the term*) and Validate's links → `hrefFor('termbase', { concept })`.

- [ ] **Step 1: Write the failing tests**

```ts
it('sends the old translations address to the termbase', () => {
  expect(parse('#/translations?concept=12')).toEqual({ screen: 'termbase', params: { concept: '12' } });
});
```

In `StepTree.test.ts`: the *Termbase* group has exactly one link, named `Terms & translations 1/2` for a progress of 1 of 2. Rewrite `e2e/translations.spec.ts` as: add `hamaca`; open the page; open `hamaca`; add `portaledge` and `tenda pensile`; approve one, forbid the other; header reads *1 of 1 settled* with no Save pressed; close the panel; the row shows `✓ portaledge`. Convert today's save tests in `tests/test_translations.py` to `set_status` or delete those about `next`.

- [ ] **Step 2:** `npx vitest run` → new tests FAIL.
- [ ] **Step 3:** Implement; then `grep -rn "translations'" frontend/src` shows only API paths and the alias.
- [ ] **Step 4:** `mise run test && mise run ui:test && mise run ui:lint && mise run ui:e2e` → all PASS.
- [ ] **Step 5:** Commit `feat(ui)!: one Terms & translations page replaces Entries and Translations`.

---

### Task 10: Target terms keep used words

**Files:** Modify `frontend/src/screens/Candidates.svelte`, `ui/StepTree.svelte`, `progress.svelte.ts`, `candidates.svelte.ts`; tests `candidates.test.ts`, `StepTree.test.ts`; locales.

**Interfaces:** Consumes `progress.used` (Task 2). `progressStore.used: string[]`. `waitingCount(project: number, lang: string, used: string[]): number` counts words not in `used` (`normTerm`).

Behaviour: adding a word as a translation no longer removes it (delete `onAdded`'s removal). New column *Used for* (first terms, from `GET /api/terms`, each linking to its concept). *Accept* relabelled *Use for…*; *Remove* stays. The list refreshes on `CANDIDATE_ADDED` and `TERM_SAVED`.

- [ ] **Step 1: Write the failing tests**

```ts
it('counts only unused words', () => {
  sendToCandidates([cand('imbracatura'), cand('rinvio')]);
  expect(waitingCount(7, 'it', ['imbracatura'])).toBe(1);
});
```

Plus, rendering `Candidates`: after a `candidate-added` event for `imbracatura` the row is still there and its *Used for* cell links to `arnés`.

- [ ] **Step 2:** `npx vitest run tests/candidates.test.ts` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `mise run ui:test && mise run ui:lint` → PASS.
- [ ] **Step 5:** Commit `feat(ui): target terms stay after use`.

---

### Task 11: Documentation and whole-feature check

**Files:** Modify `docs/termbase.md`, `docs/interface.md`, `docs/getting-started.md`, `docs/validate.md`, `docs/base-corpora.md`, `README.md`, `docs/accessibility.md` if the contrast test regenerates it.

- [ ] **Step 1:** Replace every description of *Entries* / *Translations* / *Save and next* with the page as built: synonyms (join, separate, undo), per-concept translations, suggestions, bulk status, Target terms staying.
- [ ] **Step 2:** `grep -rniE "save and next|translations bench|entries screen" docs README.md frontend/src src/corpora --include=*.md --include=*.py --include=*.ts --include=*.svelte` → no stale hits.
- [ ] **Step 3:** Run all six checks of Global Constraints → PASS.
- [ ] **Step 4:** Run the app and walk the spec's sections in the browser, wide and at phone width, light and dark.
- [ ] **Step 5:** Commit `docs: the Terms & translations page`.
