# The interface

Colour, contrast and screen-reader notes: [accessibility.md](accessibility.md).

## Layout

| Area | Content |
|---|---|
| Rail | Bar on the left, 224 px wide: the Corpora logo at the top, then the four steps of the translation job, numbered: **1 Project**, **2 Texts**, **3 Terminology** (es *Terminología*, it *Terminologia*) and **4 Validate**. A step shows its number in a small circle, or a tick once it is done; the current step is highlighted. Step 3 also shows a thin progress bar under its number while the termbase has unsettled entries, and while you are in it, its areas open under it as a tree (see [Step 3](#step-3-terminology)). Screen readers hear the state after the name (*Project done*, *Terminology 41 of 57 settled*). A short window scrolls the steps; the logo stays. See [The steps](#the-steps). |
| Page header | Above the work area: the context header, then the tabs of the current step, or on step 3 the line that names where you are (see [Step 3](#step-3-terminology)). The screen title is not shown (screen readers still get one heading per screen); on *Add documents* and *Read* a back link to the documents takes the place of the tabs, on both sides (step 2 on the Source side, step 3 *Documents* on the Target side): those pages have no tab row. On *Add documents* that row also says where the documents go (*Adding texts to translate · Source · Spanish*). On the analysis screens (not *Validate*, where the source is chosen explicitly), the right of the context header holds the document filter: an *All documents* / *N of M documents* pill that opens a panel under it (tags, text type, dates), with a removable chip for each active part. The filter persists across screens, resets when the side or the project changes, and does not re-run a search. |
| Context header | A band on every screen, *Working in*: the project name in large type and its pair (`es → it`; the language names on hover). On step 3 it adds the job's progress, *{settled} of {total} settled* with a small bar (not shown while the termbase is empty). On the right, a button with up and down chevrons (*Change project*) opens *Projects*, where *Open* switches project; on *Projects* it is highlighted. With no project it reads *No project selected* with a *Choose a project* link instead of the button. The band ends, in the top-right corner, with two icons: **Settings** (es *Ajustes*, it *Opzioni*), highlighted on its screens, and *Menu*, which holds the theme (Auto, Light, Dark), the language (EN, ES, IT) and *Log out* when a password is set. The side is chosen in step 3's tree. The working project and side are remembered in the browser, so a reload comes back to them. |
| Tabs | **1 Project**: Overview (no tab row). **2 Texts**: Sources on the Source side (no tab row). **3 Terminology**: no tabs; its screens are in the rail's tree. **4 Validate**: Validate, Check text. **Settings**: Languages, Projects, Backup and Trash. Tabs that do not fit fold into a *More* menu; the current tab is always shown. |
| Work area | Toolbar (options) → result strip (counts, *Filter in results*) → sortable table → detail strip with actions for the selected row. |
| Sources | The document list: step 2 (*Texts*) for the Source side, step 3 *Documents* for the Target side. A heading names what the documents are (*Texts to translate* or *Reference documents*, with a *side · language* chip and one line on their use). Then one toolbar line (it wraps when narrow): the count (*N documents*), the size pill (on the Source side *1,240 words*; on the Target side *182k words · workable*, which opens the readiness list, see [getting-started.md](getting-started.md)), *Filter in results*, then on the right *Re-annotate with current model* (only when documents use an older model), *Find near-duplicates* (a dialog), a *More* menu (*Reload*) and *+ Add documents*. The project is managed on *Projects*, not here. Below, the live job log and a sortable table that fills the width (no sideways scroll from 640 px). Selecting a row opens a side panel named after the document: its details, *Read*, *Edit details* and *More actions for …* (*Re-annotate all outdated* when the document uses an older model, *Remove*); Escape in the table or × closes it. Double-click or Enter on a row opens *Edit details*. Each row has a tick box (Space ticks the highlighted row); the box before the count ticks every document the filter shows. With documents ticked, the toolbar line takes the selected-row tint, the count reads *N selected* and its actions on the right give way to *Edit details…* (add or remove tags, and set the text type, date or author of all of them: only ticked fields change, an empty ticked field clears it), *Remove selected* (to the Trash, after a confirmation) and *Clear selection*. An empty side shows three tiles (from the web, upload, paste) that open *Add documents*. *+ Add documents* opens its own page (`#/sources/add`); see [getting-started.md](getting-started.md#workflow). |
| Document reader | *Read* in the side panel opens the whole document on its own page (`#/sources/read?doc=<id>`): a back link (*← Documents*), the title, a line with type, date, words and source, *Find in document*, *Edit text* (and *Revert last edit* after one; see [importing.md](importing.md#checks-on-import)), *Edit details* and *Remove* (asks first, then goes back to the list). The text sits in a reading column (72 characters wide at most). Pages of 100 paragraphs or pairs load as you scroll; if one fails, *Retry* loads it again. *Find in document* highlights every match in the loaded text and shows *N of M* (or *No matches*); Enter goes to the next match, Shift+Enter to the previous one. |
| Projects | **Settings** > Projects is a list and a panel. The list (left, 280 px) names each project with its pair (`es → it`); the chosen project is marked, and *+ New project* opens the *New project* dialog (*Name*, *Translate from*, *Into*: installed languages only, two different ones; the pair is fixed once the project exists). *Create project* switches to the new project's Source side and opens step 2 (*Sources*), where its texts to translate go. The panel shows the chosen project: its name as the heading with ✎ (*Rename project*, renamed in place: Enter saves, Escape cancels), a *Current* badge for the working project or *Open* for another (it opens on the Source side), and a *⋯* menu (*Project actions*) with *Delete project…* (asks first, then moves the whole project to the Trash). Below, three cards: *Source · language* (texts to translate, words), *Target · language* (reference documents, words, size band) and *Termbase* (entries, approved, candidates). Clicking the Source card opens its *Sources* (step 2), the Target card step 3's *Documents*. Then the project's *Notes*, saved when the field loses focus. The list and the panel scroll separately. |
| Terms & translations | **Termbase** > Terms & translations is a list and a panel. Above the list: a toolbar (*By source term* / *By translation*, *All* / *To settle (n)*, search, the filters, *Sort by*, *{settled} of {total} settled*) and a line with *+ Term*, *Import glossary…* and *Export*; ticking rows adds the bulk actions. The panel is closed until a row is chosen, and the list then has the full width; *Close* or Esc closes it. With no entries a guided card offers *Import a glossary* and *Add terms from the Concordance*. The address keeps the view, the filters, the order and what is open (`#/termbase?concept=12`). See [termbase.md](termbase.md#terms--translations). |
| Validate | **Validate** > Validate checks a translation against its source text. A form card: *Source text* (*Whole document*, a select of the Source side's documents, or *Pasted passage*), *Translation (it)* (a file or pasted text), the privacy line, *Validate* and the *analyse even if the language looks wrong* toggle. Then *Saved reports* (validation reports only), and the report: the source and translation labels, summary chips per flag, *Save report* and *Excel: whole report*; the *Termbase check* table with the *Flagged* / *All* chips and its footnote; the highlighted-text panel (click a row; *The text was not kept.* on a saved report); and *Corpus evidence*. See [validate.md](validate.md). |
| Languages | **Settings** > Languages is a list and a panel, like *Projects*. The list names each language with its code and three status dots (*Model*, *OCR*, *Base corpus*), each with its label and a shape per state (disc installed, half disc installing, crossed disc failed, ring missing); *+ Add language* opens the catalog and selects the language you add. The panel shows the chosen language: its name as the heading, its code, *Used by N corpora*, *Edit* and a *⋯* menu (*Language actions*) with *Remove* (unavailable while corpora use the language, with a line saying why), then the *Language model*, *OCR data* and *Base corpus* sections; *Import even if the language looks wrong* (the language-check override for base-corpus uploads) is in *Base corpus*. See [languages.md](languages.md). |
| Status bar | Along the bottom, beside the rail: the latest message on the left, running jobs with a progress bar on the right (one job is named with its project and side; with several, the count opens a list of each job, where it runs and its progress). Confirmations and notes fade after 6 seconds; a message with a link (*Translate now*, *Open the term*) stays until the next message replaces it, and is cleared when the project changes; errors stay until replaced or dismissed with their × (*Dismiss message*), which returns focus to the work area. A thin accent bar slides along the top edge, above the context header, while a request is loading. |

- Below 900 px the rail is 56 px wide: an icon and a short name per step (step 3 reads *Terms*; screen readers still hear *Terminology*). Choosing step 3 opens the full rail over the page, with the tree. It closes when you choose a link (opening an *Analysis* you are not already in keeps it open, to pick a tool), press Escape, or press or move the focus outside it.
- The narrow rail's labels are 10px, not the body size, because at the small size token they clip in Spanish and Italian in 56 px.
- First run: with an empty address and no project, the app opens on *Languages* while fewer than two languages are installed, then on *Projects* with the *New project* dialog open (`#/projects?new=1`). Until two languages and a project exist, every other screen (all except *Languages*, *Projects* and *Backup and Trash*) shows a two-step checklist instead: *Install at least two languages (n of 2)*, then *Start a project*. The first step is done at two languages (more are allowed). Finished steps are ticked, and the current step has one button that goes to the right screen (*Add language*, or *New project*, which opens the dialog).
- Empty screens come in two kinds. A *quiet hint* is a title and one sentence at the top of an analysis screen that has not run yet; the run button carries a subtle ring until there is a result, and some hints offer "Try:" chips that run the analysis with one option changed (on the Frequency list: *word forms*, *only nouns*, *with stopwords*). A *guided card* is a centred dashed card with a title, a sentence and buttons, shown when there is nothing to show and a next step exists:
  - No project selected: *Choose a project* (opens *Projects*).
  - A search with no hits (Concordance): the likely reasons, then *Clear the filter and search* when a document filter is active and *Search the exact form* after a lemma search. The word cloud offers *Clear the filter* in the same way. A filter is only cleared when you press the button.
  - An empty Termbase: *Import a glossary* and *Add terms from the Concordance*. Empty *Target terms*: *Open the Frequency list*.
- Small screens: below 640 px the Concordance shows one card per hit instead of the table (selecting, *Filter in results*, the detail strip and the arrow keys work the same; with *Source + target* a card shows both segments). Below 640 px the Concordance form shows the query, *Search*, *Options*, *+ Term* and *CSV*; *Options* summarises the unit, width and sort, lists the toggles that are on as chips, and opens the unit, width, sort and hits controls and the toggles in a panel (state is kept when the window crosses 640 px). Side panels (the document panel on Sources) sit beside the table from 1280 px, float over the right edge of the page between 640 and 1280 px, and cover the page below 640 px. Below 900 px *Projects*, *Languages* and *Terms & translations* show their list first; choosing a row shows its panel in its place (on *Terms & translations*, in place of the toolbar too) with a *Back* button, which returns to the list with focus on that row. Wide tables scroll inside their own area, not the page; from 640 px the row buttons of the analysis tables and *Target terms* stay at the right edge while the other columns scroll under them.
- Choosing a step in the rail opens the screen last used in it (step 3: the area and tool, on their side).
- Creating, renaming and deleting projects is done on *Projects*. A project's two sides are created and deleted with it.
- Screen and options live in the address (`#/concordance?side=source&q=...`): reload and bookmarks restore the search; the rail, its tree and the tabs return each screen to its last search.
- Back/forward between searches on one screen changes the address without re-running the search.
- The Validate report stays while you visit other screens (a running validation continues) until you change project.

## The steps

The rail follows the translation job. The steps guide; they never block: every step opens at any time, and a step
with nothing to show yet shows its usual empty state. Steps 3 and 4 loop: validating sends you back to the termbase.

| Step | Screens | Done when |
|---|---|---|
| 1 Project | *Overview* (`#/overview`) | a project is selected |
| 2 Texts | *Sources* on the Source side, with *Add documents* and *Read* | the Source side has at least one document |
| 3 Terminology | analysis of both sides, Target documents and terms, the termbase (below) | the termbase has at least one entry and every entry is settled |
| 4 Validate | *Validate*, *Check text* | never: validating is repeated, not finished |
| Settings | *Languages*, *Projects*, *Backup and Trash* | — |

With a project, an empty address (`#/`) opens the Overview. Before two languages and a project exist, the first-run
checklist works as described above.

### Overview

Step 1 shows the working project, one row per step: the step's number (or a tick when done), its name, a one-line
summary and one action.

| Row | Summary | Action |
|---|---|---|
| Project | name and pair (`Big wall guide · es → it`) | *Edit* opens *Projects* |
| Texts | *{n} documents to translate · {n} words* | *Add* opens *Add documents* on the Source side |
| Terminology | *{n} entries, {n} settled · {n} target documents* (singular forms for one) | *Continue* opens step 3's last screen |
| Validate | the newest saved validation report (date and flag summary), or *No saved validation yet* | *Open* opens Validate |

The counts are reloaded on each visit. Without a project, the *Choose a project* card takes its place.

### Step 3: Terminology

The rail lists step 3's areas as a tree, grouped by side:

| Group | Area | Screens |
|---|---|---|
| *Source · es* | *Analysis* | Frequency list, Concordance, Collocations, N-grams, Dispersion plot, Keyness, Word cloud, Related terms |
| | *Dropped words* (with their number) | The Source side's [stop list](termbase.md#reviewing-candidates) |
| *Target · it* | *Documents* (with their number) | The Target side's *Sources*, with *Add documents* and *Read* |
| | *Analysis* | The same tools |
| | *Terms* (with the number of words not yet used as a translation) | *Target terms* |
| | *Dropped words* (with their number) | The Target side's stop list |
| *Termbase* | *Terms & translations* (*settled/total*) | The [termbase](termbase.md#terms--translations) |

- *Analysis* lists its tools only while you are in it, and each side reopens its own last tool. A query typed in
  Concordance is not carried over: the other side is another language.
- The Source documents belong to step 2 only. Step 3 remembers its last side separately from step 2, which is always
  the Source side.
- A line above the work area names the place: *Source analysis · Spanish › Frequency list*, *Target documents ·
  Italian*, *Target terms · Italian*, *Source dropped words · Spanish*, *Termbase · es → it › Terms & translations*. The context header gets a top edge in the group's
  colour (teal for Source, coral for Target, amber for Termbase). On *Add documents* and *Read* the back link takes
  the line's place, and *Documents* stays marked in the tree.

The side is in the address on every screen shown for one side (`#/concordance?side=target`). Word links keep it,
the termbase's *All lines (N) in the Concordance* opens the Target side, and a reload, a bookmark or a shared link
opens that side directly. The working corpus follows the address; without the parameter, the last side used is
kept. Validate, Check text and the
Overview have no side (*Check text* checks against the working side, and its heading says which).

### Across the sides

- ***Translate now.*** After *+ Term* saves a new entry on the Source side, the confirmation in the status line
  offers *Translate now*, which opens *Terms & translations* with that entry's panel (`#/termbase?concept=<id>`).
- ***Add as candidate for…*** On the Target side a word never becomes a new term. The actions that create a term
  from a word on the Source side become *Add as candidate for…*: *+ Term* in Concordance and the analysis
  tables (the row button **⇄**), Ctrl/Cmd+E, and *Use for…* in *Target terms*. It opens a picker of the project's termbase entries
  (a search box and the list, A to Z); the default is the entry last opened in the termbase in this session.
  *Add* adds the word as a `candidate` translation of the chosen entry, with the panel's rules: the empty pair is
  filled first, at most 10, no duplicate in any case. A refusal is shown in the status line and the picker stays
  open. The confirmation offers *Open the term*.
- ***→ Terms*** sits beside it wherever a Target analysis names a word: the rows of the frequency list, keyness,
  n-grams, collocations and related terms, the searched word and the selected hit in Concordance, and the plotted
  word in Dispersion (not for an advanced query). The word cloud has neither.
- ***Target terms*** exists on the Target side only: the words kept with *→ Terms* in the analysis tables. *Use for…*
  takes one word at a time; the word **stays** in the list, and the *Used for* column links the entries it
  translates. Each row has *Use for…*, *Drop*/*Restore* and *Remove*. The *In termbase* badges and *Only not in
  termbase* work there, matched against the termbase translations. An old `#/candidates` address on the Source side
  opens *Terms & translations*.

## Visual conventions

Keep every screen the same way.

- **One icon per action**, drawn in `lib/ui/Icon.svelte` (never a text glyph such as × or ✎):

  | Icon | Action |
  |---|---|
  | **+** | *+ Term*: add to the termbase |
  | two arrows | *Candidate for…* / *Use for…* |
  | bookmark | *→ Terms*: keep in *Target terms* |
  | crossed-out eye | *Drop* |
  | back arrow | *Restore* |
  | pencil | edit, rename, *Correct…* a lemma |
  | bin | remove or delete (red when for good) |
  | cross | close or dismiss |

- **Rows** of a table or list show the icon alone (`IconButton`), with a tooltip. **Toolbars and panels** show the same icon beside its label (`Button icon=…`). Dialog buttons and menu items are text.
- **Tables** fit the width from 640 px: headers wrap, a cell cut short shows its value in a tooltip, and nothing scrolls sideways. Every column header explains its column in a tooltip. A status badge follows the word it is about.

## Keyboard

| Key | Action |
|---|---|
| `/`, Ctrl/Cmd+K | Go to Concordance, focus query (filled with a short selection). Off while a dialog is open. |
| ↑ ↓, PageUp/PageDown, Home/End | Move through rows of a focused table. |
| Enter | Open the selected row (edit document). On *Terms & translations*, Enter on a focused term or translation opens its panel. |
| Ctrl/Cmd+E | Add the selected concordance hit or selected text as a term (on the Target side: as a candidate for an entry). |
| A / D | *Target terms*: *Use for…* / drop (or restore) the selected row. |
| 1–9 | Term dialog: use the matching example sentence. |
| Esc | Close a dialog, or the panel of *Terms & translations*. |
| ? | List shortcuts. |

- Plain-key shortcuts are off while typing in a field.
- Remap in the **?** overlay: select a key, press the new one (Esc cancels). Stored in `localStorage` key `corpora.keys`. *Restore default keys* resets.
- Buttons show their key in the tooltip.

## Interface language

- English, Spanish, Italian. First visit follows the browser language.
- **EN / ES / IT** switch changes it at once, no reload; choice stored in the browser.
- Tables sort and numbers format by the chosen language.
- Not translated: server messages (errors, language-check wording, job progress) and your data.
