# Translations: settle each term against the target corpus — design (piece 2)

## Intent

The user is a professional translator, fluent in the source language and native in the target language.
What they lack is the **domain language** on the target side. For a source term ("hamaca" in a Spanish
big-wall climbing text), they bring candidate translations from their own dictionaries and translation
tools ("portaledge", "tenda pensile", "amaca"). They need the target reference documents to tell them
which candidates the Italian domain really uses, how often, and in what contexts. Then they record the
decision in the termbase.

So piece 2 is a **comparison bench for candidate translations, with a worklist**. It does not suggest
translations: the candidates come from the translator. It does not try to find terms the translator has no
candidate for either: for that the translator uses other tools.

Roadmap context: piece 1 (project language pair, Source and Target sides) is done. Piece 3 validates a
translation against the termbase and the target corpus, and piece 4 reorganises the rail around the flow.

## Goals

- A **Translations** tab in the Terms area. It holds a worklist of the project's termbase entries
  (concepts) that are not settled yet, ordered by frequency in the texts to translate, with progress
  ("12 of 57 settled").
- For the selected entry, the translator adds candidate translations. For each candidate the bench shows
  evidence from the **Target** corpus:
  - hits and hits per million
  - in how many target documents it appears
  - its share among the candidates
  - a **domain / general** signal against the target language's base corpus
  - concordance lines
- The translator sets each candidate's status (approved, admitted, forbidden, or left as candidate) in
  place. *Save and next* stores the translations, their statuses and their evidence on the entry, then
  moves to the next entry.

## Non-goals

- Suggesting translation candidates (no dictionary, no machine translation, no statistical guesses).
- Discovering target terms with no candidate.
- Re-enabling term creation from the Target side's analysis screens ("use as translation for…"). It stays
  hidden, as in piece 1, and may come back later.
- Aligned texts and translation memories (piece 3 decides).

## Anti-goals

- Presenting a statistic as a verdict. The bench shows evidence, and the translator decides. Nothing gets
  a status the translator did not set.
- Losing rejected candidates. A rejected candidate is kept as `forbidden`, so piece 3 can flag it in a
  draft.
- Counting only exact forms. Inflected forms of a candidate count too, so "portaledges" and "amache" are
  found.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | A new *Translations* screen in Terms: a worklist plus a comparison bench | It follows the job's order (source term → candidates → evidence → decision) and makes progress visible. Cost: one new screen and one compare endpoint; concordance and frequency are reused. |
| B | The bench inside the existing Termbase detail panel | No new screen, but the panel is narrow for side-by-side evidence and there is no sense of what is left. |
| C | Comparison in the Target-side Concordance, plus "use as translation for…" | The most flexible for exploring, but the source term is not on screen and there is no list to work through. |

The user chose A and approved the mockup.

## Decided

### Worklist

- **Unit:** a termbase **concept** (the rows sharing `concept_id` in the current project). It is labelled
  by its first source term, with the other source synonyms listed in the entry header.
- **Settled:** the concept has at least one translation with status `approved`. **To settle** is
  everything else, including concepts that only have candidates or admitted translations.
- **Filter:** *To settle* (default) or *All*. Each row shows the source term, its frequency in the
  **Source** corpus (lemma match for single words, phrase match for multi-word terms) and either "N
  candidates" or "settled".
- **Order:** source frequency, most frequent first; ties by source term.
- **Progress:** "{settled} of {total} settled", with a bar.
- **Empty states:**
  - No termbase entries: explain that the entries come from exploring the Source side, with a button to
    the Frequency list on the Source side.
  - Everything settled: a short message saying so.

### Entry header

The header shows:
- the source term(s), with part of speech and gender if set
- "{n} in {k} texts to translate" (count in the Source corpus)
- one example sentence from the Source corpus, using the entry's stored `context` if it has one,
  otherwise the first example from the existing *examples* function

### Candidates

- **Adding:** you type a candidate and press Enter, and it becomes a chip. Multi-word candidates are
  allowed. A candidate the entry already has (any case) is not added twice.
- **Storage:** each candidate is a translation of the concept, that is a `terms` row in the same concept:
  - `src_term` is the concept's first source term
  - `tgt_term` is the candidate
  - `status` is `candidate`
  - the other source synonyms are not duplicated per candidate
  
  This reuses the existing concept model, so the Termbase screen, export and Check text see the
  candidates with no extra work.
- **Persistence:** the candidate is saved as soon as it is added, so leaving the screen loses nothing.
- **Removing:** removing a chip moves that row to the Trash, like deleting a term today.
- **Existing translations:** they appear as candidates on the bench with their current status, so you
  can re-weigh them.
- **The entry's empty row** (*my call*). An entry made while exploring the Source side is a row with
  `tgt_term = ''`. The first candidate added **fills that row's `tgt_term`** rather than adding a second
  row.
  - Removing the last candidate **empties `tgt_term` again** instead of trashing the row, so the entry
    never disappears from the worklist by accident.
  - "N candidates" counts the concept's distinct non-empty translations.
  - Source-synonym rows (another `src_term`, empty `tgt_term`) are left alone and are not shown as
    candidates.
