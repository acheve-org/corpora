# Translation rows open their own lines: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Each translation in the term panel has a Lines button that opens its lines under its row.

**Architecture:** `ConceptTranslations.svelte` swaps the single `shownKey` for a set of open keys and renders `TranslationLines` in an extra table row. `TranslationLines.svelte` gets an `inline` prop that hides its heading visually.

**Tech Stack:** Svelte 5, Vitest with Testing Library, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-11-translation-lines-rows-design.md`

## Global Constraints

- Button: visible text from new key `tr.linesButton` (en "Lines", es "Líneas", it "Righe"), accessible name `tr.lines` with the term, `aria-expanded`.
- Button only when the translation was measured with hits > 0.
- `tr.linesHint` is removed from all three locales.
- The translation's name is plain text and keeps class `cname` (contrast test).
- The "By translation" view does not change.

## Review Focus

- Closing every row, then a reload that measures again: all stay closed.
- A second row open, then a translation added: both stay open.
- Narrow layout: the lines take the full width under their translation.
- Wide layout: opening a row does not make the table scroll sideways.

### Task 1: Rows that open

**Files:** `frontend/src/lib/ui/ConceptTranslations.svelte`, `frontend/src/lib/ui/TranslationLines.svelte`, `frontend/src/lib/locales/{en,es,it}.ts`, `frontend/src/lib/translations.svelte.ts` (comment), `frontend/tests/ConceptPanel.test.ts`, `frontend/e2e/translations.spec.ts`, `docs/termbase.md`

**Interfaces:** `TranslationLines` props gain `inline?: boolean` (default false).

- [ ] Tests in `ConceptPanel.test.ts`: `rowOf` finds a row by its `.cname` text; default open row; two open at once; close all and add a translation, still closed; added translation keeps open rows; no button when not found.
- [ ] Run `npx vitest run tests/ConceptPanel.test.ts`: new tests fail.
- [ ] Implement; run again: all pass.
- [ ] Update e2e assertion and docs.
- [ ] `npm test`, `npm run check`, `npm run lint`, e2e `translations.spec.ts`: all pass.
- [ ] Look at the real screen, wide and narrow. Commit.
