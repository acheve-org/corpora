# Edit a document's text and re-index it

## Intent
An imported document (typically a PDF) can carry noisy words the import cleaning missed. The user wants to find
them (plain text or regular expression), remove or replace them, fix things by hand, and re-index the document so
search, concordances and counts see the cleaned text.

## Goals
- Edit the stored text of one document from the reader.
- Find/replace bar: plain or regex, match case, whole word, live match count with highlights, next/previous,
  replace one, replace all. An empty replacement removes the matches.
- Free typing in the text.
- **Save & re-index**: store the text, then rebuild the document's tokens as a background job with progress.
- **Revert**: the text before the last saved edit is kept, so one revert undoes a bad replace-all.

## Non-goals
- Editing many documents at once, or corpus-wide find/replace.
- An edit history beyond one step.

## Anti-goals
- Breaking the line pairing of aligned documents.
- Silently making a document identical to another one in the corpus.

## Constraints
- `documents.text` is the source of truth; `importer.reannotate_document` rebuilds tokens (and segments) from it.
- On save, `text_hash` and `fingerprint` must be recomputed and the text normalized (`ingest.normalize_text`).
- Aligned (segmented) documents: edits must keep the line count; the save is refused otherwise.
- A save that makes the text identical to another document in the corpus is refused (409, `duplicate`).
- Too-short / too-large text is refused with the same limits as import.

## Approaches
1. **Client-side editor, server saves the final text** (picked): instant preview, hand edits possible, one simple
   endpoint.
2. Server-side find/replace operations: slower preview, no hand edits.
3. Re-import the file with extra cleaning rules: loses metadata and links, doesn't handle one-off noise.

## Design
- DB: `documents.prev_text` (nullable) holds the text before the last saved edit.
- `POST /api/documents/{id}/text {text}` validates, stores (old text → `prev_text`), submits a re-index job,
  returns `{job_id}`. `POST /api/documents/{id}/revert` swaps back `prev_text` and re-indexes the same way.
  `GET /api/documents/{id}` exposes `can_revert`.
- UI: an **Edit text** button in the reader opens a full-screen editor (textarea + find/replace bar); Save &
  re-index follows the job and reloads the reader when it finishes.

## Left to the builder
Exact layout of the editor, i18n strings (en/es/it), how the job progress is shown (reuse existing job UI).
