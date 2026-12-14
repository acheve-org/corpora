# Domain Verdict Popover Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clicking a translation's Domain verdict opens a popover that explains it with the figures behind it.

**Architecture:** `translations.compare` adds `base_per_million` to each row. `ConceptTranslations.svelte` turns the verdict chip into a button and renders one `VerdictPopover.svelte` outside the table's scrolling box. The footnote under the table goes away.

**Tech Stack:** Python/FastAPI, pytest; Svelte 5, Vitest, Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-14-verdict-popover-design.md`

## Global Constraints

- The verdict calculation does not change.
- `base_per_million`: 2 decimals for `domain` / `general`, otherwise `null`. It is not stored in a translation's evidence.
- Opens on click, never on hover only. Closes on Esc, outside click and focus leaving. One open at a time.
- UI strings are English only, in `frontend/src/lib/locales/en.ts`.
- Work on branch `verdict-popover`, not on `main`.

## Review Focus

- Esc with the popover open: closes only the popover, not the concept panel (Task 2 test).
- Keyboard user tabs away from the open verdict: the popover closes (Task 2 test).
- A base frequency above zero that rounds to 0: shows "< 0.1", a true zero shows "0" (Tasks 1 and 2).
- The translation is removed or the concept changes while its popover is open: no orphan popover (Task 2 test).
- Narrow panel or horizontally scrolled table: the popover is not clipped and does not stay detached from its chip (manual check in Task 2).

---

### Task 1: The server sends the base corpus frequency

**Files:**
- Modify: `src/corpora/translations.py` (`compare`)
- Modify: `frontend/src/lib/types.ts` (`CompareRow`)
- Test: `tests/test_translations.py`

**Interfaces:**
- Produces: each `/api/projects/{id}/compare` row has `base_per_million`; in TypeScript `base_per_million: number | null`.

- [ ] **Step 1: Create the branch and commit the design and plan**

```bash
git switch -c verdict-popover
git add docs/superpowers
git commit -m "Design and plan: explain the Domain verdict in a popover"
```

- [ ] **Step 2: Write the failing assertions**

Extend `test_compare_domain_vs_general`:

```python
    base_id = it_base_corpus(client)
    ...
    size = next(c["tokens"] for c in client.get("/api/references").json() if c["id"] == base_id)
    # "sedia" is in the base corpus; `n` is its count in IT_BASE_SENTENCES, read from the fixture
    assert rows[1]["base_per_million"] == round(n * 1e6 / size, 2)
    assert rows[0]["base_per_million"] is not None
