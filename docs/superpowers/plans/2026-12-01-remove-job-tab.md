# Remove the Job tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the Job screen and everything only it uses, keeping Validate (and its saved reports) intact.

**Architecture:** Validate shares Job's report plumbing (`job_reports` table, `/api/jobs/{id}/save`, `/api/jobs/{id}/result`, `/api/reports/*`, `reportRun`, `SavedReports`, several `job.*` strings). That plumbing stays and becomes validation-only; everything Job-specific is deleted. A migration drops stored Job reports.

**Tech Stack:** Python 3 / FastAPI / SQLite (pytest), Svelte 5 + TypeScript (vitest, svelte-check, eslint, Playwright).

**Spec:** `docs/superpowers/specs/2026-12-01-remove-job-tab-design.md`

## Global Constraints

- Never edit a released migration. PR #81 (lemma corrections) takes v20; this plan's migration is **v21**, appended as `(21, _V21)` after #81's `(20, _V20)`. Task 1 runs **last**, after rebasing onto `main` with #81 merged.
- No rename of the `job_reports` table, `/api/jobs/*` or `/api/reports/*` routes.
- Validate's behaviour and copy (apart from no longer mentioning Job) stay unchanged.
- Every locale file (`en.ts`, `es.ts`, `it.ts`) gets the same key changes.
- Dated docs under `docs/superpowers/` are not edited.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A database with both Job and validation reports, upgraded to v21: validation reports must still list, open, export and delete (Task 1 test).
2. A saved validation report survives a restart, is hidden with a trashed project, is deleted with its corpus — these were only tested via Job reports (Task 2 ports them).
3. `GET /api/corpora/{id}/reports` called with no `kind` (old frontend, scripts) must return validations, not 422 or an empty Job list (Task 2 test).
4. Validate's UI strings that used `job.*` keys must still render in all three locales after the rename (Task 3: i18n test + Validate tests).
5. An old URL `#/job` (bookmark, history) must land somewhere sane, not a blank screen (Task 3 router test).

---

### Task 1: Migration v21 drops stored Job reports (do this task last, after #81 is merged and the branch rebased)

**Files:**
- Modify: `src/corpora/db.py` (after `_V19`, and the `MIGRATIONS` list ~line 335)
- Test: `tests/test_migrations.py`

**Interfaces:**
- Produces: `db.SCHEMA_VERSION >= 21`.

