# The rail follows the translation job — design (piece 4)

## Intent

A project is one translation job, source → target (piece 1). The user's work follows the same steps every time,
and the app should show them:

1. **Project:** create a project with a source and a target language.
2. **Texts:** add the documents to translate, in the source language.
3. **Termbase:** explore the source domain language to find terms for the termbase, add target reference
   documents, and find and settle the translations. This is where the user spends most of their time, and they
   switch between Source and Target constantly. This view is the one to optimise.
4. **Validate:** check translations against the termbase and the target corpus. Validating sends the user back to
   step 3 (more target documents, better translations), then they validate again.

Today the rail still shows the old areas (Corpus, Explore, Terms, Job, Settings). Source/Target is a switch in the
header, so the steps and the side they happen on are invisible. "Add target documents" means flipping the header
switch and then going to Sources. Nothing shows how far a project has got.

Roadmap context:
- Piece 1: project language pair and Source/Target sides.
- Piece 2: the Translations bench.
- Piece 3: Validate.
- This is piece 4, the last one.

## Goals

- **The rail shows the four steps**, numbered, plus Settings at the foot:
  - finished steps are ticked
  - the current step is highlighted
- **Step 3 is one workspace with the side switch inside it:**
  - switching side is one click and keeps the same tool
  - Termbase and Translations sit in the same row of tabs
- **Shortcuts across sides:**
  - from a Source word, *+ Term* then *Translate now* opens the Translations bench on the new entry
  - on the Target side, a word can be added as a candidate translation of an existing entry
- **A project overview** (step 1) shows each step's state with one action per step.

## Non-goals

- Changing how the analysis screens, Termbase, Translations or Validate work inside. They move; they don't change.
- A docked "current entry" panel or side-by-side Source/Target panes (approaches B and C).
- Bringing back aligned texts (Equivalents, Segment lookup). They stay hidden.
- Source-language reference documents (out of scope since piece 1).
- Locking steps. Every step stays reachable at any time.

## Anti-goals