```

Add `assert rows[0]["base_per_million"] is None and rows[1]["base_per_million"] is None` to `test_compare_without_base_corpus_says_so` (covers `no base corpus` and `not found`). In the test that asserts a `not counted` row, add `assert row["base_per_million"] is None`.

- [ ] **Step 3: Run `uv run pytest tests/test_translations.py -k compare -v`**

Expected: FAIL with `KeyError: 'base_per_million'`.

- [ ] **Step 4: Add the field**

In `compare`, set it from `ref_hits * 1e6 / ref_size` only in the branch that searches the base corpus. In that case a non-zero `ref_hits` must not round to `0.0`: use `max(round(value, 2), 0.01)`. Mention the field in the docstring. Add `base_per_million: number | null` to `CompareRow` with a one-line doc comment.

- [ ] **Step 5: Run `uv run pytest` and `uv run ruff check .`**

Expected: all pass, including the test that pins the evidence keys.

- [ ] **Step 6: Commit**

```bash
git add src/corpora/translations.py frontend/src/lib/types.ts tests/test_translations.py
git commit -m "Compare: send the base corpus frequency with each translation"
```

---

### Task 2: The verdict popover

**Files:**
- Create: `frontend/src/lib/ui/VerdictPopover.svelte`
- Modify: `frontend/src/lib/ui/ConceptTranslations.svelte`
- Modify: `frontend/src/lib/locales/en.ts`
- Test: `frontend/tests/ConceptPanel.test.ts`

**Interfaces:**
- Consumes: `CompareRow.base_per_million: number | null`, `CompareRow.per_million: number`, `dismiss` from `./dismiss`.
- Produces: `VerdictPopover` props `{ id: string; row: CompareRow; language: string; trigger: HTMLElement; onclose(): void }`.

**Copy (exact):**

| Key | Text |
|---|---|
| `tr.why.label` | `{verdict}: why, for {term}` |
| `tr.why.domain` | `More frequent here than in general {language}.` |
| `tr.why.general` | `Not clearly more frequent here than in general {language}. With few hits there may be too little to tell.` |
| `tr.why.notFound` | `Not found in the target documents, so there is nothing to compare.` |
| `tr.why.noBase` | `{language} has no base corpus to compare with.` |
| `tr.why.notCounted` | `The search could not be run (too many words, or it took too long).` |
| `tr.why.target` | `Your target documents` |
| `tr.why.base` | `Base corpus` |
| `tr.why.perMillion` | `{n} per million` |
| `colhelp.ctHits` | `Occurrences in the Target documents · occurrences per million words. Counts include inflected forms.` |

Figures: `domain` and `general` show both; `no base corpus` shows the target only; `not found` and `not counted` show none. Format with `fmt`; a base value above 0 and below 0.1 shows as `< 0.1`.

- [ ] **Step 1: Write the failing tests**

Give `MEASURE` rows a `base_per_million`: `protezione` 3, `assicurazioni` 0.01, the others `null` (`big-wall`: 0). Replace the footnote assertion with `expect(panel()).not.toHaveTextContent('(base corpus)')`. Add, with `why = (verdict, term) => within(table()).getByRole('button', { name: `${verdict}: why, for ${term}` })`:

- `explains a verdict with the figures behind it`: click `why('domain', 'protezione')`; it has `aria-expanded="true"`; the popover (`getByRole('note')`) has `More frequent here than in general`, `120.5 per million`, `3 per million`. Click `why('general', 'assicurazioni')`: exactly one note, with `Not clearly more frequent` and `< 0.1 per million`.
- `shows no figures where there is nothing to compare`: for `sos*` (`not found`) and the seven-word term (`not counted`), the note has its text and no `per million`.
- `closes the popover on Escape, outside press and focus leaving, keeping the panel`: after each, `queryByRole('note')` is null; after Escape the panel heading is still there and the chip has focus. Focus leaving: `why(...).focus()` then `box().focus()`.
- `drops the popover with its translation`: open it, click `Remove protezione`, no note remains.
- A `no base corpus` case (own `MEASURE` entry and row): the note has the target figure and no `Base corpus` line.

- [ ] **Step 2: Run `cd frontend && npx vitest run tests/ConceptPanel.test.ts`**

Expected: the new tests FAIL (no button named `domain: why, for protezione`).

- [ ] **Step 3: Implement**

- In `ConceptTranslations.svelte`, the chip becomes `<button type="button" class="verdict …">` keeping the visible text and colours, with `aria-label`, `aria-expanded`, and `aria-describedby` set to the popover id while open. State: the key of the open verdict plus its button; clicking the open one closes it.
- Wrap `.scroll` in a `position: relative` div and render the popover as its sibling, so the table's overflow cannot clip it. Place it under the chip from the two `getBoundingClientRect()`s, kept within the wrapper's width. Close it when `.scroll` scrolls.
- Render it only while its key is among the concept's translations and has a measured row.
- `VerdictPopover.svelte`: `role="note"`, `use:dismiss={{ close: onclose, trigger }}`, styled like the popover in `AppMenu.svelte`.
- Escape must call `preventDefault()` (the Termbase page closes the panel on an unhandled Escape). Focus stays on the chip, so also close when the chip loses focus to something outside the popover.
- Delete `tr.footnote` and its paragraph; update `colhelp.ctHits`.

- [ ] **Step 4: Run `cd frontend && npm test && npm run lint && npm run check`**

Expected: all pass.

- [ ] **Step 5: Look at it in the running app**

With the app running on a project that has a base corpus: open a verdict in a wide and a narrow window, on the last row, and after scrolling the table sideways. The popover is fully visible and next to its chip in both themes.

- [ ] **Step 6: Commit**

```bash
git add frontend/src frontend/tests
git commit -m "Termbase panel: explain each Domain verdict where it is shown"
```
