# Edit Document Text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Edit a document's stored text from the reader (find/replace with plain text or regex, hand edits), then save and re-index it, with a one-step revert.

**Architecture:** A pure backend module `src/corpora/textedit.py` validates and stores new text (keeping the old one in `documents.prev_text`), and two endpoints submit a `reannotate` job that rebuilds the tokens through the existing `importer.reannotate_document`. The frontend gets a pure find/replace helper (`frontend/src/lib/textEdit.ts`) and an editor screen opened from the reader.

**Tech Stack:** Python 3 / FastAPI / SQLite (pytest), Svelte 5 + TypeScript (vitest, Playwright).

**Spec:** `docs/superpowers/specs/2026-12-01-edit-document-text-design.md`

## Global Constraints

- Text is normalized with `ingest.normalize_text` before every check and store.
- Length limits are the import ones: `importer.MIN_CHARS` ("Text is too short", 400) and `ingest.MAX_TEXT_CHARS` (413, code `too_large`).
- A text identical (same `text_hash`) to another document of the same corpus is refused: 409, code `duplicate`.
- Aligned (segmented) documents: a new text with a different number of lines (`text.split("\n")`) is refused: 400, code `line_count`.
- Saving identical text (after normalization) is a no-op: 200 `{"job_id": null}`, `prev_text` untouched.
- Every new UI string exists in `en.ts`, `es.ts` and `it.ts` (the `types.ts` key list must type-check).
- Only live documents (not trashed, live corpus) can be edited: 404 otherwise.

## Review Focus

- An invalid regex typed in the find box: no crash, the box shows "Invalid regular expression" and Replace buttons are disabled.
- A regex that matches the empty string (`^`, `\s*`): replace all must terminate and not insert at every position forever; zero-length matches are skipped.
- Leaving the editor with unsaved changes (Cancel, navigation): asks before discarding.
- Revert twice in a row: the second revert swaps back (prev ↔ text), never loses either text.
- Saving while a re-index of the same document is still running: the endpoint still accepts (jobs run one at a time on the single worker, so the last save wins); the editor disables Save while its own job runs.

---

### Task 1: Backend: store edited text, revert, re-index endpoints

**Files:**
- Create: `src/corpora/textedit.py`
- Modify: `src/corpora/db.py` (add `_V19`, register it in `MIGRATIONS`)
- Modify: `src/corpora/main.py` (two endpoints after `delete_document`; `get_document` adds `can_revert` and drops `prev_text`)
- Test: `tests/test_textedit.py`

**Interfaces:**
- Produces:
  - `textedit.set_text(conn, doc_id: int, text: str) -> bool`: validates, moves the current text to `prev_text`, stores the new text, `text_hash` (same digest formula as `importer.add_document`) and `fingerprint` (`dedup.sketch`). Returns False when the text did not change. Raises `LookupError` for a missing doc and `importer.ImportRejected` for the refusals in Global Constraints.
  - `textedit.revert(conn, doc_id: int) -> None`: swaps `text` and `prev_text` (and recomputes hash and fingerprint). Raises `LookupError` when there is no `prev_text`. The same duplicate check applies.
  - `POST /api/documents/{doc_id}/text` body `{"text": str}` → 202 `{"job_id": int}` or 200 `{"job_id": null}`.
  - `POST /api/documents/{doc_id}/revert` → 202 `{"job_id": int}`; 404 when the document is missing or has nothing to revert.
  - `GET /api/documents/{doc_id}` gains `"can_revert": bool` and never returns `prev_text`.
  - The job: `importer.submit(corpus_id, "reannotate", title, work)` where `work` opens `db.session()` and calls `importer.reannotate_document(conn, doc_id, job.set_progress)`, returning `{"updated": 1}`.
- Migration `_V19`: `ALTER TABLE documents ADD COLUMN prev_text TEXT;`

