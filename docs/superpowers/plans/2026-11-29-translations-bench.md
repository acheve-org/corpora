# Translations bench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A *Translations* tab in Terms where the translator works through the project's unsettled termbase entries, types candidate translations, compares their evidence in the Target corpus, and saves statuses plus evidence.

**Architecture:** A new backend module `src/corpora/translations.py` holds the worklist, the candidate rules, the comparison (counts in the Target corpus and its base corpus, via the existing `analysis` search) and the save transaction; `main.py` exposes four project-scoped endpoints. Terms gain `tgt_context` and `evidence` (migration v18). The frontend adds a `translations` screen with its own store, reusing ListPanel and the concordance API.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, spaCy (`nlp.annotate`), pytest; Svelte 5 + TypeScript, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-29-translations-bench-design.md`

## Global Constraints

- Builds on piece 1: a project has `src_lang`/`tgt_lang` and two corpora (`role` 'source'/'target'); terms always belong to a project; `trash.live_corpus()` filters trashed projects.
- Worklist unit = concept (`terms.concept_id` in the project); **settled** = at least one live translation with status `approved`.
- Candidate = a `terms` row in the concept with non-empty `tgt_term`; at most **10** per concept; the first candidate fills the concept's empty-translation row; removing the last empties `tgt_term` instead of trashing; source-synonym rows (other `src_term`, empty `tgt_term`) are never touched or shown as candidates.
- Candidates are lemmatised with the target language's model before counting; counts use the whole Target corpus (live documents, no document filter).
- Domain verdict values (exact): `domain`, `general`, `not found`, `no base corpus`. `domain` = log-likelihood ≥ 3.84 **and** relative frequency in Target > in base corpus.
- `evidence` JSON keys (exact): `hits`, `docs`, `total_docs`, `per_million`, `domain`, `measured` (ISO date).
- Status select offers all five statuses: candidate, approved, admitted, superseded, forbidden.
- Copy (exact, en): progress `{settled} of {total} settled`; not found `Not found in the target documents`; footnote `Domain: far more frequent here than in general {language} (base corpus). Counts include inflected forms.`; buttons `Save and next`, `Skip`; add field placeholder `Add a candidate`.
- All new UI strings in `frontend/src/lib/locales/en.ts`, `es.ts`, `it.ts`.
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Checks: `mise run lint`, `mise run test`, `uv run mypy` (CI runs it), `mise run ui:lint`, `mise run ui:test`, `mise run ui:e2e`.

## Review Focus

1. A candidate typed inflected or capitalised ("Amache", "portaledges") must be counted under its base form, not report `not found` — test in Task 3.
2. A project whose target language has no base corpus must still compare (verdict `no base corpus`), not 400 — test in Task 3.
3. Removing the only candidate of an entry must leave the entry in the worklist with 0 candidates — test in Task 4.
4. Save must refuse a `term_id` that is not a candidate of that concept in that project (no cross-project writes) — test in Task 4.
5. A trashed project's endpoints answer 404 — test in Task 2 (worklist) and Task 4 (save).

---

### Task 1: Target context and evidence on terms

**Files:**
- Modify: `src/corpora/db.py` (`_V18`, append to `MIGRATIONS`)
- Modify: `src/corpora/main.py` (`TermIn`, `TermPatch` accept `tgt_context`; `create_term` inserts it)
- Modify: `src/corpora/termbase.py` (`LIMITS["tgt_context"] = 2000`, `clean()` handles it)
- Modify: `src/corpora/termexport.py` (CSV/Excel column *Target context*; TBX: target term `context`)
- Modify: `src/corpora/termimport.py` (header aliases `target context`, `contexto meta`, `contesto destinazione`; TBX target `context` → `tgt_context`)
- Modify: `src/corpora/backup.py` (`_TERM_FIELDS` + `tgt_context`, `evidence`)
- Modify: `frontend/src/lib/types.ts` (term row gains `tgt_context: string`), the Termbase detail strip shows *Target example* when non-empty, locales
- Test: `tests/test_termbase.py`, `tests/test_termimport.py`, `tests/test_backup.py`, `tests/test_migrations.py`, `frontend/tests/` termbase detail test

**Interfaces:**
- Produces: columns `terms.tgt_context TEXT NOT NULL DEFAULT ''`, `terms.evidence TEXT NOT NULL DEFAULT ''`. `evidence` is never accepted from `/api/terms` (written only by Task 4's save); it is returned by `GET /api/terms` rows as a string.

- [ ] **Step 1: Failing tests**: `test_v18_adds_target_context_and_evidence` (migrate a v17 DB with a term; both columns exist and are `''`); `test_term_target_context_roundtrip` (POST with `tgt_context`, GET returns it, PATCH changes it, `evidence` in POST body is ignored → stays `''`); `test_export_and_import_keep_target_context` for csv, xlsx, tbx; backup round trip keeps both fields; Vitest: the detail strip shows the target example.
- [ ] **Step 2: Run** `uv run pytest tests/test_termbase.py tests/test_termimport.py tests/test_backup.py tests/test_migrations.py -q` — new tests FAIL.
- [ ] **Step 3: Implement** as listed.
- [ ] **Step 4: Run** `mise run lint && mise run test && uv run mypy && mise run ui:test && mise run ui:lint` — PASS.
- [ ] **Step 5: Commit** — `Terms keep a target-language example and measured evidence`

---

### Task 2: Worklist

**Files:**
- Create: `src/corpora/translations.py`
- Modify: `src/corpora/main.py` (route)
- Test: `tests/test_translations.py` (create)

**Interfaces:**
- Consumes: `main._project(conn, id)` (404 for trashed), `main._project_sides`, `analysis.search(conn, scope, q, unit="lemma")`, `analysis.as_scope`.
- Produces:
  - `translations.worklist(conn, project: sqlite3.Row, filter: Literal["open", "all"]) -> dict` returning `{"settled": int, "total": int, "items": [{"concept_id": int, "src_term": str, "synonyms": [str], "pos": str, "src_gender": str, "source_hits": int, "source_docs": int, "candidates": int, "settled": bool}]}`. `src_term` = the concept's lowest-id row's `src_term`; `synonyms` = other distinct `src_term`s; `candidates` = distinct non-empty `tgt_term` (case-insensitive); order: `source_hits` desc, then `src_term` (case-insensitive). `settled`/`total` count all concepts regardless of filter.
  - `GET /api/projects/{id}/translations?filter=open|all` (default `open`; other values 422).
  - Source hits: lemma match of the `src_term` in the project's Source corpus (multi-word = phrase of its tokens as `analysis.search` handles them); `source_docs` = distinct documents of those hits.

- [ ] **Step 1: Failing tests** in `tests/test_translations.py` (use `make_project`, `add`, `wait_for_jobs` from `tests/test_api.py`):
```python
def test_worklist_orders_by_source_frequency_and_counts_progress(client):
    # source text where "hamaca" appears 3×, "reunión" 1×; terms: hamaca (candidate, empty tgt),
    # reunión (approved → "sosta"). open filter → only hamaca; all → both, hamaca first.
    ...
    assert open_["settled"] == 1 and open_["total"] == 2
    assert [i["src_term"] for i in open_["items"]] == ["hamaca"]
    assert open_["items"][0]["source_hits"] == 3 and open_["items"][0]["candidates"] == 0
    assert [i["src_term"] for i in all_["items"]] == ["hamaca", "reunión"]

