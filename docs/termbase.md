# Termbase

## Adding terms

- **+ Term** next to a row of *Frequency*, *Collocations*, *N-grams* or *Keyness* adds the word in one click, with no dialog: status `candidate`, no translation. The row then reads *In termbase*, the status line offers *Translate now*, and a refusal shows there.
- *+ Term* beside the concordance search, and in *Related terms*, opens the term dialog.
- Select a concordance hit, press **Ctrl/Cmd+E** (dialog). Selected text in the hit becomes the term (or the translation, if in the target segment).
- The dialog shows the project's pair and pre-fills term, part of speech, example sentence. *Find examples* lists whole sentences from the current side (respects the document filter).
- Terms are created from words on the **Source** side only. On the Target side the same actions become *Add as candidate for…* (*Candidate for…* on a table row; [interface.md](interface.md#across-the-sides)).
- **Same lemma**: while you type the source term, the dialog lists entries whose term has the same lemmas (*pared* for *paredes*; phrases compare word by word). With a different translation, saving adds it to that entry's concept as a synonym; with the same translation (any case) it is a duplicate and is refused. A single word not in its base form gets a *Use "pared"* button. What you type is never rewritten. API: `GET /api/terms/lemma-matches?project_id=&src_term=`.

## Entries

An entry is a (source term, translation) pair.

| Field | Values |
|---|---|
| Status | `candidate` (to review; translation may be empty), `approved` (preferred), `admitted` (acceptable alternative), `superseded` (obsolete), `forbidden` (must not be used; exported as deprecated) |
| Other | part of speech, domain, definition, notes, example sentence, target example sentence (set by *Save and next* in *Translations*, by a glossary import, or edited in the term dialog; a new translation clears it) |
| Languages | The project's pair (source term in `src_lang`, translation in `tgt_lang`), set by the server, never chosen per entry |

- Every status except `candidate` needs a translation.
- **Scope**: every entry belongs to a project and takes the project's direction (`es → it`), so no entry can be written the wrong way round. There is no general termbase shared by all projects: each project has its own (creating an entry needs `project_id`). Deleting a project moves its termbase to the Trash with it; restoring the project brings it back.
- ***Entries* screen** (*Termbase* in step 3's tree): always the current project's termbase; list, sort by any column, search, filter (status, domain, part of speech, modification date), edit status and translation in the table, bulk-apply status or domain, bulk delete.

## Concepts, synonyms, gender, number

- Pairs about the same thing share a **concept**. Default: all pairs of a project whose source terms have the same lemmas (any case, any inflection).
- In the detail strip: *Add translation*, *Add source synonym* (e.g. *domicilio* for *vivienda*), *Same concept* (lists the other pairs).
- Each side has **gender** (masculine, feminine, neuter, other), **number** (singular, plural, dual, mass, other) and a **usage note** (*Gender, number and notes* in the dialog). Spanish or Italian words such as *femminile*, *pl* are understood on import.
- Validation, *In termbase* badges and *Check text* still work per pair.

## Reviewing candidates

Applies to *Frequency*, *Collocations*, *N-grams*, *Keyness*, on both sides. The *Word cloud* and *Related terms* always leave dropped words out.

| Control | Behaviour |
|---|---|
| **In termbase** badge | Single words match by lemma, phrases by word forms. Any status counts. |
| *Only not in termbase* | Hides terms already present. |
| **Drop** | Adds to the project's stop list (per project and language, case-insensitive: a project has one per side). Hidden in that project only. |
| *Show dropped*, **Restore** | Undo, here or on *Dropped words*, one list per side (newest first, with a filter), reached from the tree or from the *Dropped words (n) →* link under each table. |
| **→ Terms** (Target side) | Keeps the word in *Target terms* (stored in this browser, per project and language). |
| **Accept** (in *Target terms*) | Opens *Add as candidate for…* ([interface.md](interface.md#across-the-sides)). |

## Translations

*Termbase › Translations* settles each entry against the **Target** documents. The bench does not suggest translations: you bring the candidates (from your dictionaries and tools), and the target documents show which ones the domain really uses.

- **Worklist** (left): the project's entries (concepts), most frequent in the texts to translate first, with *{settled} of {total} settled* and a bar. An entry is **settled** when it has an `approved` translation. *To settle* (default) or *All*; each row shows the source term, its hits in the Source texts and *N candidates* or *settled*.
- **Entry header**: the source term (and its synonyms, part of speech, gender), *N in K texts to translate* and one example sentence (the entry's own, or the first found).
- **Candidates**: type one in *Add a candidate* and press Enter. It is saved at once as a `candidate` translation of the entry; multi-word candidates are allowed, the same one is not added twice (any case), at most 10 per entry. The first candidate fills the entry's empty translation rather than adding a second one. × moves it to the Trash, except the last translation of its source term: that one is emptied instead, so the entry stays in the worklist. The entry's existing translations show as candidates with their current status. There is one chip per distinct translation (any case): when several rows carry the same translation (synonyms, imports), its status and × apply to all of them.
- **Comparison table**: one row per distinct translation, measured on the whole Target corpus (the document filter does not apply). It runs again whenever the candidates change. An entry with more than 10 translations compares only the first 10, and says so under the table (*Only the first 10 translations are compared.*).

| Column | Meaning |
|---|---|
| Candidate | Click it to see its lines below the table. *→ form* when it was counted under its base form. |
| Hits · /M | Occurrences, inflected forms included, and per million words of the Target corpus. |
| Docs | Target documents it appears in, out of all (`11/41`). |
| Share | Its hits as a share of all the candidates' hits. |
| Domain | `domain`: clearly more frequent here than in the target language's base corpus (log-likelihood ≥ 3.84). `general`: not. `not found`: no hits (*Not found in the target documents*: more documents may find it). `no base corpus`: the language has none. |
| Status | candidate, approved, admitted, forbidden, superseded. Nothing changes until *Save and next*. |

- **Matching**: a candidate is counted by lemma, so inflected forms count too. Punctuation inside it is part of the phrase (*punto d'ancoraggio*, *big-wall*, *7c*); punctuation around it is ignored, and a candidate with `*` finds nothing (`*` is not a wildcard here). The form as written is tried first; its base form (from the target language's model) only when the written form finds nothing.
- **Lines**: the first 20 concordance lines of the chosen candidate, and *All lines (N) in the Concordance*, which opens the Target-side Concordance with that query.
- **Save and next** measures every candidate again on the server and stores, in one step, each status, the **evidence** (hits, docs, total docs, per million, domain verdict, date measured) and one **target example sentence**; then it opens the next entry. *Skip* moves on without saving the statuses (the candidates are already saved); after the last entry both go back to the first one left.
- **Evidence ages**: the numbers are those of the day they were measured (*Saved: N hits on date* under the candidate) and are shown only on the bench, never exported. Add target documents and save again to refresh them. Editing a translation into another word (more than a change of case) drops its evidence and its target example, unless a new example is given in the same edit.
- **Rejected candidates**: set them to `forbidden` rather than removing them, so the termbase keeps the translations not to use (*Check text* flags them in a draft).
- The target example sentence shows as *Target example* in the *Entries* detail strip and is exported (TBX `context` of the translation, *Target context* column in Excel/CSV; read back on import).

## Importing a glossary

*Entries → Import glossary*: `.xlsx`, `.csv`/`.tsv` (map columns, header row optional), `.tbx` (2008 and 2019; XML entities refused). Entries go into the current project (`project_id` is required).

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

*Entries* screen (the current project's entries) or `GET /api/terms/export?format=...&project=...&status=...`; without `project`, every live project's entries.

| Format | Notes |
|---|---|
| `tbx` | TBX 2019 (`conceptEntry / langSec / termSec`), TBX-Basic categories only. |
| `tbx2` | TBX 2008 (`termEntry / langSet / tig`), read by most CAT tools. |
| `xlsx`, `csv` | Status written as a word. *Target context* holds the target example sentence. Extra columns after *Project*: source and translation gender, number, note, *Concept* (round trip keeps grouping). |

- Default: `approved` and `admitted` only. Tick *include candidates* to add them.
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
