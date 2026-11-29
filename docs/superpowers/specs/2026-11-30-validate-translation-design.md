# Validate a translation against the termbase and the target corpus — design (piece 3)

## Intent

The translator has translated a source text, usually in their own CAT tool or editor, and wants to check that the
translation uses the **domain language**. That means two things:
- it uses the translations settled in the termbase
- it reads the way the target reference documents do

The motivating error: "pies de gato" (climbing shoes) translated as *ramponi* (crampons) in a free-climbing text.
*Ramponi* is common alpine Italian, so a corpus check alone would not catch it. The termbase does: pies de gato →
*scarpette* (approved).

The comparison is **document to document**, not sentence by sentence. Source and translation often differ in
sentence count, because one language says in one sentence what the other says in two. Sentence-level work belongs
in a CAT tool.

Roadmap context:
- Piece 1: the project has a language pair and Source/Target sides.
- Piece 2: the Translations bench, where termbase entries get approved, admitted and forbidden translations with
  evidence.
- Piece 4: the rail organised around the flow.

## Goals

- A **Validate** screen in the Job area. Its input is the source text and a translation:
  - **Source text:** either a whole document from the project's Source side, or a pasted passage (for a partial
    translation).
  - **Translation:** uploaded or pasted.
- **Termbase check:** one row per termbase entry whose source term occurs in the source text. Each row shows:
  - the source count
  - the approved translation and its count in the translation
  - the other variants found, with their status and counts
  - a flag
  
  Clicking a row shows where those translations occur in the translated text.
- **Corpus evidence:** words and short phrases of the translation that are rare or absent in the Target
  documents.
- The texts are **analysed and forgotten**. An optional **Save report** keeps the findings only.

## Non-goals

- Sentence or segment alignment of source and translation.
- Storing translations, or adding them to any corpus. The Target corpus must stay independent evidence.
- Bringing back aligned texts, translation memories, Equivalents or Segment lookup. They stay hidden.
- Fixing the translation. The screen points; the translator edits in their own tool.
- Detecting wrong terms that are not in the termbase. Only the corpus-evidence layer may hint at those.

## Anti-goals

- Presenting a flag as an error. Counts drift with rephrasing and pronouns, so the report says "look here", never
  "wrong".
- Keeping client text by accident. Nothing is stored unless the translator presses *Save report*, and even then
  only the findings are stored.
- Noise from partial translations. A pasted source passage exists for exactly that case.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | A new **Validate** screen in the Job area. It shares the background-job and saved-report mechanism with Job. | It has its own clear purpose and reuses the term matching, Job's gap calculation and saved reports. Cost: one screen and one backend module. |
| B | A "validate a translation" mode inside the Job screen | The least new UI, but it mixes *before translating* and *after translating* in one screen with different inputs. |
| C | Extend Check text with "compare with a source" | The smallest change, but Check text is for short fragments, with no files and no reports. |

The user chose A and approved the mockup.

## Decided

### Input

- **Source text:**
  - **Whole document** (default): a select listing the live documents of the project's Source side.
  - **Pasted passage:** a text area, for when only part of the document was translated. The passage is
    analysed and forgotten like the translation.
- **Translation:** upload (DOCX, PDF, TXT, HTML, the same formats and limits as the Job screen) or paste. It must
  be in the project's target language. The existing language check applies, with the same "analyse even if the
  language looks wrong" override as Job.
- **Privacy note:** a line under the form reads: "The translation is analysed and then forgotten. Only a saved
  report is kept."
- **Running:** *Validate* runs as a background job, like Job analysis, with progress in the status bar.

### Termbase check

- **Scope:** the live termbase entries (concepts) of the project whose source term, or any source synonym,
  occurs in the source text. Matching uses the existing term matching (`termhits`): word forms or lemmas,
  single words or phrases.
- **One row per concept**, with these columns:
  - **Source term** (the first source term of the concept) and its count in the source text. Synonyms are
    counted together.
  - **Approved:** each approved translation with its count in the translation. Usually there is one.
  - **Other variants found:** every other translation of the concept (admitted, superseded, forbidden,
    candidate) that occurs in the translation, with status and count. Variants with 0 occurrences are not
    listed.
  - **Flag:** one of the four below.
- **Flags** (*my call*), in priority order; a row gets the first that applies:
  1. `forbidden used`: a forbidden translation occurs at least once.
  2. `missing`: the concept has an approved translation and no approved translation occurs at all.
  3. `mixed`: an approved translation occurs **and** another non-forbidden variant occurs too.
  4. `as expected`: none of the above.
- **Entries without an approved translation:** they get the status `not settled` instead of a flag, with a link
  that opens the entry on the Translations bench (`#/translations?concept=<id>`). They are never counted as
  flagged.
- **A translation shared by two concepts** (*my call*). Say *corda* is approved for one concept and admitted for
  another, and both occur in the source. Each occurrence counts for every concept it is a translation of. But a
  variant that is the **approved** translation of another concept found in the source does not make a row
  `mixed`: it is probably the other concept's correct term, so it is listed without effect on the flag.
