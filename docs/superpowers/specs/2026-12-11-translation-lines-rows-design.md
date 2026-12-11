# Term panel: each translation opens its own lines

## Intent

In the Termbase entry panel, with more than two translations, it is not obvious
how to pick one and see its lines. The lines sit below the whole table, the only
control is the translation's name (which does not look clickable), and a faint
row tint is the only sign of what is selected. The screen is already crowded.

## Goals, non-goals, anti-goals

- Goal: a visible control per translation, with its lines right under its row.
- Non-goals: the "By translation" view, the server, which lines are fetched.
- Anti-goal: a panel that is taller or busier than today before any click.

## Approaches

- **A. Rows that open (chosen).** Visible control, lines where you clicked, two
  can be compared. The rows below move down when one opens.
- B. Tabs above the lines. Smallest change, but names appear twice and the lines
  can still be off screen.
- C. A preview under every row. No clicking, but much taller.

## Design

- Each translation that was found in the Target documents gets a **Lines** toggle
  button beside its name, with a chevron and `aria-expanded`.
- Opening it shows that translation's lines directly under its row, spanning the
  whole table, in both the wide and the narrow layout. It keeps the "All lines
  (n) in the Concordance" button.
- Several rows can be open at once.
- When the panel opens, the first found translation is open, as today.
- Open rows stay open when the entry is reloaded (a status change, a new
  translation), and closing all of them stays that way.
- The block below the table goes, and with it the "Click a candidate…" hint
  (`tr.linesHint`, in all three locales).

## Builder's calls (mine, correct them if wrong)

- The translation's name becomes plain text: one control per row, not two.
- Not found, not yet measured, and past the compare limit: no button. "Not found"
  already says why.
- Inside a row, the "Lines of …" heading is hidden visually but still names the
  region for screen readers.

## Testing

Component tests in `frontend/tests/ConceptPanel.test.ts`: the default open row,
opening a second one, closing, and no button on a translation that was not found.
Check the real screen in both layouts.
