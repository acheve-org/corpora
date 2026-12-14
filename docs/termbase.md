# Termbase

## Adding terms

- **+ Term** next to a row of *Frequency*, *Collocations*, *N-grams* or *Keyness* adds the word in one click, with no dialog: status `candidate`, no translation. The row then reads *In termbase*, the status line offers *Translate now* (it opens the new entry on [*Terms & translations*](#terms--translations)), and a refusal shows there.
- *+ Term* beside the concordance search, in *Related terms* and on *Terms & translations* opens the term dialog.
- Select a concordance hit, press **Ctrl/Cmd+E** (dialog). Selected text in the hit becomes the term (or the translation, if in the target segment).
- The dialog shows the project's pair and pre-fills term, part of speech, example sentence. *Find examples* lists whole sentences from the current side (respects the document filter).
- Terms are created from words on the **Source** side only. On the Target side the same actions become *Add as candidate for…* (the **⇄** button on a table row; [interface.md](interface.md#across-the-sides)).
- **Same lemma**: while you type the source term, the dialog lists entries whose term has the same lemmas (*pared* for *paredes*; phrases compare word by word). With a different translation, saving adds it to that entry's concept as a synonym; with the same translation (any case) it is a duplicate and is refused. A single word not in its base form gets a *Use "pared"* button. What you type is never rewritten. API: `GET /api/terms/lemma-matches?project_id=&src_term=`.

## Entries

An entry is a (source term, translation) pair.

| Field | Values |
|---|---|
| Status | `candidate` (to review; translation may be empty), `approved` (preferred), `admitted` (acceptable alternative), `superseded` (obsolete), `forbidden` (must not be used; exported as deprecated) |
| Other | part of speech, domain, definition, notes, example sentence, target example sentence (filled in, when empty, as you add a translation or change its status on *Terms & translations*; set by a glossary import or edited in the term dialog; editing the translation into another word clears it) |
| Languages | The project's pair (source term in `src_lang`, translation in `tgt_lang`), set by the server, never chosen per entry |

- Every status except `candidate` needs a translation.
- **Scope**: every entry belongs to a project and takes the project's direction (`es → it`), so no entry can be written the wrong way round. There is no general termbase shared by all projects: each project has its own (creating an entry needs `project_id`). Deleting a project moves its termbase to the Trash with it; restoring the project brings it back.

## Concepts, synonyms, gender, number

- Pairs about the same thing share a **concept**: its source terms are synonyms. Default: all pairs of a project whose source terms have the same lemmas (any case, any inflection), so plurals and other forms are grouped on their own.
- Other synonyms (*domicilio* for *vivienda*) are joined only when you say so ([below](#synonyms)). Sharing a translation never joins two concepts by itself.
- **A concept's translations and statuses apply to every one of its source terms**: on *Terms & translations*, in validation, *Check text*, the concordance's term marks and exports. A translation has one status in a concept, whichever term's pair carries it: a status set in the panel, in bulk or in the term dialog reaches all of them. Where stored pairs disagree (an import can do that), the page shows the strongest: approved, forbidden, admitted, superseded, candidate. A translation approved in a concept is never marked forbidden in it.
- Renaming a source term or a translation in the term dialog renames it on every pair of the concept that had it; the edit is refused when another concept already has the resulting pair.
- Each side has **gender** (masculine, feminine, neuter, other), **number** (singular, plural, dual, mass, other) and a **usage note** (*Gender, number and notes* in the dialog). Spanish or Italian words such as *femminile*, *pl* are understood on import.
- *In termbase* badges match words as described [below](#reviewing-candidates).

## Reviewing candidates

Applies to *Frequency*, *Collocations*, *N-grams*, *Keyness*, on both sides. The *Word cloud* and *Related terms* always leave dropped words out.

| Control | Behaviour |
|---|---|
| **In termbase** badge | Single words match by lemma, phrases by word forms. Any status counts. |
| *Only not in termbase* | Hides terms already present. |
| **Drop** | Adds to the project's stop list (per project and language, case-insensitive: a project has one per side). Hidden in that project only. |
| *Show dropped*, **Restore** | Undo, here or on *Dropped words*, one list per side (newest first, with a filter), reached from the tree or from the *Dropped words (n) →* link under each table. |
| **→ Terms** (Target side) | Keeps the word in *Target terms* (stored in this browser, per project and language). |
| **Use for…** (in *Target terms*) | Opens *Add as candidate for…* ([interface.md](interface.md#across-the-sides)). The word stays in the list, and *Used for* names the concepts it translates (each opens on *Terms & translations*). |
| **Remove** (in *Target terms*) | Takes the word out of *Target terms*. |
| **From Target terms…** (on a term of *Terms & translations*) | Lists the *Target terms* words A to Z with a search; *Add* saves one as a candidate translation of that term and keeps the window open. *Used by* names the other concepts a word translates (approved ones marked); a word already on the term has no *Add*. |

## Terms & translations

*Termbase › Terms & translations* is the current project's termbase, one entry per concept, and where translations are settled against the **Target** documents. Work on any term in any order: every action saves at once, and there is no *Save* button.

An entry is **settled** when it has an `approved` translation.

### The list

Two views, *By source term* (default) and *By translation*.

| *By source term* | |
|---|---|
| Rows | One per concept: a checkbox, its source terms stacked, its translations as chips (*no translation yet* when there are none) and its hits in the Source texts (all its terms together). |
| Chips | Approved: green with ✓. Forbidden: struck through, red. Candidate, admitted and superseded: plain. |
| Shared translations | A line under the row names the other concepts that have it (*⇄ protezione also: protección*). |
| Order | *Sort by*: *Hits* (most first, default), *Term*, *Last change*. |

- *All* / *To settle (n)* and *{settled} of {total} settled* sit in the toolbar, with *Search terms* (source terms and translations) and the filters *Status*, *Domain*, *Part of speech* and *Modified since* (*Clear filters* resets them). A concept stays when any of its pairs matches the search and any of them passes the filters (*Status* is that of its translation in the concept; a term still without a translation counts only in a concept that has none); *By translation* lists the translations of the concepts kept.
- *+ Term* (the term dialog), *Import glossary…* and *Export* are on the line below.
- 200 rows are shown at first; *Show more* adds 200.
- The view, the filters, the order and what is open are in the address (`#/termbase?concept=12`). An old `#/translations?concept=12` address opens the same entry.

**By translation**: one row per distinct translation (any case), A to Z, with the concepts it translates as chips (their status for it) and its hits in the Target documents (measured a few at a time: `…` until known). Concepts without a translation do not appear. Opening a row shows the mirror of a concept's panel. The **Target** section has the translation, its hits and texts, and one example: the target example stored with a concept that has the translation, else a sentence of the Target documents. The **Source** section has one line per concept (status, × to take the translation away from it, *Same meaning?*). **Lines**, on a concept found in the Source documents, opens its concordance lines there (the first one found starts open; several can be open at once): the first 20 of each of its source terms found, each with *All lines (N) in the Concordance*, which opens the Source-side Concordance. A concept's name opens it in *By source term*.

### The panel

Closed until you click a row; *Close* or Esc closes it. On a narrow screen (below 900 px) it takes the list's place, with *Back*.

- **Top row**, for the whole entry: origin and last change, ***Edit details*** (opens the term dialog for the concept's first pair), ***Delete*** (asks first, then moves all the concept's pairs to the Trash) and *Close*.
- **Source** section (teal edge, with the language): the source terms, part of speech and gender, *N in K texts to translate*, one example sentence (the entry's own, or the first found) and ***Synonyms*** ([below](#synonyms)).
- **Target** section (coral edge, with the language): the box to add a translation, and the translations table, where each translation can open its lines.
- **Translations table**: one row per distinct translation, measured on the whole Target corpus (the document filter does not apply).

| Column | Meaning |
|---|---|
| Translation | *→ form* when it was counted under its base form. **Lines**, on a translation found in the Target documents, opens its lines under the row. |
| Hits · /M | Occurrences, inflected forms included, and per million words of the Target corpus. |
| Docs | Target documents it appears in, out of all (`11/41`). |
| Share | Its hits as a share of all the translations' hits. |
| Domain | `domain`: clearly more frequent here than in the target language's base corpus (log-likelihood ≥ 3.84). `general`: not. `not found`: no hits (*Not found in the target documents*: more documents may find it). `no base corpus`: the language has none. `not counted`: the search could not run (more than 6 words, punctuation aside, or too slow). |
| Also translates | Other concepts with this translation. A name opens that concept (✓ when approved there); *Same meaning?* joins it with this one. |
| Status | candidate, approved, admitted, forbidden, superseded. Saved as you choose it. |
| ✎ and × | ✎ opens the term dialog for that translation (target gender, notes, target example). × removes it. |

- **Adding**: type in *Type a translation*, above the translations, and press Enter. It is saved at once as a `candidate`; several words are allowed, the same one is not added twice (any case), at most 10 per concept. The first fills the concept's empty translation rather than adding a pair. A concept with more than 10 (joins, imports) compares only the first 10, and says so.
- **Removing**: × moves the pairs with that translation to the Trash, except the last pair of a source term: that one is emptied instead, so the term stays.
- **Matching**: a translation is counted by lemma, so inflected forms count too. Punctuation inside it is part of the phrase (*punto d'ancoraggio*, *big-wall*, *7c*); punctuation around it is ignored, and one with `*` finds nothing (`*` is not a wildcard here). The form as written is tried first; its base form (from the target language's model) only when the written form finds nothing.
- **Lines**: the first 20 concordance lines of each translation opened (the first one found starts open; several can be open at once), and *All lines (N) in the Concordance*, which opens the Target-side Concordance with that query.
- **Evidence**: adding a translation or changing its status here stores the **evidence** (hits, docs, total docs, per million, domain verdict, date measured) and, when there is none yet and one is found, a **target example sentence** (one already stored is never replaced). The table always shows live numbers; the stored evidence is never exported. Bulk changes and the term dialog do not measure. Editing a translation into another word (more than a change of case) drops its evidence and its target example, unless a new example is given in the same edit.
- **Rejected translations**: set them to `forbidden` rather than removing them, so the termbase keeps the translations not to use (*Check text* flags them in a draft).
- The target example sentence is *Target example* in the term dialog and is exported (TBX `context` of the translation, *Target context* column in Excel/CSV; read back on import).

### Synonyms

Join concepts in any of these ways:

- *+ Add synonym* in the panel: a search over the termbase's source terms (picking one joins its concept), with *Add "x" as a new term*. A new term gets a pair without a translation; if "x" is another form of a term already there, that concept is joined.
- Tick two or more rows, *Mark as synonyms*.
- *Same meaning?* beside a shared translation.

After a join there is one row, with the translations pooled and the hits added up. A bar says *Joined as synonyms* and names any translation whose two statuses clashed (*imbracatura is now approved*: the stronger wins). ***Undo*** takes the concepts apart again and gives back their statuses, keeping what you changed since. The bar stays until you dismiss it, join again or leave the page.

**Separate**: × beside a term on the *Synonyms* line gives it (and its other forms) its own concept, with the translations stored on its pairs. A translation added after a join is stored with the concept's first term, so it stays there.

### Bulk actions

*By source term* only. Tick rows (the header box ticks every row the filters keep):

| Action | Behaviour |
|---|---|
| *Mark as synonyms* | Two rows or more. |
| *Set status…* | Sets every translation of the ticked entries, asking first when that is more translations than ticked rows. A row with no translation blocks every status but `candidate`. |
| Domain, *Apply* | Sets the domain of every pair; empty clears it. |
| *Delete selected* | Asks first, then moves every pair of the ticked entries to the Trash. |

## Importing a glossary

*Terms & translations → Import glossary…*: `.xlsx`, `.csv`/`.tsv` (map columns, header row optional), `.tbx` (2008 and 2019; XML entities refused). Entries go into the current project (`project_id` is required).

| The file carries | Result |
|---|---|
| The project's pair (`es → it`) | Imported. |
| The reversed pair (`it → es`) | Swapped automatically; the check says so. |
| Several pairs | Only the project's pair (or its reverse) is imported; the other rows are counted as rejected, with the reason. |
| No row in the project's pair | Refused. |
| No language codes (a sheet without language columns) | Read in the project's direction: column order decides. |

- A check run lists rows to add, skip as duplicates (same lemmas and translation as an entry or an earlier row), reject, with reasons. Nothing is stored until you confirm.
- Status defaults to `candidate` unless the file carries one.
- TBX import: each entry is one concept. Sheet with a *Concept* column: same; without: the source term's lemmas decide.
- Tested with Corpora's own exports and `docs/samples/`. Real CAT-tool exports not tried.

## Export

*Terms & translations → Export* (the current project's termbase; the filters do not apply) or `GET /api/terms/export?format=...&project=...&status=...`; without `project`, every live project's entries. Every source term of a concept comes with every translation of it, each with the strongest status that translation has in the concept (the status filter applies to that one).

| Format | Notes |
|---|---|
| `tbx` | TBX 2019 (`conceptEntry / langSec / termSec`), TBX-Basic categories only. |
| `tbx2` | TBX 2008 (`termEntry / langSet / tig`), read by most CAT tools. |
| `xlsx`, `csv` | Status written as a word. *Target context* holds the target example sentence. Extra columns after *Project*: source and translation gender, number, note, *Concept* (round trip keeps grouping). |

- Default: `approved` and `admitted` only. Tick *Include candidates* to add them.
- **TBX mapping**:
  - One entry per concept, all source terms and translations as terms of the two language sections.
  - Approved → `preferredTerm`, admitted → `admittedTerm`, superseded → `supersededTerm`, forbidden → `deprecatedTerm`. Candidates carry no `administrativeStatus` (TBX-Basic has no "proposed").
  - Gender → `grammaticalGender`; usage notes → `note`. **Number is Excel/CSV only** (no TBX-Basic category).
  - Proper noun exported as `noun` (no `properNoun` in TBX-Basic).
  - An export with no entries is invalid TBX (schema needs a concept).
- Cells starting with `=`, `+`, `-`, `@` are neutralised in CSV and Excel (text, never formulas).

### Verification status

| Checked | Not checked |
|---|---|
| `tbx` output validates against the official TBX core RELAX NG schema (`tests/schemas/`, `tests/test_tbx_schema.py`, lxml). | Import into Trados, memoQ, Phrase, OmegaT. Try `docs/samples/termbase-sample.tbx` and `termbase-sample-tbx2.tbx` and report. |
| TBX-Basic value lists and placements (`partOfSpeech`, `administrativeStatus`, where `definition`, `context`, `subjectField` may sit) by hand-written rules from the TBX-Basic Schematron. | `tbx2` has no schema in the repo: only value lists checked. |