def test_worklist_lists_synonyms_once(client): ...   # concept with "vivienda" + synonym "domicilio" → one item, synonyms == ["domicilio"]
def test_worklist_of_a_trashed_project_is_404(client): ...
def test_worklist_rejects_unknown_filter(client): ...  # 422
```
- [ ] **Step 2: Run** `uv run pytest tests/test_translations.py -q` — FAIL.
- [ ] **Step 3: Implement** `worklist` and the route.
- [ ] **Step 4: Run** `uv run pytest tests/test_translations.py -q && uv run mypy` — PASS.
- [ ] **Step 5: Commit** — `Translations worklist: unsettled concepts by source frequency`

---

### Task 3: Compare candidates in the Target corpus

**Files:**
- Modify: `src/corpora/translations.py`, `src/corpora/main.py`
- Test: `tests/test_translations.py`

**Interfaces:**
- Consumes: `nlp.annotate(text, lang)` (tuples `(pos, sent, form, norm, lemma, upos, alpha, stop, sp)`), `analysis.reference_corpus(conn, lang)`, `analysis.corpus_size`, `analysis.n_docs`, `analysis.search`, `analysis.keyness_ll(a, b, c1, c2)`.
- Produces:
  - `translations.base_form(text: str, lang: str) -> str` — space-joined lemmas of the candidate's tokens (lower-case), punctuation dropped.
  - `translations.compare(conn, project: sqlite3.Row, candidates: list[str]) -> list[dict]`, one row per candidate in input order: `{"candidate": str, "base_form": str, "hits": int, "per_million": float, "docs": int, "total_docs": int, "share": float, "domain": "domain"|"general"|"not found"|"no base corpus"}`. `share` = hits / sum of hits (0 when the sum is 0), rounded to 4 decimals; `per_million` rounded to 1 decimal.
  - `POST /api/projects/{id}/compare` body `{"candidates": [str]}` (1–10 non-blank items, each ≤ 200 chars; else 422) → `{"rows": [...]}`.

- [ ] **Step 1: Failing tests**:
```python
def test_compare_counts_inflected_forms_and_shares(client):
    # target texts (it): "portaledge" 3×, "portaledges" 1×, "amaca" 1×
    rows = compare(["Portaledges", "amaca", "tenda pensile"])
    assert rows[0]["base_form"] == "portaledge" and rows[0]["hits"] == 4
    assert rows[1]["hits"] == 1 and rows[2]["hits"] == 0 and rows[2]["domain"] == "not found"
    assert rows[0]["share"] == 0.8 and rows[0]["total_docs"] == <n target docs>

