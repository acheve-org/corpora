# Three-Step Rail, No Termbase Progress Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The rail becomes 1 Source texts, 2 Terminology, 3 Validate, and the job no longer tracks how much of the termbase is settled.

**Architecture:** Frontend only (Svelte 5). The step model lives in `frontend/src/lib/nav.ts`; the Overview screen and everything only it used are deleted, and `parse()` makes *Source texts* the default address. The progress store shrinks to what the rail's tree still needs.

**Tech Stack:** Svelte 5, TypeScript, Vitest + Testing Library, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-14-three-step-rail-design.md`

## Global Constraints

- Step names: **1 Source texts**, **2 Terminology**, **3 Validate**. Below 900 px the visible short labels are *Texts* and *Terms*; screen readers hear the full names.
- *Source texts* is ticked once the Source side has a document; *Terminology* and *Validate* are never ticked.
- The termbase screen keeps *{settled} of {total} settled* and *All* / *To settle (n)*. The server API does not change.
- No change to *Projects*, to the headings on *Sources*, or to the status bar and job progress bars.
- The step id `texts` stays; the step id `project` and the screen id `overview` are removed.
- Interface strings are English only, in `frontend/src/lib/locales/en.ts`.
- Work on a branch, not `main`. Every commit message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Commands run in `frontend/`.

## Review Focus

- `#/` opened while the remembered side is Target: shows the Source side's texts, not Target *Documents* (Task 1).
- Old `#/overview` bookmark, or one with params: opens *Source texts* on the Source side (Task 1).
- `#/` with no project: the *Choose a project* card, not an empty table (Task 1).
- Narrow rail: the first step shows *Texts* but is named *Source texts* (Task 1).
- Every entry settled: *Terminology* still shows its number, no tick (Task 2).

---

### Task 1: Three steps, no Overview

**Files:**
- Modify: `frontend/src/lib/nav.ts`, `routes.ts`, `router.svelte.ts`, `progress.svelte.ts`, `locales/en.ts`, `ui/Rail.svelte`, `ui/NavIcon.svelte`, `frontend/src/App.svelte`, `screens/Trash.svelte` (comment)
- Delete: `frontend/src/screens/Overview.svelte`, `frontend/tests/Overview.test.ts`
- Test: `frontend/tests/{nav,router,Rail,PageHeader,i18n,progress,Sources}.test.ts`, `frontend/e2e/{helpers,flow-rail.spec,translations.spec}.ts`

**Interfaces:**
- Produces: `type StepId = 'texts' | 'termbase' | 'validate' | 'settings'`; `Step { id; label: string; short?: string; n?: 1 | 2 | 3 }`; `progressStore` without `lastValidation`.

- [ ] **Step 1: Commit the spec and plan on a new branch**

```bash
git switch -c three-step-rail
git add docs/superpowers
git commit -m "Docs: design and plan for the three-step rail"
```

- [ ] **Step 2: Update the unit tests to the new model**

`nav.test.ts`:

```ts
it('the steps are Source texts, Terminology, Validate and Settings, numbered 1 to 3', () => {
  expect(STEPS.map((s) => s.id)).toEqual(['texts', 'termbase', 'validate', 'settings']);
  expect(STEPS.map((s) => s.n)).toEqual([1, 2, 3, undefined]);
});
```

Remove the `overview` and `project` assertions.

`router.test.ts`: replace the overview tests (bad hash, `#/overview`, `#/job`, `stepHref('project')`) with:

```ts
it.each(['', '#/', '#/nonsense', '#/job', '#/overview', '#/overview?x=1'])('%s opens the Source texts', async (hash) => {
  const { parse } = await import('../src/lib/routes');
  expect(parse(hash)).toEqual({ screen: 'sources', params: { side: 'source' } });
});
```

Beside the existing tests of the side following the address, add `'an empty address brings the working side back to Source'`: with the project's Target corpus current, `location.hash = '#/'` and `followRoute()` leave the Source corpus current.

`Sources.test.ts`: `'with no project, the default address offers to choose one'`: no current corpus, `corpusStore.loaded = true`, render, expect the link `Choose a project` and no table.

