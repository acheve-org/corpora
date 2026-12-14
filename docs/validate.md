# Validate a translation

The **Validate** screen (step **3 Validate**) checks a finished translation against its source text. It answers two
questions:
- Does the translation use the translations settled in the termbase?
- Does it read the way the Target reference documents do?

Example: "pies de gato" (climbing shoes) translated as *ramponi* (crampons) in a free-climbing text. *Ramponi* is
common alpine Italian, so a corpus check alone would not catch it. The termbase does: pies de gato → *scarpette*
(approved), *ramponi* (forbidden).

The comparison is **document to document**, not sentence by sentence: source and translation often differ in
sentence count. Sentence-level work belongs in a CAT tool. The screen points at places to look; you edit the
translation in your own tool.

## Input

| Field | Content |
|---|---|
| Source text | **Whole document** (default): one of the live documents of the project's Source side. **Pasted passage**: the part of the source that was translated, for a partial translation. It must be in the project's source language, with the same language check and override as the translation. |
| Translation | Upload (DOCX, PDF, ODT, RTF, XLSX, CSV, TSV, XLIFF, SRT, VTT, TXT, Markdown, HTML; up to 25 MB, `MAX_UPLOAD_MB`) or paste. It must be in the project's target language. A language check applies; *analyse even if the language looks wrong* overrides it. |

*Validate* runs as a background job, with progress in the status bar. The document filter does not apply here:
the source is chosen explicitly.

**Partial translations:** validating half a translation against the whole source document reports every term of
the other half as `missing`. Paste the translated part of the source as a **pasted passage** instead.

## Termbase check

One row per termbase entry (concept) of the project whose source term, or any source synonym, occurs in the source
text. Matching is the termbase's usual one: word forms or lemmas, single words or phrases.

| Column | Content |
|---|---|
| Source term | The entry's first source term, and its count in the source (synonyms counted together). |
| Approved | Each approved translation with its count in the translation (a count of 0 is shown in red). |
| Other variants found | Every other translation of the entry (admitted, superseded, forbidden, candidate) that occurs in the translation, with its status and count. Variants with no occurrences are not listed. |
| Flag | See below. |

**Flags**, in priority order (a row gets the first that applies):
1. `forbidden used`: a forbidden translation occurs at least once.
2. `missing`: no approved translation occurs at all.
3. `mixed`: an approved translation occurs and another, non-forbidden variant occurs too.
4. `as expected`: none of the above.

- **`not settled`:** an entry with no approved translation gets this status instead of a flag. It links to the
  entry on *Terms & translations* (`#/termbase?concept=<id>`). It is never counted as flagged.
- **A translation shared by two entries** counts for each of them. But a variant that is the **approved**
  translation of another entry found in the source does not change the row's flag (it is probably that entry's
  correct term); it is listed with a note on hover.
- **A term inside a longer termbase term** is counted for the longer one only: when an approved translation occurs
  only inside a longer variant (for example *corda* inside *corda doppia*), the row shows `missing`.
- **Counts never set a flag by themselves.** Five occurrences in the source and two in the translation is normal:
  rephrasing and pronouns.

The table shows *Flagged* rows (the three warning flags) by default; *All* adds `as expected` and `not settled`.
Flagged rows come first, then by source count, highest first. Summary chips above the table count each flag, for
example "2 missing · 1 forbidden used · 1 mixed · 9 as expected".

> Counts are for the whole document and won't match exactly (rephrasing, pronouns). A flag is something to look
> at, not a verdict.

## The translation, highlighted

Click a row to see the paragraphs of the translation that contain any translation of that entry:
- approved translations underlined in green, as termbase hits
- forbidden translations struck through in red, with ⚠
- other variants with a dotted underline

These are the *Check text* marks and colours. With no row selected, the panel shows a hint, not the text. The text
lives only in the browser: the report stays while you visit other screens and switch between the project's Source
and Target sides, until you change project. A word that translates two entries is marked as each entry judges it
(it may be approved for one and forbidden for the other).

## Corpus evidence

Words and 2–4-word phrases of the translation with little or no evidence in the project's **Target** documents.

- Skipped: stopwords, numbers, proper nouns (and phrases containing one), and any word or phrase that is a translation (any status) in the
  project's termbase. Those are judged by the termbase check, so a correct *scarpette* that happens to be rare in
  the Target documents is not listed.
- **Words:** Target frequency (by lemma) of at most 1. Note *not found* or *rare*. A word inside a use of a multi-word
  termbase translation is left to the termbase check.
- **Phrases:** only phrases that occur **at least twice in the translation**, with no stopword at either edge, and
  0 occurrences as a phrase in the Target documents. Note *not found as a phrase*. A phrase containing a word
  already listed as not found is dropped.
- At most 25 items, least evidence first, then in order of first appearance in the translation. Phrase lookups
  stop once 25 phrases are listed (no later one could make the list), and at 500 at most.
- With an empty Target side the section reads "Add target documents to check the wording" and lists nothing.

## Privacy and saved reports

> The translation is analysed and then forgotten. Only a saved report is kept.

- Nothing is stored, and nothing is added to any corpus, unless you press *Save report*. The Target corpus stays
  independent evidence.
- *Save report* stores the **findings only**: the summary counts, the termbase rows, the corpus evidence, the source
  label (the document title, or "pasted passage, N words"), the translation's file name (or "pasted text") and the
  date (the screen words these labels in the interface language). **No text is stored**, neither source nor translation, and there is no "keep the text" option.
- Saved validation reports are listed on the Validate screen. *Open* restores
  the tables; the highlighted-text panel says "The text was not kept."
- *Excel: whole report* (and *Excel* on a saved report) downloads a workbook: a Summary sheet, *Termbase check* and
  *Corpus evidence*.
- Reports go to the Trash with their project. They are in a full SQLite backup, not in the portable `data.json`.

## API

| Call | Purpose |
|---|---|
| `POST /api/projects/{id}/validate` | Start. Multipart: `source_doc_id` **or** `source_text`; `file` **or** `text` (the translation); `force_language`. Returns `202 {job_id}`. 400 when both or neither of a pair is given; 404 for a document not on the project's Source side or a trashed project. |
| `GET /api/jobs/{id}/result` | The report: `{summary, rows, evidence, source_label, translation_label, source_words, translation_pasted, highlights}`. `source_words` is the word count of a pasted passage (null for a document); `translation_pasted` is true for a pasted translation. `highlights` (paragraphs with marks `{start, end, concepts, kinds}`, `kinds` giving each concept's `term`, `forbidden` or `variant`) is never stored. `?format=xlsx` for the workbook. |
| `POST /api/jobs/{id}/save` | Save the findings (`{title}`). |
| `GET /api/corpora/{id}/reports?kind=validation` | Saved validation reports (`id`: the project's Source corpus). |
| `GET /api/reports/{id}/result` | A saved report (`highlights: []`, `text_kept: false`). Delete with `DELETE /api/reports/{id}`. |
