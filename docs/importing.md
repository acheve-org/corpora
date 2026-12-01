# Importing documents

## Input formats

Accepted by *Upload files* on the *Add documents* page (*Sources* > *+ Add documents*) and by *Validate* (the translation).

| Format | Imported |
|---|---|
| `.docx`, `.odt`, `.rtf` | Body text and tables. ODT footnotes and comments are dropped. |
| `.pdf` | Text layer in reading order, with a quality score. No text layer: OCR. |
| `.xlsx`, `.csv`, `.tsv` | Text columns, one cell per line (all XLSX sheets). Columns of words are auto-detected; *Spreadsheet columns* overrides (`2,4` or `Texto`). Header row skipped. |
| `.xlf`, `.xliff` (1.2, 2.x) | Plain text of the side in the corpus language (target if it matches, else source). Inline codes removed. Bilingual import is not available in this version ([aligned-texts.md](aligned-texts.md)). |
| `.srt`, `.vtt` | One line per cue. Numbers, timings, tags, notes, styles dropped. |
| `.txt`, `.md`, `.html` | Text. |

- XML is parsed with `defusedxml` (no external entities).
- Size and page limits apply to all formats.

## PDF layout and quality

- **Reading order** (`pdftext.py`):
  - Lines rebuilt from positioned text runs.
  - Multi-column blocks read column by column; a full-width heading stays above its columns.
  - Three or more consecutive lines of short, aligned cells become table rows (`a | b | c`).
  - Running headers, page numbers and broken lines: see [Cleaning](#cleaning).
- **Quality score** (0–100: *good*, *fair*, *poor*). Penalises undecodable characters, many symbols, words without vowels, words split into letters, very short lines, lines that stop mid-sentence.
  - URL and *Preview file* (one file in *Upload files*, via *Preview file*): score and reasons shown above the editable text.
  - Upload scoring below *good*: warning in the job.
- **Limits**:
  - Positions only (no ruling lines or font metrics): tables with long cells may read as columns.
  - Unusual text order is left as pypdf gives it.
  - The score is a guide.

## Cleaning

Every URL and file import is cleaned before it is stored: whole lines that are not body text are removed, and PDF
line breaks are repaired. Words are never changed. The job log says how many lines were removed and why
(*Cleaning removed 14 lines (…)*).

| Step | Removes | Applies to |
|---|---|---|
| Page furniture | Short lines repeated on many pages (running headers and footers, also when only a page number or date changes) and page-number lines. | PDF |
| Site furniture | Short lines at the start or end of the page that two or more other pages of the same site in this corpus also have (menus, sign-ups, footers). The same line mid-article stays. | URL imports of web pages |
| Edges | Menus, share buttons, related links, dates, bylines, cookie and copyright notices at the start or end of the text (phrase lists in Spanish, Italian and English). A short line such as a menu item goes only when a clear chrome marker (a chrome phrase, a date or a byline) sits between it and the body text; without one the edge is left alone. A heading ending in ":" and a list item are never removed. | Web pages (URL or `.html` file) |
| Noise | Lines without a single letter: rules, ornaments, stray symbols, but also number-only lines such as table cells holding only figures or code output; table rows stay. | All cleaned formats |
| Repairs | Words hyphenated across a line break are joined; a line that does not end a sentence is joined to the next. | PDF |

- **Not cleaned**: pasted text, sentence files, aligned texts, spreadsheets (`.xlsx`, `.csv`, `.tsv`) and the
  translation given to *Validate* (a PDF there still loses running headers and page numbers and gets its line
  breaks repaired).
- **Safety net**: if cleaning would leave almost nothing (under 40 characters) of a longer text, the text is kept
  as extracted and the job warns *Cleaning would have removed almost everything*.
- **Off switch**: `IMPORT_CLEANING=0` skips the removal steps everywhere; PDF line-break repairs still run.
- **Re-imports**: a document imported before cleaning existed and again after it has a different (cleaner) text,
  so it is caught by the near-duplicate check, not as identical.

## OCR (optional)

| Item | Detail |
|---|---|
| Trigger | PDF without text layer, extra and Tesseract installed. Otherwise the upload fails with a message naming what to install. |
| Engine | `pypdfium2` renders pages; `tesseract` reads in the corpus language, using the OCR code set for it in the Languages screen (`spa`, `ita`, …). |
| Report | Pages read, mean word confidence. Warning below 70 % (`OCR_MIN_CONFIDENCE`). |
| Limits | `MAX_OCR_PAGES` 100, `OCR_PAGE_TIMEOUT` 120 s per page. |
| Off switch | `OCR_ENABLED=0` |
| Speed | Seconds per page; runs as a background job. |

```bash
uv sync --extra ocr                                                  # pypdfium2 + Pillow
brew install tesseract tesseract-lang                                # macOS
sudo apt install tesseract-ocr                                       # Debian/Ubuntu; language data: Languages screen
docker build --build-arg WITH_OCR=1 -t corpora .                     # image ~100 MB larger
```

Check low-confidence OCR text before trusting lemmas.

## Checks on import

- **Language check**: each import is compared with the corpus language (spaCy stop words of the languages you set up).
  - Clear mismatch: rejected unless *import even if the language looks wrong* is ticked.
  - Unclear or very short: imported with a warning badge.
  - Result stored per document (`lang_check`).
  - Needs at least two languages set up; text in a language you have not set up is "unclear" or may be reported as the closest set-up language.
- **Near-duplicates**: besides identical texts, a MinHash sketch of 5-word shingles (case, punctuation, whitespace ignored; stored in `documents.fingerprint`).
  - At `NEAR_DUP_THRESHOLD` (default 85 %, range 0.5–1) the import stops. *Sources* (the job log) shows the older document, shared paragraphs and a few new or changed ones.
  - Choices: *Import anyway*, *Replace* (most similar older document), *Skip*.
  - Held file stays in server memory until decided (max 20, lost on restart).
  - *Find near-duplicates* (button above the document list on *Sources*) lists existing pairs: `GET /api/corpora/{id}/near-duplicates?threshold=`.
  - Older documents are fingerprinted on first use. Sentence files and aligned texts are not compared.
  - Estimate ±5 points on long texts. Measures shared wording: a short text inside a long one is not flagged.
  - Timing script: `scripts/bench_dedup.py`.
- **Limits** (environment variables):

  | Variable | Default |
  |---|---|
  | `MAX_UPLOAD_MB` | 25 per file |
  | `MAX_UPLOAD_FILES` | 50 per request |
  | `MAX_PDF_PAGES` | 1000 |
  | `MAX_TEXT_MB` | 10 per document |
  | `MAX_DOWNLOAD_MB` | 15 per URL |

- **Background imports**: uploads, URLs and pasted texts are queued, processed one at a time. After *Add documents* returns to *Sources*, a chip in its toolbar sums up the batch (*Importing 3 of 5*, *1 needs a decision*, *4 done, 1 failed*). Click it for the per-file progress, errors and near-duplicate decisions. A batch that finished cleanly goes away after 15 seconds; one with failures stays until you dismiss it with ×.
- **Added**: the *Sources* table shows when each document was imported (local time) and lists the newest first. Click the column header to change the order.
- **Check an import by reading it**: on *Sources*, select the document and choose *Read* in its side panel. The reader shows the stored text paragraph by paragraph (aligned documents as numbered pairs), so you can spot a page header repeated in every paragraph, OCR noise, broken lines or a misaligned pair. *Find in document* jumps to a word. Fix the metadata with *Edit details*, the text with *Edit text* (below).
- **Edit text**: in the reader, opens the document's text in a full-page editor. A find/replace bar (*Regex*, *Match case*, *Whole word*) highlights every match, with *Previous*/*Next*, *Replace* and *Replace all* (an empty replacement removes the matches); you can also type freely. *Save & re-index* stores the text and rebuilds the document's words as a background job; leaving with unsaved edits asks first. *Revert last edit* restores the text before the last save (one step; reverting again undoes the revert). Refused: an aligned document whose line count changes, a text identical to another document of the corpus, text outside the import size limits. API: `POST /api/documents/{id}/text` `{text}`, `POST /api/documents/{id}/revert`; both return `{job_id}`.
- **Re-annotate**: after changing `SPACY_SIZE` or updating spaCy, documents annotated with another model are flagged *older model*. *Re-annotate with current model* (`POST /api/corpora/{id}/reannotate`) redoes them from stored text.