- [ ] **Step 1: Write the failing tests** in `tests/test_textedit.py` (reuse `make_corpus`, `wait_for_jobs` from `tests/test_api.py`; import an es document with a noisy word, e.g. text containing "RUIDOXYZ" three times):
  - `test_edit_removes_word_and_reindexes`: POST text without "RUIDOXYZ" → 202; after `wait_for_jobs`, the job is `done`, `GET /api/corpora/{cid}/concordance?q=RUIDOXYZ` returns no lines, a word still in the text still has hits, and `GET /api/documents/{id}` has `can_revert is True` and no `prev_text` key.
  - `test_revert_restores_previous_text`: after an edit, POST revert → 202; once done, the concordance finds "RUIDOXYZ" again; a second revert brings the edited text back.
  - `test_unchanged_text_is_a_noop`: POST the same text (with extra trailing whitespace) → 200 `{"job_id": None}`; `can_revert is False`.
  - `test_refusals`: too short → 400; identical to a second document of the corpus → 409 with `code == "duplicate"`; unknown id → 404; revert with nothing to revert → 404.
  - `test_aligned_document_keeps_line_count`: on an aligned document (use `import_tmx`/`tmx` from `tests/test_parallel.py`), changing a word in one line → 202; removing a line → 400 with `code == "line_count"`.
  - Add to `tests/test_migrations.py`'s existing pattern if it checks the schema version: the version is 19.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_textedit.py -q`
Expected: FAIL (404s from the missing endpoints).