- **A wizard.** The steps guide; they never block. Step 3 and step 4 loop freely.
- **A "which side am I on?" moment** (piece 1's anti-goal, kept). The side is always visible where it matters,
  and screens that span both sides show no switch.
- **More clicks for the common case.** Moving between a Source and a Target tool must not cost more than today's
  header switch.
- **A term created in the wrong direction** (piece 1). A Target word only ever becomes a translation of an
  existing entry, never a source term.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | The rail shows the four steps. Step 3 has one row of tabs: the Source/Target switch, that side's tools, then Termbase and Translations. Cross-side shortcuts (*Translate now*, *Add as candidate for…*). | Mostly navigation work, and the screens stay as they are. The Translations bench already acts as the side-by-side view for one entry. |
| B | A plus a docked "current entry" panel kept on screen while exploring either side | Keeps the entry in view, but it is a new persistent panel every explore screen must make room for, and it is tight on small screens. Can come later. |
| C | Source and Target explore panes side by side | The most direct comparison, but every screen must work at half width, and it duplicates the Translations bench. |

The user chose A and approved the mockups: step 3 on the Source side, the same tool after switching to Target,
and the project overview.

## Decided

### The rail

From top to bottom:

| Rail item | Label | Screens |
|---|---|---|
| 1 | *Project* | *Overview* (new) |
| 2 | *Texts* | *Sources* on the Source side, with *Add documents* and *Read* |
| 3 | *Termbase* | the step-3 workspace, see below |
| 4 | *Validate* | *Validate*, *Check text* |
| foot | *Settings* | *Languages*, *Projects*, *Trash* (unchanged) |

- **Number marks:** each step shows its number in a small circle, or a tick once done. The current step is
  highlighted, as the active area is today.
- **Step 3 progress:** step 3 is never ticked while the termbase has unsettled entries. A small progress mark
  shows how far it is (*my call*: a thin arc or bar under the number; the exact form is left to the builder).
- **When a step counts as done** (*my call*):
  - 1: a project is selected
  - 2: the Source side has at least one live document
  - 3: the termbase has at least one entry and every entry is settled
  - 4: never ticked; validating is repeated, not finished
- **No locking.** A step that isn't reachable in a useful way yet (for example step 3 with no texts) opens normally
  and its screen shows its existing empty state.
- **Before any project exists**, the first-run setup gate (*Install at least two languages*, *Create a project*)
  works as today.
- **Labels:** the rail is 56 px wide with 10 px labels. *Project*, *Texts*, *Termbase* and *Validate* must fit
  in en, es and it. Shorter wording is the builder's call if one doesn't fit.
- Each step remembers its last screen, as areas do today.

### The side

- **The side moves out of the header.** The context header keeps the project name, the pair (`es → it`) and the
  gear. The header switch is removed.
- **Step 2 is always the Source side.** Opening it selects the project's Source corpus.
- **Step 3 has its own switch**, at the start of its tab row: *Source · es | Target · it*.
- **Step 4 and the overview have no side.** Validate already works across both sides. *Check text* keeps its
  current behaviour: it checks against the side shown, and it moves to step 4 with a side selector of its own if
  it needs one (*my call*: it keeps working on the working side, and its heading already says which).
- **The side is in the URL** for the step-3 side tools (*my call*: for example `#/concordance?side=target`), so
  links like *Explore on Target* and *Translate now* land on the right side, and a reload or a shared link keeps
  it. The working corpus follows the URL. Without the parameter, the last side used is kept.
- **The working project and side are still remembered** in the browser, as today.

### Step 3: the workspace

- **One row of tabs**, in this order:
  - the side switch
  - that side's tools:
    - **Target side:** *Documents* (the *Sources* screen for the Target side), *Frequency*, *Concordance*,
      *Collocations*, *N-grams*, *Dispersion*, *Keyness*, *Word cloud*, *Related*, *Candidates*
    - **Source side:** the same without *Documents*, plus *Job* (Job analysis)
    - The Source documents belong to step 2 only (*my call*). Every screen then belongs to exactly one step,
      and adding a text to translate is rare once step 3 has started. This differs from the first mockup, which
      showed *Documents* on both sides.
  - a divider
  - *Termbase* and *Translations*, which cover both sides
- **Overflow:** tools that don't fit go under *More*, as today, and the active tab is always shown. Termbase and
  Translations never go under *More* (*my call*: they are the step's destination).
- **The switch on *Termbase* and *Translations*** (*my call*): these span both sides, so neither side is pressed
  while they are open. The switch stays in place so the row doesn't shift. Clicking a side opens that side's
  last-used step-3 tool (first time: *Frequency* on Source, *Documents* on Target).
- **Step 3 remembers its last side** separately from step 2, which always shows the Source side. Coming back
  to step 3 restores that side.
- **Switching side** keeps the same tool when it exists on the other side. Otherwise, for example *Job* to the
  Target side, it falls back to *Documents*. A query typed in Concordance is not carried over: the other side is
  another language.
- **Step 3 progress** goes in the context header while on step 3: *{settled} of {total} settled* with a small bar,
  using the Translations worklist totals.
- **The document filter pill** stays where it is today on the screens it applies to.

### Shortcuts across sides

- **Translate now.**
  - After *+ Term* saves a new entry on the Source side, the confirmation offers *Translate now*. It opens the
    Translations bench on that entry (`#/translations?concept=<id>`).
  - The same link sits in the Termbase detail panel for an entry that isn't settled.
- **Add as candidate for…**
  - On the Target side, the actions hidden in piece 1 come back as one action, *Add as candidate for…*. These
    are *+ Term* in Concordance, the analysis tables and Ctrl/Cmd+E. In *Candidates*, *Accept* becomes this
    action too.
  - It opens a small picker of the project's termbase entries: a search box and the list.
  - The default choice is the entry last opened on the Translations bench in this session, if any (*my call*).
  - Choosing an entry adds the word as a `candidate` translation through the existing candidates endpoint, with
    its rules: it fills the empty row first, accepts at most 10, and never adds a duplicate (any case). The
    confirmation offers *Open on the bench*.
- **Explore on Target.** On the Translations bench, each candidate row's concordance gets a link that opens the
  full Concordance on the Target side with that query. It already exists; it now uses the side in the URL.

### Step 1: the overview

A new screen, `#/overview`, showing the working project. There is one row per step, each with a one-line summary
and one action:

| Row | Summary | Action |
|---|---|---|
| 1 Project | name, pair (`Big wall guide · es → it`) | *Edit* opens *Projects* on this project |
| 2 Texts | *{n} documents to translate · {words} words* | *Add* opens *Add documents* on the Source side |
| 3 Termbase | *{entries} entries, {settled} settled · {n} target documents* | *Continue* opens the step's last screen |
| 4 Validate | the latest saved validation report: date and flag summary; or *No saved validation yet* | *Open* opens Validate |

- **Done steps** carry the same tick as in the rail.
- **Without a project**, the overview is replaced by the setup gate, as other screens are.
- **The Projects screen** (Settings) stays the place to list, create, rename, delete and switch projects. Its
  three cards stay too.

### Moves and removals

- The *Corpus*, *Explore*, *Terms* and *Job* areas are gone. Their screens move as above.
- *Job* (Job analysis) moves to step 3, Source side.
- *Check text* moves to step 4, next to *Validate*.
- *Candidates* moves to step 3, on both sides as today.
- Back links (*Add documents* → *Sources*, *Read* → *Sources*) go back to step 2 on the Source side, and to step
  3 *Documents* on the Target side. A screen's step follows from the screen and its side alone; the route never
  needs to carry the step.
- Keyboard shortcuts and the shortcut help follow the new names.

### Language

All new strings go in en, es and it.

## Left to the builder

- The data for the rail marks and the overview: reuse the existing endpoints (projects with counts, the
  Translations worklist totals, the reports listing with `kind=validation`), adding a small summary endpoint only
  if that's simpler.
- When the marks refresh. They should follow term saves, document imports and removals without a reload.
- The exact form of the step-3 progress mark in the rail.
- How the route carries the side, as long as the URL keeps it and old links (no side) still work.
- The picker for *Add as candidate for…*: reuse the dialog and list patterns already in use.
- Small screens: the rail and the step-3 tab row must still work at 360 px (the existing e2e check that nothing
  scrolls sideways).
- Tests:
  - Vitest for the nav map, the step marks, the side in the route, and the picker
  - Playwright: one flow Source word → *+ Term* → *Translate now* → the bench; switch to Target in Concordance
    → *Add as candidate for…* that entry; the overview shows the counts
  - update the existing e2e helpers (`openScreen`) for the new areas
- Docs: `docs/interface.md`, `docs/getting-started.md` and the README features list.