- **Limit** (*my call*): at most 10 candidates per entry. The 11th is refused with a short message.
- **Superseded** (*my call*): the status select offers all five termbase statuses, superseded included, so
  an existing superseded translation shows as it is and is never changed silently.
- **Lemmatising the candidate** (*my call*): before counting, the candidate is lemmatised with the target
  language's model, the one already used to annotate the Target documents. So "amache" and "portaledges"
  are counted under their base form. The table shows the base form used when it differs from what was
  typed.

### Comparison table

There is one row per candidate. All counts come from the project's **Target** corpus (live documents,
whole corpus, ignoring the document filter).

| Column | Meaning |
|---|---|
| Candidate | The candidate. Clicking the row shows its concordance lines below the table. |
| Hits · /M | Occurrences, counting inflected forms (lemma match for one word, phrase-of-lemmas match for several), and per million tokens of the Target corpus. |
| Docs | The target documents it appears in, out of the total ("11/41"). |
| Share | Its hits as a share of the hits of all candidates in the table, with a bar. |
| Domain | `domain` when the candidate is clearly more frequent in the Target corpus than in the target language's base corpus (log-likelihood keyness, positive and significant). `general` when it is not. `not found` with 0 hits. `no base corpus` when the language has none. |
| Status | A select: candidate, approved, admitted, forbidden. It is the existing termbase status. |

- **Not found:** a candidate with 0 hits says "Not found in the target documents". The hint says to add
  more target documents, not that the word is wrong.
- **Footnote:** under the table, one line explains *Domain* and says counts include inflected forms.

### Concordance under the table

- Clicking a candidate shows its KWIC lines from the Target corpus, reusing the concordance function: the
  first 20 lines, plus a link that opens the full Concordance screen on the Target side with that query.

### Saving

The comparison runs automatically whenever the entry is opened or its candidate list changes; there is
no Compare button (*my call*). *Save and next* is disabled while a comparison is loading.

*Save and next* sends the statuses to one server call that **measures again and writes in one
transaction**, so the stored evidence always matches what was decided (*my call*). It does three things:
1. It writes each candidate's status. The existing rule applies: every status except `candidate` needs a
   translation, which candidates always have.
2. It stores the evidence on each candidate row:
   - hits, docs, total docs
   - per million
   - the domain verdict
   - the date measured
   - one target example sentence, the first concordance line as a sentence
3. It moves to the next entry of the current filter.

*Skip* moves on without saving status changes. Candidates themselves were already saved when added.

### Data model

New columns on `terms`, in one migration (v18):
- `tgt_context TEXT NOT NULL DEFAULT ''`: an example sentence in the target language
- `evidence TEXT NOT NULL DEFAULT ''`: JSON `{hits, docs, total_docs, per_million, domain, measured}`,
  empty when never measured

The existing termbase screens show `tgt_context` in the detail strip. `evidence` stays bench-only
(*my call*: the numbers age as the corpus grows, so they are shown with their date, only where the
decision is made).

### API

- `GET /api/projects/{id}/translations?filter=open|all` returns the worklist: the concepts with their
  source terms, source frequency, translation count, settled flag, and the totals for the progress bar.
- `POST /api/projects/{id}/compare` takes `{candidates: [str]}` (at most 10) and returns one row per
  candidate with the table's columns plus the base form used. It is computed on request and not stored.
- `POST /api/projects/{id}/translations/{concept_id}/candidates` takes `{candidate}`. It applies the
  empty-row and limit rules above.
- `DELETE …/candidates/{term_id}` removes a candidate, applying the rules above.
- `POST /api/projects/{id}/translations/{concept_id}/save` takes `{statuses: {term_id: status}}`. It
  re-measures every candidate of the concept and writes the statuses, `evidence` and `tgt_context` in one
  transaction. It returns the next entry's concept id under the given filter.
- Plain edits stay on the existing `/api/terms` endpoints.

### Export

*My call*:
- **TBX:** `tgt_context` exports as the target term's `context`.
- **Excel/CSV:** `tgt_context` gets a *Target context* column.
- **Evidence:** not exported.
- **Import:** reads *Target context* back.

### UI language

All strings go in en, es and it. The screen talks about "translations" and "candidates", never about
"rows" or "pairs".

## Left to the builder

- The exact significance threshold for *domain*. Reuse the keyness code's conventions, for example LL ≥
  3.84 with the Target corpus over-representing.
- The phrase-of-lemmas matching for multi-word candidates. Reuse the existing search with `unit=lemma`.
- Keyboard: Enter adds a candidate. A shortcut for *Save and next* is welcome but not required.
- Small screens: below 900 px the worklist and the bench stack, like Projects.
- Tests: pytest for the two endpoints, the migration and the evidence fields; Vitest for the screen;
  one Playwright flow (add candidates → compare → approve one → Save and next).
