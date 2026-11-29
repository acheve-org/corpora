# Project with a language pair and two sides — design (piece 1)

## Intent

Corpora becomes a tool for one translator job at a time: a **project** translates from one source
language into one target language. The translator loads the texts to translate (source side), explores
them, builds a termbase, gathers target-language reference documents (target side) to find how each
concept is said, and finally validates the translation.

This is piece 1 of four. It changes the model and the shell so everything else can be built on it:

1. **Project with a language pair and two sides** ← this document
2. Building translations from the target side (+ Term as "use as translation for…", Find translation)
3. Validate the translation (aligned with its source, checked against termbase and target corpus)
4. Rail reorganised around the flow, project progress view

Nobody uses the app yet, so the design aims at the long-term model, not at compatibility.

## Goals

- A project has a required, fixed `src_lang` and `tgt_lang` (different, both installed languages).
- A project owns exactly two working corpora: **Source** (only the texts to translate) and **Target**
  (target-language reference documents). They are created with the project and deleted with it.
- The UI talks about the project and its two sides, never about "corpora" (base corpora excepted).
- Every term belongs to a project; its direction is the project's.
- The first-run checklist asks for at least two languages and a project.

## Non-goals

- Source-language reference documents (decided: out of scope for now; the source side holds only the
  texts to translate).
- Anything in pieces 2–4: target-side term workflow, validation, new rail.
- Several target languages per project.
- Reusing a termbase in another project (later: import from another project).

## Anti-goals

- A "which corpus am I in?" moment anywhere in the UI.
- A term created in the wrong direction.
- Breaking the analysis screens: they keep working by corpus id, unchanged.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Keep `corpora` as the internal "set of documents in one language" building block; a project owns exactly two, by role. | Analyses, trash, backup, alignment and job reports keep working by `corpus_id`. Base corpora remain corpora too. |
| B | Documents hang directly off `project + side`; no corpora table. | Cleanest on paper, but base corpora would need their own structure (reinventing the corpus) and every corpus-keyed endpoint is rewritten. |
| C | Keep free-form corpora, tag each with a role. | Smallest change, but keeps the corpus picker and allows several corpora per side. |

The user chose the long-term best option; A was recommended because "corpus" is the right internal unit
(base corpora need it) and the problem is only that users manage corpora freely.

## Decided

### Data model

- `projects`: add `src_lang TEXT NOT NULL`, `tgt_lang TEXT NOT NULL` (codes of `languages`; must differ).
  Fixed after creation (no API to change them).
- `corpora`: add `role TEXT` — `'source'` or `'target'` for project corpora, `NULL` for base corpora
  (`is_reference = 1`). Unique on `(project_id, role)` for live corpora. A source corpus has
  `lang = project.src_lang`, a target corpus `lang = project.tgt_lang`.
- `terms`: `project_id` becomes `NOT NULL`. **The general termbase is removed** (user decision).
  `src_lang`/`tgt_lang` stay on terms but are **always set by the server from the project**; clients
  no longer send them (*my call*, revised while planning: dropping the columns would touch ~110 places
  in matching, import, export and backup for no visible gain; filling them from the project removes the
  wrong-direction bug just as well).
