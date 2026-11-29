# Validate a translation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A *Validate* screen (Job area) that compares a translation with its source text as whole documents against the project's termbase and Target corpus, then forgets both texts unless a findings-only report is saved.

**Architecture:** A new backend module `src/corpora/validation.py` runs the termbase check (concept-level counts from `termhits` matches in both texts) and the corpus-evidence list (Job-style gaps and repeated phrases against the Target corpus). `termhits._index` gains an opt-in mode that also indexes admitted, superseded and candidate translations. A project-scoped endpoint runs it as a background job. Saved reports reuse `job_reports` with `params.kind="validation"`. The frontend adds a `validate` screen.

**Tech Stack:** Python 3.12+, FastAPI, SQLite, spaCy (`nlp.annotate`), pytest; Svelte 5 + TypeScript, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-validate-translation-design.md`

## Global Constraints

- Builds on pieces 1–2: a project has `src_lang`/`tgt_lang`, a Source and a Target corpus (always both); terms are grouped by `concept_id`; statuses candidate/approved/admitted/superseded/forbidden; the Translations bench lives at `#/translations?concept=<id>`.
- Flags (exact values, priority order): `forbidden used`, `missing`, `mixed`, `as expected`; entries with no approved translation get `not settled` (never counted as flagged).
- `missing` = the concept has an approved translation and none occurs; `mixed` = an approved translation occurs and another non-forbidden variant occurs, ignoring variants that are the approved translation of another concept found in the source; counts alone never flag.
- Corpus evidence: skip stopwords, numbers, `PROPN`, and any word/phrase that is a translation (any status) in the project termbase; words with Target lemma frequency ≤ 1; phrases 2–4 words repeated ≥ 2× in the translation, no stopword at either edge, 0 Target occurrences; drop a phrase containing a word already listed as not found; max 25, least evidence first then first appearance.
- Texts are never stored: no `text` column use, no "keep the text" option.
- Copy (exact, en): privacy line `The translation is analysed and then forgotten. Only a saved report is kept.`; footnote `Counts are for the whole document and won't match exactly (rephrasing, pronouns). A flag is something to look at, not a verdict.`; empty Target side `Add target documents to check the wording`; reopened report without text `The text was not kept.`
- All new UI strings in en, es, it.
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Checks: `mise run lint`, `mise run test`, `uv run mypy`, `mise run ui:lint`, `mise run ui:test`, `mise run ui:e2e`.

## Review Focus

1. Check text and concordance marking must be unchanged by the new index mode (same marks for the same input) — test in Task 1.
2. A source term inflected in the source text ("pies de gato" vs plural forms) and a translation inflected in the translation ("scarpetta"/"scarpette") must still be counted — test in Task 2.
3. A translation over Check text's 20,000-character limit (up to Job's limits) must validate — test in Task 3.
4. A saved validation report must contain no source or translation text anywhere in its stored row — test in Task 3.
5. A pasted source passage must restrict the termbase check to terms in that passage — test in Task 3.

---

### Task 1: Variant-aware term matching

**Files:**
- Modify: `src/corpora/termhits.py` (`_index`, `find`)
- Test: `tests/test_termhits.py`

**Interfaces:**
- Produces: `termhits.find(conn, project_id, lang, toks, *, variants: bool = False)`. With `variants=True` the target-language index also contains rows with non-empty `tgt_term` and status `admitted`, `superseded` or `candidate`, as entries with `kind="variant"`. Every returned mark also carries `"statuses": [str]` and `"ids"` (row ids, as today). The cache key includes `variants`. Default behaviour (`variants=False`) is byte-for-byte unchanged.
- Produces: `termhits.annotate_text(text: str, lang: str) -> list[dict]` — paragraphs as `[{"text": str, "tokens": [...]}]` (the same token dicts `layout` builds), one per non-empty line, with no character limit; shared by `check` and validation.

- [ ] **Step 1: Failing tests**: `test_variant_mode_marks_admitted_and_candidate_translations` (it text with an admitted and a candidate translation → kinds `variant`, statuses reported); `test_default_mode_is_unchanged` (same text, `variants=False` → identical output to before: no variant marks); `test_check_text_output_unchanged` (an existing Check text call returns the same payload).
- [ ] **Step 2: Run** `uv run pytest tests/test_termhits.py -q` — new tests FAIL.
- [ ] **Step 3: Implement.** `check` uses `annotate_text` + `find(...)` (default mode) so its output stays the same.
- [ ] **Step 4: Run** `uv run pytest tests/test_termhits.py tests/test_api.py -q && uv run mypy` — PASS.
- [ ] **Step 5: Commit** — `Term matching can include every translation variant`

---

### Task 2: Termbase check

**Files:**
- Create: `src/corpora/validation.py`
- Test: `tests/test_validation.py` (create)