- **Counts never set a flag by themselves.** Five source occurrences and two translated ones is not a flag:
  rephrasing and pronouns make that normal.
- **Filter:** *Flagged* (default: the three warning flags) or *All*, the latter including `as expected` and
  `not settled`. **Order:** flagged rows first (forbidden used, missing, mixed), then by source count, highest
  first.
- **Summary chips:** one chip per flag kind with its count, shown above the table, for example "2 missing ·
  1 forbidden used · 1 mixed · 9 as expected".
- **Footnote:** "Counts are for the whole document and won't match exactly (rephrasing, pronouns). A flag is
  something to look at, not a verdict."

### The translation, highlighted

- Clicking a row shows the translation's paragraphs that contain any translation of that concept:
  - approved translations marked as termbase hits (green)
  - forbidden translations struck through (red)
  - other variants underlined
- This reuses the Check text marking (`termhits.check`) and its colours.
- **No row selected:** the panel shows a hint, and the text itself is not shown.
- **Where the text lives:** only in the browser for the current session. The report keeps it in memory, like
  Job, until the screen is left or the corpus changes.

### Corpus evidence

- **Purpose:** content words and 2–4-word phrases of the translation with little or no evidence in the project's
  **Target** corpus. This reuses Job analysis's *gaps* and *repeated phrases* logic, with the Target corpus as
  the reference.
- **Selection** (*my call*):
  - Skip stopwords, numbers and proper nouns (`PROPN`).
  - Skip any word or phrase that is a translation (any status) in the project's termbase. Those are judged by
    the termbase check, so the two layers never contradict each other: a correct *scarpette* that happens to be
    rare in the corpus is not listed.
  - **Words:** corpus frequency (lemma) at most 1.
  - **Phrases:** only 2–4-word phrases that occur **at least twice in the translation** (as in Job's repeated
    phrases), with no stopword at either edge and 0 occurrences as a phrase in the Target corpus. A phrase
    containing a word already listed as not found is dropped, so it is not reported twice.
  - At most 25 items, least evidence first, then by order of first appearance in the translation.
- **Columns:** the word or phrase, Target hits with the number of documents (or 0), and a note: "not found as a
  phrase", "not found" or "rare".
- **Both sides always exist.** Every project has both its Source and Target corpus (piece 1: created with the
  project, and they cannot be removed on their own). So "no Target corpus" can't happen; an empty one can.
- **Empty Target side:** the section says so ("Add target documents to check the wording"), and no list is
  shown.

### Saved report

- *Save report* stores:
  - the findings: summary counts, the termbase rows, the corpus evidence list
  - the source label: the document title, or "pasted passage, N words"
  - the translation's file name or "pasted text"
  - the date
- **No text is stored**, neither source nor translation. Unlike Job, there is no "keep the text" option.
- **Storage** (*my call*): the existing `job_reports` table, with `corpus_id` = the project's Source corpus and
  `params.kind = "validation"`. The Job screen's saved-report list shows only Job reports, and Validate's list
  shows only validation reports.
- **Reopening a saved report** shows its tables. The highlighted-text panel says the text was not kept.
- **Export:** the existing Excel export of reports gains a validation layout: a Summary sheet, *Termbase check*
  and *Corpus evidence*. It is the same `?format=xlsx` mechanism.

### API

- `POST /api/projects/{id}/validate`: multipart with:
  - `source_doc_id` **or** `source_text`, exactly one
  - `file` **or** `text` for the translation
  - `force_lang`
  
  It returns a background job id, like `analyse-job`. Errors:
  - 400 when both or neither of a pair is given
  - 404 for a document not on the project's Source side
  - 404 for a trashed project
- `GET /api/jobs/{id}/result`: the existing endpoint, returning the validation payload:
  - `{summary, rows, evidence, source_label, translation_label, highlights}`
  - `highlights` holds the paragraphs with marks per concept, in the same offset format as Check text. It is
    returned in the result only and never stored.
- **Saving, listing, opening, deleting and exporting:** the existing `/api/jobs/{id}/report` and saved-report
  endpoints, filtered by `kind`.

### UI placement

- **Job area:** the tabs become *Job* and *Validate*. Piece 4 reorganises the rail.
- **Shared parts:** the context header and the document filter pill do not apply to Validate. The source is
  chosen explicitly, so the filter is hidden on this screen.
- **Languages:** all strings go in en, es and it.

## Left to the builder

- How `termhits` is used for whole documents (it is built for segments and has a 20,000-character limit for
  Check text). Validation needs whole documents up to the Job screen's limits: add a document-level entry point
  rather than raising the Check text limit.
- How the counts by concept and variant are gathered from the term matches.
- Paragraph splitting for the highlight panel. The paragraphs as extracted by `ingest` are fine.
- Tests:
  - pytest for the endpoint, flags (each kind, priority, `not settled`), a pasted passage, the corpus-evidence
    selection, and saved-report storage with no text
  - Vitest for the screen
  - one Playwright flow: a source doc with "pies de gato", a translation with *ramponi*, the termbase with
    scarpette approved and ramponi forbidden → `forbidden used`, then the highlight