- [ ] **Step 3: Add the migration, `textedit.py` and the endpoints.** Map `ImportRejected` to `HTTPException(exc.status, {"message":..., "code":...})` the same way the existing document-import endpoint does (check how `main.py` reports `ImportRejected` and match it). The aligned check compares the line count of the normalized new text with the stored one.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_textedit.py tests/test_migrations.py tests/test_api.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/corpora/textedit.py src/corpora/db.py src/corpora/main.py tests/test_textedit.py tests/test_migrations.py
git commit -m "Edit a document's text and re-index it (API)"
```

### Task 2: Frontend: find/replace helper

**Files:**
- Create: `frontend/src/lib/textEdit.ts`
- Test: `frontend/tests/textEdit.test.ts`

**Interfaces:**
- Produces:
  - `type FindOptions = { regex: boolean; matchCase: boolean; wholeWord: boolean }`
  - `buildPattern(query: string, opts: FindOptions): RegExp | null | 'invalid'`: `null` for an empty query, `'invalid'` for a regex that does not compile. Always flags `g` and `u`, plus `i` unless `matchCase`. Plain text is escaped. `wholeWord` wraps in `(?<![\p{L}\p{N}_])(?:…)(?![\p{L}\p{N}_])`.
  - `findAll(text: string, re: RegExp): { start: number; end: number }[]`: skips zero-length matches (advances `lastIndex` by one).
  - `replaceAll(text: string, re: RegExp, replacement: string): { text: string; count: number }`: regex mode supports `$1` / `$&` (native `String.replace` semantics). Plain mode passes the replacement literally (escape `$` as `$$`). Zero-length matches are left alone.
  - `replaceAt(text: string, match: { start: number; end: number }, re: RegExp, replacement: string): string`: replaces only that match, with the same replacement semantics.

- [ ] **Step 1: Write the failing tests:**
  - plain, case-insensitive: `findAll('Foo foo FOO', buildPattern('foo', {regex:false,matchCase:false,wholeWord:false}))` has length 3; with `matchCase` it has 1.
  - plain escapes specials: `buildPattern('a.b', plain)` finds nothing in `'axb'`, and finds one in `'a.b'`.
  - whole word: `'cat catalog cat.'` with `cat` whole-word → 2 matches; it works with accents: `'él élan'` with `él` → 1.
  - regex groups: `replaceAll('2024-05', /(\d+)-(\d+)/gu, '$2/$1').text === '05/2024'`.
  - plain replacement keeps `$`: replacing `x` with `$1` in plain mode gives the literal `$1`.
  - invalid regex: `buildPattern('(', {regex:true,...}) === 'invalid'`.
  - empty matches: `findAll('abc', buildPattern('x*', regexOpts))` is `[]` and `replaceAll` with the same returns count 0 and the text unchanged.
  - remove: `replaceAll('a NOISE b NOISE', pattern('NOISE'), '')` → `{ text: 'a  b ', count: 2 }`.
  - `replaceAt` replaces only the second of two matches.

- [ ] **Step 2: Run them to see them fail**

Run: `cd frontend && npx vitest run tests/textEdit.test.ts`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `frontend/src/lib/textEdit.ts`**

- [ ] **Step 4: Run them**

Run: `cd frontend && npx vitest run tests/textEdit.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/textEdit.ts frontend/tests/textEdit.test.ts
git commit -m "Find and replace helper for editing a document's text"
```

### Task 3: Frontend: the editor, opened from the reader

**Files:**
- Create: `frontend/src/screens/EditDocumentText.svelte`
- Modify: `frontend/src/screens/DocumentReader.svelte` (an **Edit text** button next to the existing edit/remove actions; a **Revert last edit** button when `can_revert`; renders the editor in place of the text while editing)
- Modify: `frontend/src/lib/types.ts` (`Doc` gains `text?: string; can_revert?: boolean` if absent)
- Modify: `frontend/src/lib/locales/{types,en,es,it}.ts`
- Test: `frontend/e2e/edit-text.spec.ts`

**Interfaces:**
- Consumes: Task 1 endpoints, Task 2 helpers, `watchJobs(corpusId, onDone, { started: true })` from `lib/jobs.svelte.ts`, `get`/`post` from `lib/api.ts`.
- Produces: `EditDocumentText.svelte` props `{ docId: number; corpusId: number; onclose: (saved: boolean) => void }`.

Behaviour:
- Loads the text with `GET /api/documents/{docId}` into a `<textarea>` (monospace, fills the reader's text area height).
- Find bar: find input, replace input, toggles **Regex**, **Match case**, **Whole word** (the square toggles style the app already uses), the status "{n} of {total}" / "No matches" / "Invalid regular expression", buttons **Previous**, **Next**, **Replace**, **Replace all**. Enter = next, Shift+Enter = previous. The current match is selected in the textarea (`setSelectionRange` + focus without stealing the find box focus: select then return focus) and scrolled into view.
- After **Replace all**, a message "Replaced {n}" (use `messages`).
- Footer: **Cancel** and **Save & re-index**. Save is disabled when the text is unchanged or a save is running. Cancel with changes asks with the existing `Dialog` ("Discard your changes?").
- Save: `POST /api/documents/{docId}/text`. On `{job_id: null}`, close. Otherwise show "Re-indexing…", `watchJobs(corpusId, …, {started:true})`, and on done call `onclose(true)`. The reader then reloads the document from block 0. API errors are shown inline with the server message.
- Revert (in the reader): asks with `Dialog` ("Revert to the text before your last edit?"), then POSTs revert and follows the job the same way.
- Strings (en; translate es/it): `edit.text` "Edit text", `edit.find` "Find", `edit.replace` "Replace with", `edit.regex` "Regex", `edit.matchCase` "Match case", `edit.wholeWord` "Whole word", `edit.invalid` "Invalid regular expression", `edit.prev` "Previous", `edit.next` "Next", `edit.replaceOne` "Replace", `edit.replaceAll` "Replace all", `edit.replaced` "Replaced {n}", `edit.save` "Save & re-index", `edit.saving` "Re-indexing…", `edit.discard` "Discard your changes?", `edit.revert` "Revert last edit", `edit.revertAsk` "Revert to the text before your last edit?". Reuse existing keys for Cancel and the match count where they exist.

- [ ] **Step 1: Write the failing e2e test** `frontend/e2e/edit-text.spec.ts` (follow `sources-reader.spec.ts`: `startProject`, `addDocuments` with `seed.txt`, open the reader):
  - Click **Edit text**, type `parque` in Find → status shows "1 of N" with N > 1.
  - Tick **Regex**, type `(` → "Invalid regular expression" and **Replace all** disabled.
  - Find `parque\s+eólico` regex, leave Replace empty, **Replace all** → "Replaced N"; **Save & re-index**; the reader comes back and `parque eólico` no longer appears in the text; **Revert last edit** → confirm → the phrase is back.

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npm run e2e -- edit-text.spec.ts`
Expected: FAIL (no "Edit text" button)

- [ ] **Step 3: Implement the editor, the reader changes, types and strings**

- [ ] **Step 4: Run checks and the test**

Run: `cd frontend && npm run check && npm run lint && npm test && npm run e2e -- edit-text.spec.ts sources-reader.spec.ts`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add frontend/src frontend/e2e/edit-text.spec.ts
git commit -m "Edit a document's text from the reader, with find and replace"
```
