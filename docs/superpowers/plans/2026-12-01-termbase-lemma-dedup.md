# Termbase lemma dedup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Recognise a termbase source term by its lemma when adding or editing it: warn while typing, refuse same
lemma + same translation, let same lemma + other translation join the concept as a synonym.

**Architecture:** A source term's *lemma key* (lower-cased lemmas joined by spaces) comes from the existing per-term
lemma cache in `termhits.py` (already cleared by `lemmafix`). `termbase.py` gains the lemma lookup, the duplicate
check and lemma-based concept grouping; `main.py` exposes a lookup endpoint and enforces the check on create/edit;
`termimport.py` uses the same keys. The Svelte term dialog calls the lookup (debounced) and shows a notice.

**Tech Stack:** Python 3.14, FastAPI, SQLite, spaCy; Svelte 5 + TypeScript front end.

**Spec:** `docs/superpowers/specs/2026-12-01-termbase-lemma-dedup-design.md`

## Global Constraints

- No schema change; the unique index `idx_terms_unique` stays as the exact guard.
- Never rewrite what the user typed; phrases are compared by lemma sequence, never stored lemmatised.
- Translations compare case-insensitively and exactly (Python `str.lower()`), not by lemma.
- Only live rows (`deleted_at IS NULL`) of the same project and language pair count.
- 409 refusals use the existing message `"This term and translation are already in the termbase"`.
- UI copy goes in all three locales: `frontend/src/lib/locales/{en,es,it}.ts`.
- Run backend tests with `uv run pytest`; lint with `uv run ruff check .`; front end with
  `npm run check && npm run lint` in `frontend/`.

## Review Focus

1. Editing an entry without touching its source term must not be refused as a duplicate of itself (`exclude_id`).
2. A case-only difference ("Pared" vs "pared") is the same term, both in the lookup and in the 409.
3. Same lemma and both translations empty (two untranslated candidates "pared"/"paredes") is a duplicate → 409.
4. A trashed entry with the same lemma is not a match and does not block (trash keeps its own twin rule).
5. Import of a file whose rows share a lemma ("pared"→muro, "paredes"→muro) keeps only the first; with different
   translations both are added and land in one concept.

---

### Task 1: Lemma keys and lemma-aware termbase helpers

**Files:**
- Modify: `src/corpora/termhits.py` (add public `lemma_keys` next to `_lemmatise`)
- Modify: `src/corpora/termbase.py` (new helpers; `assign_concept` groups by lemma key)
- Test: `tests/test_termbase.py` (new section `# ---- lemma matching`), `tests/test_concepts.py`

**Interfaces:**
- Produces:
  - `termhits.lemma_keys(texts: list[str], lang: str) -> dict[str, tuple[str, str]]` — maps each input text (as
    given) to `(form_key, lemma_key)`: forms / lemmas of its tokens, lower-cased, space-joined. Fills the cache in
    one pipeline pass via `_lemmatise`. Empty/blank text → `("", "")`.
  - `termbase.TermConflict(TermError)` — raised for a lemma duplicate.
  - `termbase.lemma_matches(conn, project_id: int, src_lang: str, tgt_lang: str, src_term: str, *,
    exclude_id: int | None = None) -> list[dict]` — live rows whose source lemma key equals `src_term`'s, ordered
    by id; each dict has `id, src_term, tgt_term, status, concept_id`.
  - `termbase.suggested_lemma(src_term: str, lang: str) -> str | None` — for a single-token term whose lemma
    differs from its lower-cased form, the lemma; else None.
  - `termbase.check_lemma_duplicate(conn, project_id, src_lang, tgt_lang, src_term, tgt_term, *,
    exclude_id=None) -> None` — raises `TermConflict` when a match has `tgt_term.lower() == tgt_term.lower()`.
  - `termbase.concept_index(conn, project_id, src_lang, tgt_lang) -> dict[str, int]` — lemma key → concept id of
    the lowest-id live row with that key and a concept.
  - `termbase.assign_concept(..., explicit=None, *, index: dict[str, int] | None = None) -> int` — unchanged
    signature plus `index`; without `explicit`, looks the term's lemma key up in `index` (built with
    `concept_index` when None), else a new concept id (as today).