`Rail.test.ts`: titles `['Source texts', 'Terminology', 'Validate']`, numbers `['1', '2', '3']`; rename every `Texts` link to `Source texts`; drop the `Project` link; the tick test uses *Source texts* as the done step (`source_docs: 3`, name `Source texts done`). Add to `below 900px`:

```ts
it('narrow: step 1 shows Texts and is named Source texts', () => {
  render(Rail);
  const link = screen.getByRole('link', { name: 'Source texts' });
  expect(link.querySelector('.label')?.textContent?.trim()).toBe('Texts');
  expect(link.querySelector('.label')).toHaveAttribute('aria-hidden', 'true');
});
```

`PageHeader.test.ts`: the `sources` row's area is `'Source texts'`; delete the `overview` row. `i18n.test.ts`: the link's name is `'Source texts'`. `progress.test.ts`: delete the `project` `stepDone` test and every `lastValidation` / reports expectation; `reloadProgress` must request only `/api/projects/7/translations/progress`.

- [ ] **Step 3: Run the tests and see them fail**

Run: `npm test`
Expected: FAIL in nav, router, Rail, PageHeader, i18n and progress.

- [ ] **Step 4: Implement**

- `nav.ts`: `STEPS` as above, `texts` with `label: 'nav.step.texts'`, `short: 'nav.step.texts.short'`; `termbase` with `short: 'nav.step.termbase.short'`. Remove `project` from `FIXED_TABS`; `stepOf` falls back to `'texts'`.
- `routes.ts`: remove `'overview'`; `parse` returns `{ screen: 'sources', params: { side: 'source' } }` for an empty or unknown name (old `overview` included), ignoring its query.
- `en.ts`: `'nav.step.texts': 'Source texts'`, add `'nav.step.texts.short': 'Texts'`; delete `nav.step.project`, `nav.overview` and every `ov.*`.
- `Rail.svelte`: use the short label whenever `collapsed && s.short`. `NavIcon.svelte`: remove the `project` icon.
- `progress.svelte.ts`: remove `lastValidation`, the reports request and the `project` case of `stepDone`; update the header comment.
- Delete `Overview.svelte` and its test, and its import and entry in `App.svelte`. Fix the comments that name the Overview.

- [ ] **Step 5: Renumber what still says four steps**

Run: `grep -rnE "[Ss]tep[ -][1-4]|four steps|[Oo]verview" src tests e2e`
Update comments and test names to the new numbering (old 2 → 1, 3 → 2, 4 → 3).

- [ ] **Step 6: Update the e2e tests**

- `helpers.ts`: `Sources: 'Source texts'`, remove `Overview` from `STEP_OF`, `SINGLE = new Set(['Source texts'])`.
- `flow-rail.spec.ts`: the rail step is `Source texts`, accessible name `Source texts done`; delete the overview block at the end.
- `translations.spec.ts`: delete the overview block at the end.

- [ ] **Step 7: Verify**

Run: `npm test && npm run check && npm run lint && npm run e2e`
Expected: all pass, no errors. An e2e test that relied on `/` showing the Overview gets the *Source texts* expectation instead.

- [ ] **Step 8: Commit**

```bash
git add -A src tests e2e
git commit -m "Rail: three steps (Source texts, Terminology, Validate), Overview removed"
```

### Task 2: No termbase progress

**Files:**
- Modify: `frontend/src/lib/progress.svelte.ts`, `ui/Rail.svelte`, `ui/ContextHeader.svelte`, `ui/StepTree.svelte`, `frontend/src/screens/Termbase.svelte`, `screens/Trash.svelte` (comment)
- Test: `frontend/tests/{Rail,ContextHeader,StepTree,progress}.test.ts`, `frontend/tests/Trash.test.ts` (test name), `frontend/e2e/{translations,navigation}.spec.ts`, `e2e/helpers.ts` (comment)

**Interfaces:**
- Consumes: `progressStore` from Task 1.
- Produces: `progressStore: { total: number; used: string[]; loaded: boolean }`; `noteWorklist(project: number, total: number, used: string[]): void`.

