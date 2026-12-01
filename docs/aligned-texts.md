# Aligned texts and translation memories

> **Not available in this version.** A project's Source side holds only the texts to translate, and a translation-memory import would put translations there. So *Aligned texts* is hidden from *Add documents*, with the *Equivalents* and *Segment lookup* tabs and *Export TMX*; the code stays. A later version decides how earlier translations and translation memories fit (likely as target-side evidence). This page records how the features work, for reference.

## Import

| Input | Notes |
|---|---|
| TMX | Matched by language code (`es`, `es-ES`, `it_IT`…). Inline markup kept for export, dropped from the text. Units missing a language skipped. Parsed with `defusedxml`. |
| XLIFF 1.2 / 2.x | `source-language`/`target-language` or `srcLang`/`trgLang`. Units without a target skipped. |
| Two columns | `.tsv`, `.csv` (comma, semicolon or tab) or a `.docx` table; column order decides. |
| *Align two documents* | Original + translation (DOCX, PDF with text layer, TXT, HTML). Sentences matched by length (Gale and Church) with anchors (numbers, names, closing punctuation); links 1:1, 1:2, 2:1, 1:0, 0:1. The result is a proposal to review (merge, split, delete) before anything is stored. |

- Each side is a normal corpus in its own language, linked segment by segment. Files over 5000 units are stored in parts.
- Re-annotating keeps the link; removing one side's document unlinks the other.

## Using them

- **Concordance *Source + target***: search one side, read the aligned segment. Approved termbase translations are underlined, forbidden ones struck through with ⚠; the best *Equivalents* guess gets a dotted underline. Words match by lemma.
- **Equivalents**: candidate translations of a word, scored by Dice against overall target frequency. A hint, not a verdict.
- **Segment lookup** (`POST /api/corpora/{id}/segment-lookup`): stored segments like a given one, with a match percentage (word-level Levenshtein; case, punctuation and inline tags ignored), the translation and a word diff. Not the figure a CAT tool gives.
- **Export TMX** (`GET /api/corpora/{id}/export-tmx`): TMX 1.4b, document metadata as `prop`s, inline markup written back; import → export → import gives the same segments. Checked against the TMX 1.4b content model in tests, not in any CAT tool.