- [ ] **Step 1: Write the failing tests** (default project is es → it; use `term()` from `test_termbase.py`)

```python
def test_lemma_matches_find_other_forms(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="muro")
    with db.session() as conn:
        got = termbase.lemma_matches(conn, pid, "es", "it", "Paredes")
    assert [m["src_term"] for m in got] == ["pared"]

def test_lemma_matches_phrases_by_lemma_sequence(client):
    pid = default_project(client)
    term(client, src_term="pared maestra", tgt_term="muro portante")
    with db.session() as conn:
        assert [m["src_term"] for m in termbase.lemma_matches(conn, pid, "es", "it", "paredes maestras")] \
            == ["pared maestra"]
        assert termbase.lemma_matches(conn, pid, "es", "it", "pared") == []

def test_lemma_matches_skip_trashed_and_excluded(client):
    pid = default_project(client)
    a = term(client, src_term="pared", tgt_term="muro").json()["id"]
    with db.session() as conn:
        assert termbase.lemma_matches(conn, pid, "es", "it", "paredes", exclude_id=a) == []
    client.delete(f"/api/terms/{a}")
    with db.session() as conn:
        assert termbase.lemma_matches(conn, pid, "es", "it", "paredes") == []

def test_suggested_lemma_only_for_single_inflected_words():
    assert termbase.suggested_lemma("paredes", "es") == "pared"
    assert termbase.suggested_lemma("pared", "es") is None
    assert termbase.suggested_lemma("Pared", "es") is None
    assert termbase.suggested_lemma("paredes maestras", "es") is None

def test_check_lemma_duplicate_same_translation_any_case(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="Muro")
    with db.session() as conn:
        with pytest.raises(termbase.TermConflict):
            termbase.check_lemma_duplicate(conn, pid, "es", "it", "paredes", "muro")
        termbase.check_lemma_duplicate(conn, pid, "es", "it", "paredes", "parete")   # no raise
```

In `tests/test_concepts.py`:

```python
def test_an_inflected_form_joins_the_concept_of_its_lemma(client):
    pid = default_project(client)
    first = add(client, src_term="pared", tgt_term="muro").json()
    second = add(client, src_term="paredes", tgt_term="parete").json()
    assert second["concept_id"] == first["concept_id"]
```
(adapt to the file's `add` helper's signature.)

- [ ] **Step 2: Run** `uv run pytest tests/test_termbase.py tests/test_concepts.py -k "lemma" -v` — Expected: FAIL
  (`AttributeError: ... has no attribute 'lemma_matches'` etc.).

- [ ] **Step 3: Implement** the Produces list. `lemma_keys` reads `_LEMMAS[(lang, " ".join(text.lower().split()))]`
  after `_lemmatise`. `lemma_matches` selects the project's live rows of the pair, calls `lemma_keys` once over
  their `src_term`s plus the input, and filters in Python. `assign_concept` keeps the `explicit` branch as is.

- [ ] **Step 4: Run** `uv run pytest tests/test_termbase.py tests/test_concepts.py tests/test_termhits.py -v` —
  Expected: PASS (existing concept tests too: exact-case grouping is a special case of lemma grouping).