def test_compare_without_base_corpus_says_so(client):   # no it base corpus → domain == "no base corpus" for found rows, 200
def test_compare_domain_vs_general(client):             # base corpus (it) where "amaca" is frequent and "portaledge" absent
    # → portaledge "domain", amaca "general"
def test_compare_validates_input(client):               # [] → 422; 11 items → 422; ["  "] → 422
```
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Domain: `ll = keyness_ll(hits, ref_hits, target_size, ref_size)`; `domain` if `ll >= 3.84 and hits / target_size > ref_hits / ref_size`, else `general`; 0 hits → `not found` (checked first); no base corpus or empty base → `no base corpus`.
- [ ] **Step 4: Run** `uv run pytest tests/test_translations.py -q && uv run mypy` — PASS.
- [ ] **Step 5: Commit** — `Compare candidate translations in the target corpus`

---

### Task 4: Candidates and save

**Files:**
- Modify: `src/corpora/translations.py`, `src/corpora/main.py`
- Test: `tests/test_translations.py`

**Interfaces:**
- Consumes: Task 3 `compare`, `termbase.clean/check_consistency/assign_concept`, `trash.trash_terms`, `analysis.examples` (target example sentence).
- Produces:
  - `translations.candidates(conn, project, concept_id) -> list[dict]` — the concept's candidate rows `{id, tgt_term, status, tgt_context, evidence}` (evidence parsed to a dict or `None`), ordered by id.
  - `translations.add_candidate(conn, project, concept_id, text) -> dict` (the row): blank → `TranslationError` 400; existing (case-insensitive) → 409 `"That candidate is already there"`; 11th → 409 `"At most 10 candidates per entry"`; fills the concept's empty-translation row of its main `src_term` if one exists, else inserts a row `{src_term: main, tgt_term: text, status: "candidate", origin: "manual"}` in the concept.
  - `translations.remove_candidate(conn, project, concept_id, term_id) -> None`: if it is the concept's last candidate row, set `tgt_term=''`, `status='candidate'`, `evidence=''`, `tgt_context=''`; else trash it.
  - `translations.save(conn, project, concept_id, statuses: dict[int, str], filter) -> dict`: every key must be a candidate id of this concept (else 400, nothing written); re-runs `compare` on all candidates; writes `status`, `evidence` (JSON with the Global Constraints keys, `measured` = today) and `tgt_context` (first `analysis.examples` sentence in the Target corpus, kept as is when there are 0 hits) in one transaction; returns `{"next": <concept_id of the next item in worklist(filter) after this one, or null>}`.
  - `translations.entry(conn, project, concept_id) -> dict` — the header: `{concept_id, src_term, synonyms, pos, src_gender, source_hits, source_docs, example}` where `example` is the concept's stored `context` if any, else the first `analysis.examples` sentence in the Source corpus, else `''`.
  - Routes: `GET /api/projects/{id}/translations/{concept_id}` → `{"entry": entry(...), "candidates": candidates(...)}`; `POST …/candidates` `{candidate}`; `DELETE …/candidates/{term_id}`; `POST …/save` `{statuses, filter}`. Unknown concept in the project → 404.

- [ ] **Step 1: Failing tests**: `test_entry_header_uses_stored_context_else_a_source_example`; `test_first_candidate_fills_the_empty_row` (concept with one empty row → after add, still one row, `tgt_term` set); `test_more_candidates_add_rows_and_limit_is_10`; `test_duplicate_candidate_is_409`; `test_removing_the_last_candidate_keeps_the_entry` (worklist still lists it with `candidates == 0`); `test_source_synonym_rows_are_untouched`; `test_save_writes_status_evidence_and_target_example` (evidence keys exactly as Global Constraints, `tgt_context` non-empty for a found candidate); `test_save_refuses_a_foreign_term_id` (id from another project or a synonym row → 400, nothing changed); `test_save_returns_next_open_entry`; `test_save_on_trashed_project_is_404`.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `mise run lint && mise run test && uv run mypy` — PASS.
- [ ] **Step 5: Commit** — `Add, remove and save candidate translations with their evidence`

---

### Task 5: Translations screen

**Files:**
- Modify: `frontend/src/lib/router.svelte.ts` (`ScreenId` + `'translations'`), `frontend/src/lib/nav.ts` (Terms tabs: `['termbase', 'translations', 'candidates', 'check']`), `frontend/src/App.svelte` (screen registry)
- Create: `frontend/src/lib/translations.svelte.ts` (API calls + state), `frontend/src/screens/Translations.svelte`
- Modify: locales, `frontend/src/lib/types.ts`
- Test: `frontend/tests/Translations.test.ts`

**Interfaces:**
- Consumes: Tasks 2–4 endpoints; `projectOf(corpusStore.current)`; `ListPanel.svelte` (list + panel layout, stacks below 900 px); the concordance API `GET /api/corpora/{target_corpus_id}/concordance?q=<base_form>&unit=lemma&limit=20`; `screenHref('concordance', …)` for the "all lines" link (it must select the Target side first).
- Produces: screen `translations` (URL `#/translations?filter=open|all&concept=<id>`).