**Interfaces:**
- Consumes: Task 1 `termhits.annotate_text`, `termhits.find(..., variants=True)`.
- Produces: `validation.termbase_check(conn, project: sqlite3.Row, source_text: str, translation_text: str) -> dict` returning `{"summary": {"forbidden used": int, "missing": int, "mixed": int, "as expected": int, "not settled": int}, "rows": [...], "highlights": [...]}`.
  - row: `{"concept_id": int, "src_term": str, "source_count": int, "approved": [{"term": str, "count": int}], "variants": [{"term": str, "status": str, "count": int, "other_concept": bool}], "flag": str}`; `variants` lists only those with count > 0; `other_concept` = it is the approved translation of another concept found in the source (shown, no effect on the flag).
  - rows ordered: `forbidden used`, `missing`, `mixed`, then the rest; within a group by `source_count` desc, then `src_term`.
  - `highlights`: the translation's paragraphs that contain any mark: `[{"text": str, "marks": [{"start", "end", "kind": "term"|"forbidden"|"variant", "concepts": [int]}]}]`.
- Concept of a mark = `concept_id` of its row ids; one occurrence counts for every concept it belongs to.

- [ ] **Step 1: Failing tests** (build terms with `POST /api/terms` in a `make_project` es→it project; call `termbase_check` directly inside `db.session()`):
```python
def test_forbidden_used_beats_missing(...):
    # source: "Llevamos pies de gato. Los pies de gato aprietan." ; translation: "Portiamo i ramponi. I ramponi stringono."
    # terms: pies de gato→scarpette approved, pies de gato→ramponi forbidden
    row = rows_by_term["pies de gato"]
    assert row["source_count"] == 2 and row["approved"] == [{"term": "scarpette", "count": 0}]
    assert row["variants"] == [{"term": "ramponi", "status": "forbidden", "count": 2, "other_concept": False}]
    assert row["flag"] == "forbidden used"
def test_missing_when_no_approved_occurs(...)
def test_mixed_needs_approved_and_another_variant(...)        # approved 1× + admitted 1×
def test_variant_of_another_concept_does_not_make_mixed(...)  # "corda" approved for B, admitted for A, both in source
def test_counts_alone_never_flag(...)                         # source 5×, approved 1× → as expected
def test_unsettled_entry_is_not_flagged(...)                  # only candidates → "not settled", not in flagged summary
def test_inflected_forms_count_on_both_sides(...)             # plural source term and plural translation
def test_highlights_carry_kinds_and_concepts(...)
```
- [ ] **Step 2: Run** `uv run pytest tests/test_validation.py -q` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest tests/test_validation.py -q && uv run mypy` — PASS.
- [ ] **Step 5: Commit** — `Termbase check of a translation against its source`

---

### Task 3: Corpus evidence, endpoint, job and saved reports

**Files:**
- Modify: `src/corpora/validation.py`, `src/corpora/main.py` (new route; saved-report routes filter by kind), `src/corpora/jobreports.py` (kind-aware `listing`, `save` params, `to_xlsx` validation layout)
- Test: `tests/test_validation.py`, `tests/test_jobreports.py`

**Interfaces:**
- Consumes: Task 2 `termbase_check`; `jobanalysis` helpers (`_phrases` logic — extract a shared helper rather than copy), `analysis.lemma_counts`/`_find_hits` on the Target corpus; `ingest.read_file`, `langcheck.check`, `importer.submit`, `importer.ImportRejected`.
- Produces:
  - `validation.corpus_evidence(conn, project, translation_tokens: list[tuple]) -> dict` → `{"empty_target": bool, "items": [{"item": str, "words": int, "target_hits": int, "target_docs": int, "note": "not found"|"not found as a phrase"|"rare"}]}` (`items` empty when `empty_target`).
  - `validation.validate(conn, project, source_text: str, translation_text: str, *, source_label: str, translation_label: str, force_language: bool = False, progress=None) -> dict` → `{"summary", "rows", "evidence", "highlights", "source_label", "translation_label", "kind": "validation"}`. Enforces Job's text limits (`importer.MIN_CHARS`, `ingest.MAX_TEXT_CHARS`) on both texts and the language check on the translation (`language_mismatch` 422 unless forced).
  - `source_label`: the document title, or `"pasted passage, {n} words"`.
  - `POST /api/projects/{id}/validate` multipart: `source_doc_id: int | None`, `source_text: str`, `file: UploadFile | None`, `text: str`, `force_language: bool` → 202 `{"job_id"}`. 400 when both/neither of a pair; 404 for a document not live on the project's Source side; 404 trashed project. Job submitted on the Source corpus id with kind `"validation"`.
  - Saving: the existing `POST /api/jobs/{id}/save` stores `params={"kind": "validation", ...}` and `text=None` always, payload **without** `highlights`. `GET /api/corpora/{id}/reports?kind=job|validation` (default `job`) filters; the Job screen keeps its current call (default). Opening a saved validation report returns the payload with `"highlights": []` and `"text_kept": false`. `?format=xlsx` on a validation report gives sheets *Summary*, *Termbase check*, *Corpus evidence*.

- [ ] **Step 1: Failing tests**:
  - `test_evidence_skips_stopwords_numbers_propn_and_termbase_translations`
  - `test_evidence_word_rare_and_phrase_repeated_twice_not_in_target` (a phrase seen once in the translation is not listed; a phrase whose word is already listed is dropped)
  - `test_evidence_max_25_least_evidence_first`
  - `test_evidence_empty_target_side` (`empty_target` true, no items)
  - `test_validate_endpoint_with_source_document` / `..._with_pasted_passage` (passage restricts rows to its terms; `source_label == "pasted passage, N words"`)
  - `test_validate_requires_exactly_one_source_and_one_translation` (400s), `test_validate_foreign_document_404`, `test_validate_trashed_project_404`
  - `test_validate_long_translation_over_20000_chars`
  - `test_saved_validation_report_keeps_no_text` (row `text` is NULL, payload has no `highlights` and none of the input sentences)
  - `test_report_listing_filters_by_kind` (Job list excludes validation reports and vice versa)
  - `test_validation_report_xlsx_sheets`
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `mise run lint && mise run test && uv run mypy` — PASS.
- [ ] **Step 5: Commit** — `Validate endpoint: termbase check and corpus evidence, findings-only reports`

---

### Task 4: Validate screen

**Files:**
- Modify: `frontend/src/lib/router.svelte.ts` (`'validate'`), `frontend/src/lib/nav.ts` (Job area tabs `['job', 'validate']`; `validate` not in `SCOPE_SCREENS`), `frontend/src/App.svelte`, `frontend/src/lib/types.ts`, locales
- Create: `frontend/src/screens/Validate.svelte`, `frontend/src/lib/validate.svelte.ts`
- Test: `frontend/tests/Validate.test.ts`

**Interfaces:**
- Consumes: Task 3 endpoint and payload; job polling as the Job screen does it (`frontend/src/lib/jobs.svelte.ts` / Job.svelte — reuse, don't copy); saved reports via `/api/corpora/{source_corpus_id}/reports?kind=validation`; Check-text mark colours/components (`Highlight.svelte`).
- Produces: screen `validate`.

- [ ] **Step 1: Failing Vitest tests** (mock `api`):
  - form: source mode *Whole document* (select of Source-side documents) / *Pasted passage* (textarea); translation upload or paste; the privacy line (exact copy); *Validate* posts the right multipart fields; the language-mismatch 422 offers the override like Job.
  - report: summary chips with counts; *Flagged* default / *All*; rows show source term ×count, approved with count (0 in danger colour), variants with status, flag chip; `not settled` rows only under *All*, with a link to `#/translations?concept=<id>`; footnote (exact copy).
  - clicking a row shows the highlighted paragraphs for that concept (term green, forbidden struck, variant underlined); no row → hint.
  - corpus evidence table; empty Target → `Add target documents to check the wording`.
  - *Save report* posts; saved list shows only validation reports; opening one shows tables and `The text was not kept.`
  - no project → NoCorpus card; the document-filter pill is not shown.
