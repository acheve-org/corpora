# Job analysis

The **Job** screen analyses a text you are about to translate. Input: DOCX, PDF, TXT, HTML, or pasted text.

To check a translation once it is done, use the **Validate** tab next to it: see [validate.md](validate.md).

The report compares it with the current side of the project (the side chosen with the **Source / Target** switch, narrowed by the document filter) and the project's termbase. Saved reports belong to that side: switch side to see the other side's reports. On the Target side, **+ Term** is hidden (terms are created from the Source side, see [termbase.md](termbase.md#adding-terms)).

| Section | Content |
|---|---|
| Coverage | Share of content words whose lemma occurs ≥ *N* times on the side (default 3); share seen at all; number of distinct words below the threshold. |
| Gaps | Words with little or no evidence on the side, least first. **+ Term** button each (Source side). |
| Key terms | Words characteristic of the text versus the language's base corpus (log-likelihood, ≥2 occurrences). No base corpus: most frequent words instead. |
| Termbase terms | Entries whose source term occurs (word form or lemma): count, first sentence, all translations with status. Forbidden ones struck through. |
| Repeated phrases | 2–4 words, no stopword at the edges, with their existing use on the side. |

*Glossary for this job* exports the termbase terms as TBX, Excel or CSV.

## Privacy

- The text is analysed, then forgotten. Nothing is added to any corpus; by default nothing is kept.
- Runs as a background job.

## API

| Call | Purpose |
|---|---|
| `POST /api/corpora/{id}/analyse-job` | Start (`id`: the side's corpus, `source_corpus_id` or `target_corpus_id` of the project). |
| `GET /api/jobs/{id}/result` | Report. |
| `...?section=gaps\|key_terms\|known_terms\|phrases&format=csv` | One table as CSV. |
| `...?format=xlsx` | Whole report as one workbook (Summary sheet + one sheet per table; cells always text). Also per saved report. |

## Saved reports

- *Save report* stores the report (not the text). It appears under *Saved reports*; *Open* restores it after a restart or reload. Table flags (in termbase, dropped) are recomputed on open.
- **Keep the text**: tick *keep the text with a saved report* **before** analysing. *Show the text* then displays it with termbase hits underlined and forbidden translations struck through (same as *Check text*).
  - Off by default: client texts are confidential.
  - Text exists in memory only until you save.
  - Deleting a report deletes its text.
- Reports go to the Trash with their project and are removed when it is deleted for good.
- Included in a full SQLite backup; not in the portable `data.json` (re-run after restore).
- *Leverage estimate*: needs aligned texts, which are not available in this version; see [aligned-texts.md](aligned-texts.md#segment-lookup-match-percentages).