- [ ] **Step 1: Failing Vitest tests** (mock `api`):
  - worklist shows `12 of 57 settled`, the filter chips, rows with `N candidates`/`settled`, first item selected;
  - typing a candidate + Enter POSTs `{candidate}` and re-runs compare; the 11th shows the 409 message;
  - the table renders hits, per million, `docs/total_docs`, share %, the verdict chip, `Not found in the target documents` for 0 hits, base form shown when ≠ typed;
  - clicking a row loads its concordance lines;
  - status selects offer the five statuses; *Save and next* posts `{statuses, filter}` and selects `next`; it is disabled while compare is loading; *Skip* selects the next item without posting;
  - empty termbase → card with a button to the Source-side Frequency list; all settled → message;
  - no project → NoCorpus card.
- [ ] **Step 2: Run** `cd frontend && npx vitest run tests/Translations.test.ts` — FAIL.
- [ ] **Step 3: Implement** to the approved mockup (worklist left, entry header with source example, candidate chips + `Add a candidate`, table, footnote, concordance, buttons).
- [ ] **Step 4: Run** `mise run ui:test && mise run ui:lint` — PASS.
- [ ] **Step 5: Commit** — `Translations screen: worklist and comparison bench`

---

### Task 6: End-to-end flow and documentation

**Files:**
- Create: `frontend/e2e/translations.spec.ts`
- Modify: `docs/termbase.md` (new *Translations* section), `docs/interface.md` (Terms tabs), `README.md` (features line)

**Interfaces:**
- Consumes: e2e helpers `createProject`, `startProject` (`frontend/e2e/helpers.ts`).

- [ ] **Step 1: Write the spec**: create a project es → it via API; add a Spanish text with "hamaca" and Italian texts with "portaledge"/"amaca"; create a term "hamaca"; open Terms › Translations; add `portaledge` and `amaca`; see hits and share; set portaledge approved, amaca forbidden; *Save and next*; check progress reads `1 of 1 settled` and the Termbase lists both translations with their statuses and the target example.
- [ ] **Step 2: Run** `mise run ui:e2e` — PASS (fix helpers if needed).
- [ ] **Step 3: Docs** per the spec (what the bench shows, the domain verdict, evidence aging, candidates kept as forbidden).
- [ ] **Step 4: Run everything**: `mise run lint && mise run test && uv run mypy && mise run ui:lint && mise run ui:test && mise run ui:e2e` — PASS.
- [ ] **Step 5: Commit** — `E2E and docs for the Translations bench`
