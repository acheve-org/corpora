# Termbase: one page for terms and translations

Design, 2026-12-10. Size: a project.

Visual reference (local, git-ignored): `.superpowers/brainstorm/55761-1796919080/content/all-decisions.html`. Where mockup and text differ, the text wins.

## Intent

Building the termbase should be usable and intuitive. *Entries* and *Translations* are two views of one thing: how a source concept is said in the target language. Today:

- Terms and translations are many-to-many, but a row is one pair, so this is invisible.
- The work is not sequential, yet *Translations* pushes a queue (*Save and next*, *Skip*).
- The details panel cannot be closed.
- `es→it` repeats on every row.

## Goals

1. One page replaces *Entries* and *Translations*.
2. Many-to-many is visible from both ends.
3. Work on any term in any order; every action saves at once.
4. Translations are suggested from the project's *Target terms*.
5. Synonyms can be joined and separated.

## Non-goals

- Suggestions from anywhere but *Target terms* (no spelling similarity, no mining the target documents, no dictionary or external service). May come later.
- A linking board.
- Moving *Target terms* out of browser storage.
- Changing import and export formats.

## Anti-goals

- Any queue, wizard or Save button on this page.
- Joining two terms because they share a translation, without the user asking.
- Losing something users can do today (filters, bulk actions, import, export, concordance lines, evidence).

## Approaches considered

| Approach | Trade-off | |
|---|---|---|
| A. One page: list + panel, switchable by source or by translation | Scales to hundreds of terms; bulk, import and export must fit on one page | **Chosen** |
| B. Linking board | Most vivid many-to-many; unreadable when large, no room for evidence | Rejected |
| C. Keep two pages with separate jobs | Smallest change; still two views of one thing | Rejected |

## Design

### Navigation

- Step 3's tree, *Termbase* group: one entry, **Terms & translations**.
- Old `translations` addresses open the new page, keeping the chosen concept.
- *Translate now*, *Candidate for…* confirmation and the Validate report open the page with that concept's panel.

### The list, *By source term* (default)

- One row per **concept**; its source terms (synonyms) are stacked in the row.
- Columns: checkbox, source term(s), translations as chips, hits in the Source texts. Sorted by hits, most first.
- No language pair anywhere on rows or panel.
- Chips: approved = green with ✓; forbidden = struck through, red; others = plain. Status must not rely on colour alone.
- A translation shared with another concept is flagged under the row (*protezione also: protección*).
- No translation: *no translation yet*.
- Top bar: *By source term / By translation*, search, *All / To settle (n)*, more filters (status, domain, part of speech, modified since), *n of m settled*, *+ Term*, *Import*, *Export*.
- **Settled** = has an approved translation (unchanged).

### The panel

Closed by default; the list then has the full width. Opens on a row click. Closes with ✕ or Esc. On narrow screens it replaces the list, with Back (as *Translations* does today).

- Header: source term(s), part of speech, gender, hits and texts, one example, *Edit details*, *Delete*.
- *Synonyms* line (below).
- Translations table: translation, hits, docs, share, domain, *Also translates*, status, ×. Measured on the whole Target corpus, as today.
- Clicking a translation shows its concordance lines and *All lines in the Concordance*.
- Add a translation: type and press Enter, or click a suggestion.
- Saving: adding a translation or changing its status stores the status, the measured evidence and a target example at once.
- Today's limits stay: no duplicates (any case), 10 translations per concept.

### Suggestions

- Source: the project's *Target terms* for the target language, whichever side is current.
- Shown: every word there that is not already a translation of this concept. A word used elsewhere is labelled *used for arnés*.
- Click adds it as a `candidate` translation.
- Nothing to show: say how to get suggestions (*→ Terms* on the Target side) and link to the Target word list.

### By translation

- One row per distinct translation (any case): translation, the concepts it serves as chips (with status), hits in the target texts.
- Its panel lists those concepts: status, ×, *Same meaning?*. Clicking a concept opens it in *By source term*.
- Concepts with no translation do not appear here.

### Synonyms

Join:

- *+ Add synonym* in the panel: a search over existing terms (picking one joins its concept) with *Add "x" as a new term*.
- Tick two or more rows, *Mark as synonyms*.
- *Same meaning?* next to a shared translation.

After joining: one row, translations pooled, hits added up, a confirmation with **Undo**.

**A concept's translations and statuses apply to every one of its source terms**, everywhere: this page, validation (already so), *Check text*, concordance term marks and exports. Today *Check text* and the concordance marks work per pair and must follow the concept.

Separate: × beside a synonym gives that term its own concept, with the translations it brought.

Plurals and other forms of a lemma are still grouped automatically.

### Bulk actions

Ticking rows offers *Mark as synonyms* (two or more), *Status*, *Domain*, *Delete*. *By source term* only.

### Target terms page

- A word used as a translation **stays** in the list.
- New *Used for* column; *Use for…*, *Drop/Restore* and *Remove* per row.
- The tree's waiting count counts only unused words.

## Constraints

- Interface strings in en, es and it; colour contrast and keyboard access as in `docs/accessibility.md`.
- Existing termbases keep working: no data lost, concepts as they are now.
- Everything the removed screens did over the API stays covered by tests.
- Update `docs/termbase.md`, `docs/interface.md`, `README.md`.

## My calls (not discussed; check these)

1. **Bulk *Status*** sets every translation of the ticked terms. It asks first when that is more translations than ticked rows. Rows with no translation block statuses that need one, as today.
2. **Join with a clash** (same translation, two statuses): the stronger wins, in validation's order: approved, forbidden, admitted, superseded, candidate. The confirmation names it.
3. **After joining**, a newly added translation stays with the concept's first term if you later separate them.
4. ***Edit details*** opens today's term dialog for the concept's first entry; each translation row also has an edit button for its own (target gender, notes, target example). Editing a translation inline in the table goes away.
5. **Sorting** by term, hits or last change. Sorting by part of speech or domain goes away; both remain filters.
6. **Filters** keep a row if any of its translations matches.
7. **Suggestion order:** unused words first, then by frequency.
8. **Bulk changes do not re-measure** evidence. The *Saved: N hits on date* line goes, since the panel shows live numbers.
9. **× on a translation** behaves as today (to Trash; a term's last one is emptied instead).

## Left to the builder

- Storage of concepts and pairs, API shape, how Undo works.
- Component split, route name, loading of target hits for *By translation* so a large termbase stays responsive.
- Exact wording and spacing.