- [ ] **Step 2: Run** `cd frontend && npx vitest run tests/Validate.test.ts` — FAIL.
- [ ] **Step 3: Implement** to the approved mockup.
- [ ] **Step 4: Run** `mise run ui:test && mise run ui:lint` — PASS.
- [ ] **Step 5: Commit** — `Validate screen: termbase check, highlights and corpus evidence`

---

### Task 5: End-to-end flow and documentation

**Files:**
- Create: `frontend/e2e/validate.spec.ts`
- Create: `docs/validate.md` (user page); Modify: `README.md` (features line + docs table row), `docs/interface.md` (Job area tabs and screen), `docs/job-analysis.md` (pointer to Validate)

**Interfaces:**
- Consumes: e2e helpers `createProject`, `startProject`, `openScreen` (`frontend/e2e/helpers.ts`).

- [ ] **Step 1: Write the spec**: project es→it via API; a Source document with "pies de gato" twice; terms pies de gato→scarpette approved and →ramponi forbidden; open Job › Validate; pick the document; paste an Italian translation using "ramponi" twice; *Validate*; expect the `forbidden used` chip and row; click it → two struck-through *ramponi*; *Save report*; reopen it → tables shown and `The text was not kept.` (Pick words that lemmatise correctly with the `sm` models; note the choice in a comment.)
- [ ] **Step 2: Run** `mise run ui:e2e` — PASS.
- [ ] **Step 3: Docs** per the spec (inputs, flags and their rules, highlights, corpus evidence selection, privacy and saved reports, partial translations).
- [ ] **Step 4: Run everything**: `mise run lint && mise run test && uv run mypy && mise run ui:lint && mise run ui:test && mise run ui:e2e` — PASS.
- [ ] **Step 5: Commit** — `E2E and docs for Validate`
