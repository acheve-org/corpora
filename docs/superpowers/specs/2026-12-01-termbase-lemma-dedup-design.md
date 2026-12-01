# Termbase: recognise a term by its lemma when adding it

## Why

"pared" and "paredes" can both be added as separate termbase entries, though they are one term. The termbase's
duplicate rule and its concept grouping compare exact (case-folded) source terms, while the rest of the app
(the "in termbase" flag of the analysis tables, termbase hits in texts) already matches by lemma. Adding a term
right after searching a form makes this common: the form searched is often not the lemma.

## Goals

- When a source term has the same lemma as an existing entry of the project, the user is told before saving.
- Same lemma + same translation is a duplicate and is refused (today's exact rule, lemmatised).
- Same lemma + different translation is allowed: it is a synonym and joins that entry's concept.
- When the typed single word is not in its lemma form, offer the lemma ("Use *pared*").

## Non-goals

- No silent rewrite of what the user typed; no automatic lemmatisation of phrases (spaCy breaks agreement:
  "paredes maestras" → "pared maestro"). Phrases are stored as typed and only *compared* by lemma sequence.
- No clean-up of duplicates already in the termbase.
- Translations (target side) are not compared by lemma; "same translation" stays case-insensitive exact.

## Approaches

- **A. Check while typing (chosen).** A lookup endpoint returns lemma matches and the suggested lemma; the term
  form shows a notice under the source field. The server still refuses lemma duplicates. The user sees the match
  before saving; one extra light request per (debounced) edit.
- B. Server answers 409 with the matches, the form asks "add as synonym anyway?" and resends with a confirm flag.
  Simpler front end, but the user only learns on Save and every client must handle the round trip.

## Design

- **Lemma key.** A source term's key = the lower-cased lemmas of its tokens joined by spaces, computed by the
  pipeline of the project's source language (lemma fixes apply). Reuse the per-term lemma cache of `termhits.py`
  (move the helper to where both can use it). No schema change.
- **Lookup.** `GET /api/terms/lemma-matches?project_id&src_term` → `{lemma: "pared" | null, matches: [{id,
  src_term, tgt_term, status, concept_id}]}`. `lemma` is set only for a single word whose lemma differs from the
  typed form. Matches are live entries of the project whose lemma key equals the typed term's, exact forms
  included.
- **Term form** (`term.svelte.ts` / its dialog): on source-term input (debounced), call the lookup and show:
  `"pared" is already in the termbase (approved → wall). Saving adds this as a synonym.` plus a
  `Use "pared"` button when `lemma` is set. When editing an entry, its own row is left out of the matches.
- **Create / edit** (`POST /api/terms`, `PATCH /api/terms/{id}`): refuse (409, existing message) when a live entry
  has the same lemma key and the same translation (case-insensitive). The unique index stays as the exact guard.
- **Concepts.** `assign_concept` joins the concept of the first live entry with the same lemma key (was: same
  lower-cased source term). An explicit concept still wins.
- **Bulk adds.** Candidates basket posts through `POST /api/terms`, so it inherits the rule. Term import: a row
  with the same lemma key and translation as an entry (or an earlier row of the file) is a duplicate in the dry
  run; a different translation is added and joins the concept.

## Left to the builder

- Notice wording/placement (follow the form's existing hint styling, i18n keys in all UI languages).
- Debounce interval; whether the lookup is skipped for empty/very long input.
