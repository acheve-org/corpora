# Remove the Job tab

## Why

Job analyses a text "before you translate it" against the current side of the project. That made sense when a
corpus was a reference collection. Now a project *is* the translation job: the texts to translate are the Source
documents added in step 2, and step 3's Source side already explores them. So Job:

- compares a text with a corpus that usually already contains it (coverage near 100 %, "gaps" are just rare words);
- duplicates Keyness (key terms) and N-grams (repeated phrases), which already run over the Source documents;
- is the only step-3 screen that takes text from outside the project.

Its one distinct output, the glossary of termbase entries found in the text, is not needed either: the project
termbase **is** the job's glossary, and the Termbase tab already exports it whole (TBX, TBX 2008, Excel, CSV).

## Goals

- No Job tab, route, screen, endpoint or docs.
- Validate (step 4) stays the only screen that takes a text from outside the project, unchanged in behaviour.
- Saved Job reports are removed from existing databases.

## Non-goals

- No "only terms in the Source documents" option on the Termbase export (decided: whole termbase is enough).
- No rename of the `job_reports` table or `/api/reports` routes (shared with Validate; a rename buys nothing).
- No change to Keyness, N-grams, Candidates or the `in_termbase` flags.

## Anti-goals

- Breaking Validate: saving, listing, reopening, xlsx export and deleting validation reports must keep working.
- Leaving dead code reachable only from the removed screen.

## Approaches

1. Hide the tab (`HIDDEN_TABS`). One line, reversible, but leaves the screen, endpoint, module and stored reports
   as dead weight and the docs describing an unreachable feature.
2. Remove the screen, keep the backend. Leaves an endpoint nothing calls.
3. **Remove fully (chosen).** Screen, route, nav, strings, tests, endpoint, Job-only report code, and stored Job
   reports. Git history keeps it recoverable.

## Design

**Frontend**
- Delete `screens/Job.svelte`, `tests/Job.test.ts`.
- `lib/routes.ts`: drop `'job'` from `ScreenId` and the screen list. `lib/nav.ts`: `SOURCE_TOOLS = EXPLORE`;
  drop `'job'` from `SCOPE_SCREENS`. Wherever the router mounts screens, drop Job.
- `lib/analysis.svelte.ts`: keep `reportRun` (Validate uses it); remove the `analysis` instance. Remove the
  Job report types (`JobReport`, `JobGap`, `JobKeyTerm`, `JobKnownTerm`, `JobPhrase`, …) from `lib/types.ts`
  unless Validate uses one (then keep that one, or rename it if the name misleads).
- `lib/locales/*`: remove `nav.job`, `job.*` keys not used by Validate. Validate copy that refers to Job ("the same
  formats … as Job", "the same override as Job") is reworded to stand alone; any `job.*` key Validate reuses is
  renamed into its own namespace.
- Any reset that clears "the Job and Validate reports" on side/project change keeps only Validate's.
- Tests: update `nav.test.ts`, `router.test.ts`, `TabStrip.test.ts`, `PageHeader.test.ts`, `ReadyHints.test.ts`,
  `Concordance.test.ts` (it navigates to `job`: point it at another Source tool). E2E: delete the Job test in
  `flows.spec.ts`; in `reports.spec.ts` replace the Job report case with the same save/reload/reopen/xlsx/delete
  case for a validation report if none exists yet, else delete it. `visual-refresh.spec.ts`: drop Job shots.

**Backend**
- `main.py`: remove `POST /api/corpora/{id}/analyse-job`, `_JOB_SECTIONS` and the `section=` CSV/JSON branch of
  the result route (Job-only). `GET /api/corpora/{id}/reports` keeps working for `kind=validation`; its default
  becomes `validation` (or the parameter is dropped if validation is the only kind left — builder's call, keep
  the frontend call working).
- `jobanalysis.py`: move `repeated_phrases` (and what it needs) into `validation.py`, its only remaining user,
  then delete the module and `tests/test_jobanalysis.py`.
- `segmentlookup.leverage`: only Job calls it; remove it and its tests.
- `jobreports.py`: keep the validation path (save, listing, get, delete, `_validation_xlsx`); remove the Job xlsx
  writer, `_known`, text-keeping for Job, and the `job` default kind.
- `db.py`: append migration **v20**: `DELETE FROM job_reports WHERE COALESCE(json_extract(params, '$.kind'), 'job') = 'job';`
  Never edit earlier migrations. Add a migration test (Job rows gone, validation rows kept).
- Tests: `test_jobreports.py` keeps/rewrites only validation cases; it must stop importing from
  `test_jobanalysis`. `test_candidates.py` imports `report` from `test_jobanalysis` to check `in_termbase` on Job
  gaps: rewrite those assertions against an endpoint that still carries the flag (e.g. Frequency or
  `term-status`) so the coverage of the flag survives.

**Docs**
- Delete `docs/job-analysis.md`. Update `getting-started.md`, `interface.md`, `termbase.md`, `validate.md`,
  `aligned-texts.md`, `base-corpora.md` to drop Job (keep the Termbase export as the way to get a glossary).
  Leave dated specs/plans under `docs/superpowers/` as historical records.

## Left to the builder

- Exact list of frontend locale keys to delete (grep each `job.*` key for other users).
- Whether `kind` stays a parameter on the reports listing.
- Whether a validation e2e for saved reports already exists.
