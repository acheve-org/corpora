# Term panel: show which side each piece of information belongs to

Size: small change (frontend only).

## Why

The panel that opens when a term is selected in the Termbase holds a lot of information, and it is hard to
tell what belongs to the Source and what to the Target. The app already marks the sides with color (teal for
Source, coral for Target) in the menu and page headers. The panel does not, and draws Target things
(translation names, share bar, "All lines" link) in the Source color.

**Not a goal:** removing or folding information. **Failure:** a panel that looks louder but no easier to scan.

## Approaches

| Approach | Trade-off |
|---|---|
| A. Colored labels and text only | Smallest, but the boundary between sides stays weak |
| **B. Colored top edge on each section (chosen)** | Clear boundary, matches the page headers; a little more height |
| C. Tinted section backgrounds | Strongest, but needs a new soft coral and competes with row selection and highlights |

## Design

Each side section has a 3px top edge in its color and a small label in that color: side and language, such
as "Target · Spanish". Source uses `--accent`, Target uses `--area-target`.

### Concept panel (`ConceptPanel.svelte`)

1. **Neutral top row:** origin and updated date; Edit details, Delete, Close. These belong to the whole entry.
2. **Source section:** term heading, grammar, hits, example, synonyms.
3. **Target section:** add-translation box (first, under the label, as today), translations table, footnote,
   lines of the selected translation.

Inside the Target section, translation names, share bars and the "All lines" link change from teal to coral.

### By-translation panel (`TranslationView.svelte`) — Claude's proposal

The order stays as it is, with each block marked:

1. **Target:** term heading, hits (Close stays beside the heading).
2. **Source:** the table of source terms it translates; its links stay teal.
3. **Target:** the lines.

## Unchanged

Status and domain colors, word highlights, buttons, form controls, focus rings, the lists on the left, and
all behaviour.

## Constraints

- Color is never the only signal: the text label says the side.
- Readable in light and dark themes; add any new text/background pairs to `frontend/tests/contrast.test.ts`.
- Works in the narrow (stacked) layout.

## Left to the builder

Spacing, how the section wrapper is shared between the two panels, and label wording keys.