- [ ] **Step 0:** `git fetch origin && git rebase origin/main` once #81 is merged; resolve `frontend/tests/i18n.test.ts` by keeping #81's `lemma.*` additions and this branch's `job.*` removals.
- [ ] **Step 1: Write the failing test** `test_v21_deletes_job_reports_and_keeps_validations` using the existing `at_version(path, 20)` helper: insert a project + corpus (minimal columns, as other tests do), then three `job_reports` rows for it: `params='{}'` (Job, no kind), `params='{"kind": "job"}'`, `params='{"kind": "validation"}'`. Migrate. Assert `db.migrate(conn) == db.SCHEMA_VERSION >= 21` (the `>=` style #81 introduced) and that the only remaining row is the validation one.
- [ ] **Step 2: Run** `uv run pytest tests/test_migrations.py -q` — expect the new test to FAIL (version 20).
- [ ] **Step 3: Add `_V21`** with a short comment ("Job analysis removed: its saved reports can no longer be opened"):
  `DELETE FROM job_reports WHERE COALESCE(json_extract(params, '$.kind'), 'job') <> 'validation';`
  and append `(21, _V21)`.
- [ ] **Step 4: Run** `uv run pytest tests/test_migrations.py -q` — PASS.
- [ ] **Step 5: Commit** `Migration v21: drop saved Job reports`.

### Task 2: Remove the Job backend

**Files:**
- Delete: `src/corpora/jobanalysis.py`, `tests/test_jobanalysis.py`
- Modify: `src/corpora/validation.py` (import line 26, call at ~165), `src/corpora/main.py` (~1208-1440), `src/corpora/jobreports.py`, `src/corpora/segmentlookup.py` (`leverage`, ~182), `src/corpora/importer.py` if it lists `"analysis"` as a job kind
- Test: `tests/test_jobreports.py`, `tests/test_candidates.py`, `tests/test_segmentlookup.py`, `tests/test_validation.py`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: `validation.repeated_phrases(tokens: list[tuple]) -> list[tuple[tuple[str, ...], int, int]]` (moved verbatim, with any private helper/constant it needs). `GET /api/corpora/{id}/reports` takes no `kind` and returns validation reports. The frontend may still send `kind=validation`; it must be accepted and ignored (or keep `kind: Literal["validation"] = "validation"` — implementer's choice, but both requests must return 200 with the same list).

- [ ] **Step 1: Rework the report tests first** in `tests/test_jobreports.py` (rename file to `tests/test_reports.py`, docstring "Saved validation reports"). Drop the import from `test_jobanalysis` and the Job `corpus` fixture. Keep `test_saved_validation_report_keeps_no_text`, `test_validation_report_xlsx_sheets`. Port these onto the `checked` fixture (validation job), same assertions adapted:
  - `test_save_list_reopen_delete` (save → listed → `/api/reports/{rid}/result` has `title`, `created`, `rows` → DELETE 204 → listing empty, result 404)
  - `test_a_saved_report_survives_a_restart`, `test_saving_twice_returns_the_same_report` (`saved_before is True`, same id), `test_default_title_names_the_source` (title starts with `Manual de escalada`), `test_deleting_the_corpus_for_good_deletes_its_reports`, `test_a_report_of_a_trashed_project_is_hidden`, `test_a_report_cannot_be_saved_into_a_trashed_project`, `test_save_needs_a_finished_job`, `test_payload_is_stored_as_json` (keys ⊇ `{"kind", "rows", "summary"}`).
  - Replace `test_report_listing_filters_by_kind` with `test_report_listing_returns_validations`: listing with no params and with `kind=validation` both return `[val_rid]` and carry `summary["forbidden used"] == 1`.
  - Add `test_job_only_routes_are_gone`: `POST /api/corpora/{cid}/analyse-job` → 404 or 405; `GET /api/reports/{rid}/text` → 404 (route removed) ; `GET /api/jobs/{jid}/result?section=gaps` on a validation job → 400.
  Delete Job-only tests: text kept/not kept, workbook formula escaping of Job sheets (keep it if you can port it to the validation workbook cheaply — the escaping helper is shared), sections CSV, table flags as of now.
- [ ] **Step 2: `tests/test_candidates.py`**: remove `from .test_jobanalysis import CLIENT, report`; copy the `CLIENT` text constant into this file. Replace `test_job_tables_follow_the_stop_list_of_their_project` with the same check on Frequency: `rows(client, ca)["plazo"]["dropped"]` False → `drop(...)` → True for `ca`, still False for `cb`. In `test_term_status_endpoint_and_job_report` drop the two gaps lines and rename to `test_term_status_endpoint`.
- [ ] **Step 3: `tests/test_segmentlookup.py`**: delete `test_leverage_counts_each_sentence_by_its_best_band`, `test_job_report_has_no_leverage_unless_asked`, `test_job_report_leverage_from_the_aligned_documents`, `test_leverage_needs_aligned_documents`.
- [ ] **Step 4: Run** `uv run pytest tests/test_reports.py tests/test_candidates.py -q` — expect FAIL only on the new "routes are gone" / listing-default assertions.
- [ ] **Step 5: Backend code.**
  - Move `repeated_phrases` into `validation.py`; drop `jobanalysis` from its import.
  - `main.py`: remove `jobanalysis` import, `analyse_job`, `_JOB_SECTIONS`, `_annotated_report`, `report_text` (`/api/reports/{id}/text`). `_report_reply(payload, fmt, title, source)`: whole payload as JSON or `format=xlsx` workbook named `validation-report`; any `section` → 400 "A validation report has no sections to download". `job_result` and `report_result` drop `section` pass-through accordingly (keep accepting the query param so the 400 is returned). `save_report` docstring: no `keep_text` mention. `list_reports` per Interfaces above. Remove now-unused imports (`candidates` only if unused elsewhere).
  - `jobreports.py`: keep `save`, `listing`, `get`, `delete`, `_validation_xlsx`, `_cell`/`_texts`/`_table` if still used. `to_xlsx(report, title, source)` → validation workbook only. `save` never stores text. `listing(conn, corpus_id)` returns only `kind = 'validation'` rows. Remove `_known` and the Job workbook. Update the module docstring.
  - `segmentlookup.py`: delete `leverage` and anything only it uses.
  - Remove `"analysis"` from any backend list of job kinds.
- [ ] **Step 6: Run the whole backend suite** `uv run pytest -q` and `uv run ruff check src tests` (if ruff is configured in `pyproject.toml`) — PASS, no unused imports.
- [ ] **Step 7: Commit** `Remove the Job analysis backend`.

### Task 3: Remove the Job screen

**Files:**
- Delete: `frontend/src/screens/Job.svelte`, `frontend/tests/Job.test.ts`
- Modify: `frontend/src/App.svelte` (lines 24, 64), `frontend/src/lib/routes.ts` (24, 30), `frontend/src/lib/nav.ts` (31, 67), `frontend/src/lib/analysis.svelte.ts` (6, 197-198, 102), `frontend/src/lib/types.ts` (Job report types ~351+), `frontend/src/lib/jobs.svelte.ts` (28, 142), `frontend/src/lib/ui/SavedReports.svelte`, `frontend/src/screens/Validate.svelte`, `frontend/src/lib/locales/{en,es,it}.ts`, and wherever side/project change resets `analysis` (grep `analysis.reset`/`analysis.` callers)
- Test: `frontend/tests/{nav,router,TabStrip,PageHeader,ReadyHints,NoCorpusScreens,Concordance,Validate,i18n}.test.ts`

**Interfaces:**
- Consumes: Task 2's listing (frontend keeps sending `kind: 'validation'`; harmless).
- Produces: `SOURCE_TOOLS = EXPLORE`; `ScreenId` without `'job'`; new keys `report.*` replacing the shared `job.*` keys (below).

Shared keys to rename (same text, all three locales): `job.saved`→`report.saved`, `job.deleted`→`report.deleted`, `job.force`→`report.force`, `job.running`→`report.running`, `job.queued`→`report.queued`, `job.save`→`report.save`, `job.savedState`→`report.savedState`, `job.excelAll`→`report.excelAll`, `job.analysisFailed`→`report.failed`, `job.savedTitle`→`report.savedTitle`, `job.open`→`report.open`, `job.openOf`→`report.openOf`, `job.excel`→`report.excel`, `job.deleteOf`→`report.deleteOf`, `job.confirmTitle`→`report.confirmTitle` (plus any `job.*` key the confirm dialog body in `SavedReports.svelte` uses — grep the whole file). Delete every other `job.*` key and `nav.job`. Reword any `val.*` copy that mentions "Job".

- [ ] **Step 1: Update tests to the new shape.**
  - `nav.test.ts`: remove `'job'` from expected lists; `stepOf`/`toolOnSide` cases for `job` → use `candidates` (`toolOnSide('candidates','source') === 'candidates'`).
  - `router.test.ts:283`: replace with `it('sends an unknown screen like #/job to the default screen')` asserting what the router does for any unknown id today (read its fallback first; assert that, e.g. `route.screen === 'overview'`).
  - `PageHeader.test.ts`: lines 100 and 181 use `job` → use `keyness`.
  - `Concordance.test.ts:437-443`: use another Source tool (`keyness`).
  - `ReadyHints.test.ts`, `NoCorpusScreens.test.ts`: drop the Job import and its `describe`/entry.
  - `Validate.test.ts`: drop the Job import, the fake Job report in the listing mock (line ~128; return `savedList` unconditionally) and its `queryByText('A Job report')` check; in the `describe('… next to Job')` block delete the Job-rendering case (`keeps its report out of the Job screen…`) and rename the describe to `Validate: without a project`; in `keeps the validation when switching side…` drop the Job half of the assertions.
  - `i18n.test.ts` lines 18-20: remove the deleted `job.*` keys from the allow-list; replace `job.excel` with `report.excel`.
  - `TabStrip.test.ts`: remove `job` from any expected tab list.
- [ ] **Step 2: Run** `cd frontend && npx vitest run` — expect FAIL (Job still routed, keys missing).
- [ ] **Step 3: Code.** Apply the file changes listed above: drop the route/nav/App entries; remove `analysis` (keep `reportRun` and its export); delete Job types not referenced by Validate code (`npx svelte-check` will tell you); remove `'analysis'` from `KINDS` and `REPORT_JOBS`; rename keys in code and all locales; delete the rest.
- [ ] **Step 4: Run** `cd frontend && npx vitest run && npm run check && npm run lint` — PASS, zero svelte-check errors.
- [ ] **Step 5: Commit** `Remove the Job screen`.

### Task 4: E2E and docs

**Files:**
- Modify: `frontend/e2e/flows.spec.ts` (Job test at line 38), `frontend/e2e/reports.spec.ts`, `frontend/e2e/visual-refresh.spec.ts`
- Delete: `docs/job-analysis.md`
- Modify: `docs/getting-started.md`, `docs/interface.md`, `docs/termbase.md`, `docs/validate.md`, `docs/aligned-texts.md`, `docs/base-corpora.md`, `README.md` (if it links `job-analysis.md`)

- [ ] **Step 1: E2E.** Delete the Job test in `flows.spec.ts`. `validate.spec.ts` already covers save → reload → open for validation reports, so delete `reports.spec.ts`'s Job test; if that leaves the file empty, delete the file. Add to the existing validate e2e (after reopening) a download check: `Excel` link → `download.suggestedFilename() === 'validation-report.xlsx'`, then delete the report and expect `Saved reports` to disappear. Drop Job screenshots/steps from `visual-refresh.spec.ts`.
- [ ] **Step 2: Docs.** Remove Job from tab lists and the document-filter description (`interface.md`: "On the analysis screens and *Job*" → "On the analysis screens"; Source tools list ends at *Candidates*; drop the "Job to Target" switching note and "*Job* is a Source-side tool only"). `termbase.md`: drop Job from *+ Term* and stop-list lists, and the *Job glossary* bullet; keep the Export section as the way to get a glossary. `validate.md`: formats/override sentences stand alone ("DOCX, PDF, TXT, HTML…, up to <limit>" — copy the limit from the old Job text or the backend constant); remove "Job lists only Job reports". `aligned-texts.md`: remove the leverage-estimate bullet. `base-corpora.md`: remove "Job analysis: key terms". `getting-started.md`: drop *Job* from the Source tools list and the filter sentence. `grep -rn "Job\b\|job-analysis" docs README.md --exclude-dir=superpowers` must return only lowercase "job" in the project sense ("translation job").
- [ ] **Step 3: Run** `cd frontend && npx playwright test e2e/validate.spec.ts e2e/flows.spec.ts` (start whatever the e2e config needs; see `frontend/playwright.config.*`) — PASS.
- [ ] **Step 4: Commit** `Docs and e2e: no Job tab`.

### Task 5: Final check (after Task 1)

- [ ] **Step 1:** `uv run pytest -q`; `cd frontend && npx vitest run && npm run check && npm run lint` — all PASS.
- [ ] **Step 2:** `git grep -n "jobanalysis\|analyse-job\|Job\.svelte\|'job'" -- src frontend/src frontend/tests frontend/e2e docs ':!docs/superpowers'` — no hits.