- `term_rejections` (the stop list): `project_id NOT NULL`; `lang` stays (a project has a stop list per
  side's language — dropping a target-language word on the target side is legitimate).

### API

- `POST /api/projects` takes `name`, `notes`, `src_lang`, `tgt_lang`; creates the project and its two
  corpora in one transaction; returns the project with `source_corpus_id` and `target_corpus_id`.
- `GET /api/projects` returns for each project its pair and, per side, corpus id, document count and
  words; plus the termbase count by status.
- `POST /api/corpora` for working corpora is removed (base corpora keep their own endpoint). Moving a
  corpus between projects and changing a corpus's language are removed.
- `/api/terms*`: `project` is required where it was optional; `'none'` (general termbase) disappears;
  `src_lang`/`tgt_lang` parameters disappear.
- Check text and job analysis stop including "general termbase" entries.

### UI (see mockups shared in the conversation)

- **New project dialog**: Name, *Translate from*, *Into* (installed languages only, must differ),
  a note that the pair is fixed. *Create project* switches to the new project's source side.
- **Context header**: *Working in* + project name + `es → it`; on the right a **Source · es / Target · it**
  switch, then the gear (opens *Projects*). The switch replaces the corpus picker. The working side
  persists like the working corpus does today; the document filter resets when the side changes.
- **Sources** on the source side: the size pill reads *N words · texts to translate* (the corpus-size
  bands make no sense for the texts to translate). On the target side the pill keeps the bands.
- **Projects** (Settings): list of projects with their pair; the panel shows name (rename ✎),
  *Current* or *Open*, the ⋯ menu (*Delete project…*), three cards — Source (texts, words),
  Target (documents, words, band), Termbase (entries, approved, candidates) — and the notes.
  The corpus table, *New corpus* and *Corpus settings* are gone. Clicking the Source or Target card
  opens that side's *Sources*.
- **First-run checklist**: *Install at least two languages (n of 2)*, *Start a project*. The step is
  done at two languages; more are allowed. The corpus step is gone.
- **Term dialog**: shows the project's pair; no target-language guessing.
- **Termbase screen**: always the current project's termbase; the project filter and "general" option go.

### Deleting a project

*My call*: *Delete project…* asks for confirmation, then moves the project as a unit to the Trash
(project + both corpora + terms + stop list + job reports; see *Trash* below). Restoring brings it all
back; purging deletes it for good. This replaces today's rule "a project can be deleted only when it
has no corpora".

### Aligned texts (TMX/XLIFF import, Align two documents)

*My call*: hidden from *Add documents* in piece 1, code kept. TMX would put translations into the
source side, which must hold only the texts to translate. Piece 3 (validation) reuses *Align two
documents*; how earlier translations / translation memories fit (likely as target-side evidence) is
decided there. Equivalents and Segment lookup tabs disappear with it for now.

### Term creation on the target side (until piece 2)

*My call*: on the Target side, every action that creates a term from a word (+ Term in Concordance,
the analysis tables and Candidates, Ctrl/Cmd+E, Accept) is hidden. Drop/Restore (the stop list in
the target language), the *In termbase* badges and *Only not in termbase* stay, matched against the
translations. Piece 2 brings "use as translation for…" back on that side.

### Trash

*My call*:
- `projects` gets `deleted_at`. A trashed project is **one row** in the Trash. Its corpora, terms and
  reports are left as they are and hidden by the "live" queries, because their project is in the Trash.
- Documents or terms that were trashed one by one before the project was stay in the Trash on their own.
  They are listed while their project is live, and are hidden and purged with the project.
- A project's corpus can no longer be trashed or restored by itself. The `corpus` trash kind is only for
  base corpora.

### Glossary import (TBX, Excel, CSV)

*My call*: the file must carry the project's pair.
- A reversed file (`it → es` in an `es → it` project) is swapped automatically, and the preview says so.
- In a file with several pairs, only the project's pair is imported. The preview counts the other rows
  as rejected, with the reason.
- A file with no matching pair is refused.
- Sheets without language codes are read as the project's direction (column order), as they are today.

### Base corpora

*My call*: base corpora stay reference corpora only (keyness, Job key terms), managed on *Languages*.
They are not opened as a working side, which matches today's UI, where the base-corpus card has no
*Open*.

### Check text and Job

*My call*: both follow the Source/Target switch.
- *Check text* on Source checks a source segment. On Target it checks a draft translation, so the
  `lang` override goes.
- *Job* analyses against the current side's corpus, and saved reports belong to that corpus, as they
  do today. Piece 3 reworks both.

### Existing data

*My call*: a new migration keeps `languages`, base corpora and settings, and deletes projects, working
corpora (with their documents, tokens, job reports), terms and stop lists. The database is already
copied before any migration (`db.migrate` backup), so nothing is lost for good. The migration note goes
in `docs/operations.md`.

### Backup / portable export

Project export (`/api/projects/{id}/export`) carries the pair and both sides; import recreates them.
The "General" fallback project in `backup.py` goes away (an import without a project pair is refused).
*My call*: a project in the file merges into an existing project of the same name **and the same pair**
(today's merge rules); a same-name project with another pair gets a new project named ` (2)`, ` (3)`….
Its corpora map onto the project's sides by `role`. Importing into a chosen existing project
(`project_id` form field) goes away.

### Documentation

Update `README.md` (features, workflow line), `docs/getting-started.md` (workflow, projects),
`docs/termbase.md` (scope: no general termbase), `docs/interface.md` (context header, Projects,
checklist), `docs/aligned-texts.md` (note: not available in this version).
All three locales (`en`, `es`, `it`) get the new strings.

## Left to the builder

- Migration mechanics (one new `_Vn` step) and how the role uniqueness is enforced (partial unique index
  on live corpora is fine).
- Corpus names for the two sides (they're not shown; e.g. `"<project> · source"`).
- How the working side is stored on the frontend (today `corpusStore.current`); a `side` on top of the
  working project is fine as long as every analysis screen still receives a corpus.
- Keyness reference list: base corpus by default; other projects' corpora of the same language may stay
  available as references.
- Test updates (pytest, Vitest, Playwright) for everything above, including removal of the general
  termbase and of free corpus creation.