- [ ] **Step 5: Commit** `git commit -m "Termbase: match source terms by lemma"` (with the repo's Co-Authored-By line).

### Task 2: API — lookup endpoint and enforced check on create/edit

**Files:**
- Modify: `src/corpora/main.py` (`create_term` ~1925, `update_term` ~1988, new route before `/api/terms/{term_id}`)
- Test: `tests/test_termbase.py`

**Interfaces:**
- Consumes: Task 1's `lemma_matches`, `suggested_lemma`, `check_lemma_duplicate`, `TermConflict`.
- Produces: `GET /api/terms/lemma-matches?project_id=<int>&src_term=<str>&exclude_id=<int?>` →
  `{"lemma": str | null, "matches": [{id, src_term, tgt_term, status, concept_id}]}`; blank `src_term` →
  `{"lemma": null, "matches": []}`; unknown project → 404 (use `_project`). `src_term` max length 200.

- [ ] **Step 1: Write the failing tests**

```python
def test_lemma_lookup_reports_matches_and_the_lemma(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="muro")
    r = client.get("/api/terms/lemma-matches", params={"project_id": pid, "src_term": "paredes"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["lemma"] == "pared"
    assert [(m["src_term"], m["tgt_term"]) for m in body["matches"]] == [("pared", "muro")]

def test_same_lemma_same_translation_is_refused(client):
    term(client, src_term="pared", tgt_term="muro")
    r = term(client, src_term="paredes", tgt_term="MURO")
    assert r.status_code == 409 and r.json()["detail"] == "This term and translation are already in the termbase"

def test_same_lemma_other_translation_is_a_synonym(client):
    a = term(client, src_term="pared", tgt_term="muro").json()
    b = term(client, src_term="paredes", tgt_term="parete")
    assert b.status_code == 201 and b.json()["concept_id"] == a["concept_id"]

def test_two_untranslated_forms_are_duplicates(client):
    assert term(client, src_term="pared", tgt_term="", status="candidate").status_code == 201
    assert term(client, src_term="paredes", tgt_term="", status="candidate").status_code == 409

def test_editing_keeps_its_own_lemma(client):
    tid = term(client, src_term="pared", tgt_term="muro").json()["id"]
    assert client.patch(f"/api/terms/{tid}", json={"notes": "x"}).status_code == 200
    assert client.patch(f"/api/terms/{tid}", json={"src_term": "paredes"}).status_code == 200

def test_editing_into_a_lemma_duplicate_is_refused(client):
    term(client, src_term="pared", tgt_term="muro")
    tid = term(client, src_term="tabique", tgt_term="muro").json()["id"]
    assert client.patch(f"/api/terms/{tid}", json={"src_term": "paredes"}).status_code == 409
```

- [ ] **Step 2: Run** `uv run pytest tests/test_termbase.py -k "lemma or untranslated or editing" -v` — Expected: FAIL.

- [ ] **Step 3: Implement.** In `create_term`, call `check_lemma_duplicate` after `drop_trashed_twin`, before
  `assign_concept`; map `TermConflict` → `HTTPException(409, _TERM_CONFLICT)`. In `update_term`, when `src_term`
  or `tgt_term` is in `changes`, check `merged` with `exclude_id=term_id`, same mapping. Add the GET route
  (declared before any `/api/terms/{term_id}` GET so it isn't shadowed).

- [ ] **Step 4: Run** `uv run pytest tests/test_termbase.py tests/test_candidates.py tests/test_translations.py -v`
  — Expected: PASS.

- [ ] **Step 5: Commit** `git commit -m "Termbase API: refuse lemma duplicates, look up lemma matches"`.

### Task 3: Term import uses lemma keys

**Files:**
- Modify: `src/corpora/termimport.py` (`plan` ~323, `apply` ~380)
- Test: `tests/test_termimport.py`

**Interfaces:**
- Consumes: `termhits.lemma_keys`, `termbase.concept_index`, `termbase.assign_concept(..., index=...)`.

- [ ] **Step 1: Write the failing tests** (follow the file's existing helpers for building a CSV and running the
  dry run / apply)

```python
# CSV rows: src_term,tgt_term,status
#   pared,muro,approved / paredes,muro,approved / paredes,parete,approved
def test_import_skips_same_lemma_same_translation_and_groups_synonyms(...):
    # dry run: to_add == 2, duplicates == 1 (the row "paredes,muro")
    # after apply: both stored rows share one concept_id

def test_import_skips_a_lemma_of_an_existing_entry(...):
    # existing entry pared/muro; file row "Paredes,Muro" → duplicates == 1, to_add == 0
```

- [ ] **Step 2: Run** `uv run pytest tests/test_termimport.py -k lemma -v` — Expected: FAIL.

- [ ] **Step 3: Implement.** In `plan`, compute `lemma_keys` once for every existing source term and every record's
  cleaned `src_term` (collect cleaned entries first, then classify). A record is a duplicate when its existing
  ASCII-fold `_key` is in `seen` **or** `(lemma_key, tgt_term.lower())` is in a second set `seen_lemma`; add both
  on acceptance (keeping the ASCII key keeps plan in step with the unique index). In `apply`, build
  `index = termbase.concept_index(...)` once, pass it to every `assign_concept`, and after each insert set
  `index.setdefault(lemma_key, concept)`.

- [ ] **Step 4: Run** `uv run pytest tests/test_termimport.py tests/test_concepts.py -v` — Expected: PASS.

- [ ] **Step 5: Commit** `git commit -m "Term import: duplicates and concepts by lemma"`.

### Task 4: Term dialog warns while typing

**Files:**
- Modify: `frontend/src/lib/term.svelte.ts` (state + `checkLemma`), `frontend/src/screens/TermDialog.svelte`
  (notice under the Source term field), `frontend/src/lib/locales/{en,es,it}.ts`
- Modify: `frontend/src/lib/types.ts` (type `LemmaMatches`)

**Interfaces:**
- Consumes: Task 2's endpoint.
- Produces: `termStore.lemma: { lemma: string | null; matches: LemmaMatch[] }` (reset to empty on `openTerm`);
  `checkLemma(): void` — debounced 300 ms, uses `termStore.ctx.project_id`, `termStore.editingId` as `exclude_id`;
  ignores stale responses (compare the requested text with the current draft); blank input clears the state.

- [ ] **Step 1: Implement the store** in `term.svelte.ts`; call `checkLemma()` from `openTerm` (prefilled source)
  and on source input in the dialog (`oninput`).

- [ ] **Step 2: Implement the notice** in `TermDialog.svelte`, styled like the existing `.hint`, shown when
  `matches.length`:
  - `term.lemmaMatch` — en `Already in the termbase with the same lemma: {list}.`; es `Ya está en el glosario con el
    mismo lema: {list}.`; it `Già nel glossario con lo stesso lemma: {list}.` — `{list}` = `src_term (status → tgt)`
    items joined by `, ` (omit `→ tgt` when empty). Check the locale files' existing word for "termbase" and use it.
  - `term.lemmaSynonym` (only when adding and `ctx.concept_id` is undefined) — en `Saving adds it to that concept
    as a synonym.`; es `Al guardar se añade a ese concepto como sinónimo.`; it `Salvando viene aggiunto a quel
    concetto come sinonimo.`
  - `term.lemmaDuplicate` (when a match's `tgt_term.toLowerCase()` equals the draft's) — en `With this translation
    it is a duplicate and cannot be saved.`; es `Con esta traducción es un duplicado y no se puede guardar.`; it
    `Con questa traduzione è un duplicato e non si può salvare.`
  - Button `term.useLemma` when `lemma` is set — en `Use "{lemma}"`; es `Usar «{lemma}»`; it `Usa «{lemma}»`;
    sets `draft.src_term = lemma` and re-runs `checkLemma()`.

- [ ] **Step 3: Run** `cd frontend && npm run check && npm run lint` — Expected: 0 errors.

- [ ] **Step 4: Verify in the app** (dev server + built-in browser): in the default project add "pared → muro";
  open Add term with "paredes": notice lists `pared (approved → muro)` and offers `Use "pared"`; typing translation
  "muro" shows the duplicate line and Save answers the 409 message; translation "parete" saves and the Termbase
  shows both in one concept.

- [ ] **Step 5: Commit** `git commit -m "Term dialog: warn about terms with the same lemma"`.
