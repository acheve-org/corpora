# Getting started

## Install and run

```bash
docker compose build     # builds the UI too
docker compose up
# open http://localhost:8000, then install the models in the Languages screen

```

| Topic | Detail |
|---|---|
| Models | Not in the image. Stored in `~/.spacy` on the host, mounted at `/models` (`CORPORA_MODELS_DIR`). Installed per language in the Languages screen ([languages.md](languages.md)). |
| Model size | Default `SPACY_SIZE` (`sm`, `md`, `lg`) on the `corpora` service, compose default `lg` (recommended); each language can use another size. |
| Prefetch models | `docker compose run --rm corpora download-models CODE...` (e.g. `es it`) |
| Active model | Shown on the Languages screen; a warning appears when a language runs on `sm`. |
| Data | `corpora-data` volume. See [operations.md](operations.md) for backup and trash. |

## Workflow

The rail on the left follows the job in four steps, numbered and ticked when done: **1 Project**, **2 Texts**,
**3 Termbase** and **4 Validate**, with **Settings** at the foot. The steps guide but never block: every step opens
at any time, and steps 3 and 4 loop (validating sends you back to the termbase). See
[interface.md](interface.md#the-steps).

1. **Project.** Create the project on *Settings* > *Projects*: *+ New project* above the list opens a dialog with *Name*, *Translate from* and *Into* (installed languages only, two different ones). The pair is fixed once the project exists. *Create project* makes the project and its two sides, switches to its **Source** side and opens step 2 (*Sources*) to add the texts to translate. On first run, every screen shows a two-step checklist (*Install at least two languages (n of 2)*, then *Start a project*) with a button for the current step, until both are done.
   - **Source** (`es` in an `es → it` project): only the texts to translate.
   - **Target** (`it`): target-language reference documents, where you look for how each concept is said.

   Step 1, the *Overview*, then shows the working project with one row per step (its state and one action: *Edit*, *Add*, *Continue*, *Open*). With a project, an empty address opens it.
2. **Texts** (the texts to translate, on the Source side). Step 2 always shows the Source side's *Sources*; the Target side's reference documents are added in step 3 (*Documents*). *+ Add documents* (also the three tiles on an empty side) opens the *Add documents* page. Choose a method in its tabs:

   | Method | Behaviour |
   |---|---|
   | *From the web* > *One page* | *Fetch & preview*, trim noise, *Add to corpus*. |
   | *From the web* > *Several addresses* | One URL per line, no preview; *Add all*. Each is a background job. Limits: `MAX_URL_LIST` 50 per list, `MAX_URLS_PER_HOST` 20, `URL_DELAY_SECONDS` 1 s between requests to one site. API: `POST /api/corpora/{id}/urls`. |
   | *From the web* > *From an index page* | Index page or RSS/Atom feed; *Find links* lists its links (navigation, footer, account, search and tag links excluded). You filter and select, then *Import N pages*. Imported in batches of at most 20, no preview. One page only: no crawling. API: `POST /api/discover-links`. |
   | *Upload files* | *Upload*. Formats in [importing.md](importing.md). Exact duplicates are rejected. |
   | *Paste text* | Title and text; *Add text*. |

   *Aligned texts* (translation memories, aligning two documents) is not offered in this version: see [aligned-texts.md](aligned-texts.md).

   The *About these documents* card (Tags, Text type, Date, Author, *Import even if the language looks wrong*) applies to everything added in that step. The bar at the foot of the page shows what will be added and where, with *Cancel* and the action of the current method. *Cancel* returns to the document list and discards the form. After a successful add the app also returns to the list, where the job log shows progress, and the *About* values are kept for the next add; they are cleared on *Cancel* and when the side changes.

   Index imports flag in the job report: very short texts, cookie/JavaScript/paywall boilerplate, landing-page titles, repeated titles. Flagged documents are still added.

   To check what was stored, select the document on *Sources* and choose *Read* in its side panel: the whole text opens in a reader, with *Find in document*. See [importing.md](importing.md).
3. **Termbase**: where most of the work happens. Its tab row starts with the **Source · es | Target · it** switch, then that side's tools, then *Termbase* and *Translations*, which cover both sides. Switching side keeps the same tool, and the side is in the address (`?side=target`), so a reload or a shared link keeps it. The header shows *{settled} of {total} settled* with a bar.
   - **Source side**: explore the texts to translate (Frequency list, Concordance, Collocations, N-grams, Dispersion plot, Keyness, Word cloud, Related terms, Candidates, *Job*) and add terms with *+ Term*. The confirmation offers *Translate now*, which opens the Translations bench on the new entry.
   - **Target side**: add reference documents (*Documents*), then explore them for how each concept is said. A word here becomes a candidate translation, never a new term: *Add as candidate for…* picks the entry (by default the one last opened on the bench), and *Open on the bench* goes there.
   - **Translations**: compare each entry's candidates in the Target documents and settle them ([termbase.md](termbase.md#translations)).
   - Click any word in a table to open its concordance on the same side. Every table: sort by header, *Filter in results*, CSV export. Tables over 400 rows render only visible rows; sorting, filtering and keyboard act on all rows.
   - **Keyness**: reference is the language's [base corpus](base-corpora.md) by default, or a side of another project in the same language. *Show* adds under-used words (negative LL), including words only in the reference.
   - **Dispersion plot**: one bar per document, one mark per hit. Same query options as the concordance; hit counts match. Click a mark to read the passage, then step through hits.
4. **Validate**: check a finished translation against its source, the termbase and the Target documents ([validate.md](validate.md)); *Check text* marks the termbase entries in a pasted passage, on the working side. Fix what it flags in step 3, then validate again.

Screen details: [analysis.md](analysis.md).

## Projects, document details and filters

- **Project**: one translation job, from a source language into a target language (`src_lang → tgt_lang`, e.g. `es → it`).
  - Created with its pair and its two sides (`POST /api/projects` with `name`, `notes`, `src_lang`, `tgt_lang`; it returns the project's `id`, `source_corpus_id` and `target_corpus_id`). The pair cannot be changed afterwards, and a project has exactly two sides: none can be added, moved or removed on its own.
  - *Projects* (Settings) lists the projects with their pair. The chosen project shows its name (✎ renames it), *Current* or *Open*, a *⋯* menu with *Delete project…*, three cards and the notes:

    | Card | Shows | Click |
    |---|---|---|
    | Source · *language* | texts to translate, words | opens *Sources* on the Source side |
    | Target · *language* | reference documents, words, size band | opens *Sources* on the Target side |
    | Termbase | entries, approved, candidates | — |

  - *Delete project…* asks first, then moves the project to the Trash as **one** item: both sides, their documents, the termbase, the stop list and saved job reports go with it. Restoring it from *Backup and Trash* brings everything back; *Delete forever* removes it for good. Documents or terms trashed one by one earlier stay in the Trash on their own while the project is live, and go with it when it is purged.
  - The working project and side are remembered in the browser: a reload comes back to them. The side is chosen with step 3's switch (step 2 is always the Source side).
  - Base corpora have no project and are never a working side ([base-corpora.md](base-corpora.md)).
  - The upgrade to this version clears projects, their documents and terms ([operations.md](operations.md#database-upgrades)).
- **Document details**:

  | Field | Format |
  |---|---|
  | Tags | free |
  | Text type | e.g. contract, manual |
  | Date | `2024`, `2024-05`, `2024-05-17` |
  | Author | free |

  Set before adding (*About these documents* on the *Add documents* page; applies to URL, upload, pasted text and translation-memory imports, not to *Align two documents*) or later with *Edit details* on *Sources* (one document, or several at once: tick them and use *Edit details…* in the bar that appears).
- **Size**: the pill after the document count on *Sources*. On the Source side it reads *N words · texts to translate*. On the Target side it shows the total words of the side (all its documents) and a band. Guidance only: nothing is blocked.

  | Band | Total words | Fair to use |
  |---|---|---|
  | small | under 50,000 | concordance and frequency; collocations on frequent terms only; keyness, n-grams and related terms are rough |
  | workable | 50,000–249,999 | most analyses on core terms; related terms are rough below 200,000 |
  | solid | 250,000–999,999 | every analysis |
  | large | 1,000,000 or more | every analysis |

  On the Target side, click the pill for the readiness list and the words left to the next band. It turns amber in the small band, or when one document holds more than 40% of the words (with at least 2 documents): its wording will dominate the lists. *Esc* or a click outside closes it.
- **Document filter**: the *All documents* pill at the right of the context header on every analysis screen and the Job screen. It reads *N of M documents* when active; each active part also shows as a chip with a remove button. The pill opens a panel with *Tags*, *Type*, *From*, *To*, the summary, *Clear* (when a filter is active) and *Done* (*Esc* or a click outside closes it).
  - It persists when you move between screens and resets when you switch side or project. Changing it does not re-run a search: search again.
  - Criteria: all given tags, a text type, a date range.
  - Everything is recomputed on the subset: sizes behind *per million*, *Docs %*, collocation statistics, keyness. The reference corpus stays whole.
  - CSV exports use the same filter.
  - A partial date counts as its first day. Undated documents never match a date filter.
  - API query parameters on every analysis endpoint: `tags=a,b&text_type=contract&date_from=2022&date_to=2024-06&docs=1,2`.