- [ ] **Step 1: Update the tests**

`Rail.test.ts`, replace the three progress tests in `step marks`:

```ts
it('Terminology is never ticked and has no progress bar, however many entries there are', () => {
  // same project, corpus and store setup as the tick test, with total = 57
  render(Rail);
  const link = screen.getByRole('link', { name: 'Terminology' });
  expect(link.querySelector('[data-step-done]')).toBeNull();
  expect(link.querySelector('[data-step-n]')?.textContent?.trim()).toBe('2');
  expect(screen.queryByRole('progressbar')).toBeNull();
});
```

`ContextHeader.test.ts`: replace the `step-3 progress` block with one test: with `total = 57`, `loaded = true`, on `concordance` (Target) and on `termbase`, `queryByTestId('step-progress')` and `queryByText(/settled/)` are null.

`StepTree.test.ts`: the Termbase link is named `Terms & translations 57` (and `Terms & translations 2`); no `/` form; rename the test to "how many entries there are".

`progress.test.ts`: `stepDone('termbase')` is `false` with `total = 57`; store expectations lose `settled`; `noteWorklist` calls pass a number.

- [ ] **Step 2: Run the tests and see them fail**

Run: `npm test`
Expected: FAIL in Rail, ContextHeader, StepTree and progress.

- [ ] **Step 3: Implement**

- `progress.svelte.ts`: drop `settled`; new `noteWorklist` signature; `stepDone` has no `termbase` case (doc comment: only *Source texts* is ever done).
- `Termbase.svelte`: `noteWorklist(pid, worklist.total, …)`.
- `Rail.svelte`: remove the progress bar, `showProgress`, `progressText`, their CSS and the now unused imports.
- `ContextHeader.svelte`: remove the progress block, `showProgress`, its CSS, the unused imports and "the progress" from the phone comment.
- `StepTree.svelte`: the `entries` count is `total ? fmt(total) : null`.

- [ ] **Step 4: Update the e2e tests**

- `translations.spec.ts`: remove the header's `0 of 1 settled` / `1 of 1 settled` expectations; the rail step's name stays exactly `Terminology` before and after approval. The toolbar's own count is not the header's: leave any expectation on it.
- `navigation.spec.ts`: the phone test becomes "on a phone, step 2 leaves the project name readable": keep the name wider than 100 px and its right edge left of the *Settings* link; drop `step-progress`.
- `helpers.ts`: `railStep`'s comment mentions only "done".

- [ ] **Step 5: Verify**

Run: `npm test && npm run check && npm run lint && npm run e2e`
Expected: all pass, no errors.

- [ ] **Step 6: Commit**

```bash
git add -A src tests e2e
git commit -m "Termbase: no job-level progress (rail bar, header count, tick)"
```

### Task 3: Docs

**Files:**
- Modify: `README.md`, `docs/interface.md`, `docs/getting-started.md`, `docs/termbase.md`, and any other `docs/*.md` the grep below finds

- [ ] **Step 1: Rewrite for three steps**

- Rail, tabs, steps table and headings: 1 Source texts, 2 Terminology, 3 Validate; *Terminology* has no "done when".
- Delete the *Overview* section and row mentions; say an empty address opens *Source texts*.
- Creating a project is on *Settings* > *Projects*, before step 1, not a step.
- Remove the header's *settled* count and bar; the tree's *Terms & translations* shows the number of entries.
- Keep the termbase toolbar's *{settled} of {total} settled* in `termbase.md`.

- [ ] **Step 2: Verify**

Run (from the repo root): `grep -rnE "[Ss]tep[ -]?4|four steps|[Oo]verview|\*Texts\*|\*\*Project\.\*\*|settled/total" README.md docs/*.md`
Expected: only unrelated uses of the word "overview" (such as the README's development overview). Read each remaining "step 1/2/3" mention for the right number, and check that in-page anchors (`#step-3-terminology`) match the renamed headings.

- [ ] **Step 3: Commit**

```bash
git add README.md docs
git commit -m "Docs: the three-step rail"
```
