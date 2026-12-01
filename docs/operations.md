# Operations

## Backup and trash

- Data lives in the `corpora-data` volume (`CORPORA_DATA_DIR`).
- **Backup and Trash** screen:
  - Whole database: zip with a consistent copy of the database.
  - Single projects: export and import. An export (format version 2) carries the project's pair and both sides. On import, a project merges into an existing live project with the same name **and** the same pair; a same-name project with another pair is created as `name (2)`, `name (3)`… Each side lands on the matching side by its role. A file without a pair, or from an older version of Corpora, is refused.
  - Optional passphrase for encrypted backups: [security.md](security.md#encrypted-backups).
- Volume-level backup:

```bash
docker run --rm -v corpora-data:/d -v $PWD:/b alpine tar czf /b/corpora-backup.tgz -C /d .
```

- Deleted projects, base corpora, documents and terms stay in the Trash 30 days (adjustable), then are removed.
  - A deleted project is **one** row (*Projects*), with its pair: both sides, their documents, its termbase, stop list and saved validation reports go and come back with it. A project's side cannot be trashed or restored on its own.
  - *Base corpora* are listed apart. Documents and terms trashed one by one stay listed while their project is live; they are hidden, and purged, with the project.

## Database upgrades

- Schema versioned with `PRAGMA user_version`; migrations in `db.py`.
- Before migrating, a copy is written beside the database: `corpus.db.bak-v<old version>`.
- A database from a newer Corpora is refused, not corrupted.
- **v17 (projects with a language pair)**: a project now translates from a fixed source language into a fixed target language and owns two sides. Projects made before it have no pair and cannot be given one, so the first start of this version **deletes** all projects, their working corpora (documents, annotations, job reports, trashed ones included), every termbase entry and every stop list. Languages, base corpora (live or trashed) and settings are kept. The general termbase is gone with it. Nothing is lost for good: the usual pre-migration copy (`corpus.db.bak-v16`) holds the old data. To keep working on an old project, create it again with its pair and re-add its documents.
- Before v17, migration v15 made projects mandatory for working corpora and created a project named `General` for corpora without one; v17 deletes it with the rest.
- **v21 (no Job tab)**: saved Job analysis reports are deleted; validation reports stay.

## Logging

| Variable | Effect |
|---|---|
| `CORPORA_LOG_LEVEL` | Default `INFO`. |
| `CORPORA_LOG_FORMAT=json` | One JSON object per line. |
| `CORPORA_SLOW_MS` | Default 1000; `0` = off. Slower requests and concordance queries log as warnings. |

- Background jobs (imports, re-annotation, validation) log when queued, started, done, rejected.
- 5xx responses and job crashes log with stack trace.

## Offline spaCy models

For installs without GitHub access at build time:

```bash
# on a machine with internet (--dry-run lists URLs)
uv run python scripts/fetch_model_wheels.py wheels --size lg --langs es it   # any catalog languages
# on the target
uv pip install --no-index --find-links wheels es_core_news_lg it_core_news_lg
```

- Docker: mount the directory, set `SPACY_WHEELS=/wheels`. The Languages screen and `download-models` install from it instead of downloading.
- OCR data offline: put the `<code>.traineddata` files in a directory and set `TESSDATA_FILES` to it.

## Performance

Scripts:

```bash
uv run python scripts/make_sample_corpus.py --lang es --words 1m --db /tmp/s.db   # synthetic, seeded; 100k, 1m, 5m or any number; 1M words < 10 s
uv run python scripts/bench_analyses.py --words 1m                                # times every analysis; touches no data outside its temporary database
```

Timings in ms (synthetic Spanish corpus, one run, Apple-silicon laptop, SQLite, no precomputed counts; before → after an optimisation):

| Analysis | 1M words | 5M words |
|---|---:|---:|
| frequency (lemma) | 653 → 546 | 3,620 → 2,998 |
| frequency (form) | 989 → 881 | 5,422 → 4,619 |
| concordance, frequent / mid / rare word | 13 / 8 / 1 (unchanged) | 32 / 15 / 6 (unchanged) |
| concordance, wildcard | 69 → 64 | 354 → 343 |
| collocations, frequent word | 429 → 432 | 2,291 → 2,244 |
| collocations, mid word | 398 → 302 | 2,134 → 2,130 |
| n-grams (3, form) | 2,048 → 1,655 | 10,330 → 9,213 |
| keyness vs reference | 912 → 878 | 4,660 → 4,686 |

- 1M words: nothing over 5 s.
- 5M words: slow are n-grams (~9 s) and `form` frequency (4.6 s). Cost is a scan of `tokens`; a precomputed per-corpus count table would be the next step.
- Concordance stays in milliseconds (lemma/form indexes).
- Results identical before and after (compared on a generated corpus; statistics tests unchanged).

## Known limitations

| Area | Limitation |
|---|---|
| OCR | Optional ([importing.md](importing.md#ocr-optional)); accuracy depends on the scan. |
| URLs | No JavaScript rendering: pages that need it fail to extract. Extraction is heuristic: review the preview. No `robots.txt` handling (you choose the URLs). |
| URL safety | Private/internal addresses blocked (`ALLOW_PRIVATE_URLS=1` overrides). The name is resolved once per request and the connection goes to that address (certificates still verified against the host name), so DNS changes cannot reach internal addresses. |
| Authentication | None unless `CORPORA_PASSWORD` is set ([security.md](security.md)); otherwise bind to localhost only. |
| Models | `sm` models make lemma/POS errors; use `lg` (Docker default). |
| Language check | Compares stop words of the languages you set up; needs at least two ([importing.md](importing.md#checks-on-import)). |
| Jobs | Kept in memory; a restart forgets their status. Imported documents stay. |
