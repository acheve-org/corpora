# Domain verdict popover (termbase panel)

## Intent
The Domain verdict belongs to each translation, so its explanation opens from the verdict instead of a
footnote under the table. It shows the figures behind the verdict, so a borderline case can be judged.

## Goals / non-goals
- Goal: clicking a verdict explains it, with the target and base corpus figures.
- Non-goals: changing how the verdict is calculated; storing the base figures in a translation's evidence.
- Anti-goal: a hover-only tooltip (unusable on touch screens).

## Approaches
- **A (chosen):** popover with explanation and figures. Needs one more figure from the server.
- **B:** explanation text only. Frontend only, but the verdict has to be taken on trust.

## Design
**Server** (`translations.compare`): each row also gets `base_per_million`: a number (2 decimals) when the
base corpus was searched (`domain` / `general`), otherwise `null`. Evidence keys stay as they are.

**Panel** (`ConceptTranslations.svelte`): the verdict chip is a button (same colours, `aria-expanded`,
accessible name with the term). Its popover uses `dismiss` (Esc, outside click, focus leaving), one open
at a time. It must not be clipped by the table's scrolling box, and fits the narrow layout.

| Verdict | Text | Figures |
|---|---|---|
| domain | More frequent here than in general {language}. | both |
| general | Not clearly more frequent here than in general {language}. With few hits there may be too little to tell. | both |
| not found | Not found in the target documents, so there is nothing to compare. | none |
| no base corpus | {language} has no base corpus to compare with. | target |
| not counted | The search could not be run (too many words, or it took too long). | none |

Figures: "Your target documents — {n} per million" and "Base corpus — {n} per million". A base frequency
above zero that would read as 0 shows as "< 0.1".

**Removed:** `tr.footnote`. "Counts include inflected forms." moves to `colhelp.ctHits` (the Hits header).
The Domain header tooltip stays.

## Tests
Server: `base_per_million` per verdict, evidence unchanged. Frontend: popover content per verdict, closing,
footnote gone.

## Left to the builder
Component split, popover positioning, how the figures are laid out.
