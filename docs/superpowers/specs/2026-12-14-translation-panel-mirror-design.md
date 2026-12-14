# Termbase: make the "By translation" panel mirror "By source term"

## Intent

The two side panels of the Termbase page are not consistent. "By source term" is the model: the side you
look from shows its term, its count and one example line; the other side lists what matches it, and each
match opens its own lines. "By translation" must do the same, turned around.

## The panel

    TARGET
      <translation>                               [Close]
      42 occurrences in 7 of 12 texts
      <one example sentence containing it>

    SOURCE
      Translates        Status      Actions
      anchor · belay    [approved]  x            [Lines ^]
          anchor   ...left anchor right...        All 30 lines
          belay    ...left belay right...         All 28 lines
      protection        [candidate] x            [Lines v]

- The example is chosen as on the source side: the stored target context of one of the rows carrying the
  translation, else an example sentence from the Target corpus. None found: nothing is shown.
- The third block, with the translation's lines, goes away.
- Each entry found in the Source texts has a Lines button. The first such entry opens by itself once; after
  that only the user opens and closes. An entry not found has no button and says it was not found.
- An entry with several source terms shows one group of lines per term found, each with its own
  "All N lines" link, which opens the Concordance on the Source side.
- Status, remove, *Same meaning?* and clicking the entry to open it stay as they are.
- The list of translations on the left does not change.

## Approaches

1. **Lines per entry** (chosen): mirrors the other panel, and each line is tied to its entry.
2. **One combined list under the table:** shows more at once, but hides which entry a line belongs to.

## How (builder's call)

- The query counted for a source term (as written, else its base form) is decided on the server. Add a small
  read endpoint giving, for a concept, each source term found with that query and its hits; the lines then
  come from the existing concordance endpoint.
- Reuse `TranslationLines.svelte`, telling it which corpus and side it shows.
- The target example needs no new endpoint: the examples endpoint exists.
- Update `docs/termbase.md` where it describes the panel.

## Non-goals

The "By source term" panel, the lists, and how hits are counted.
