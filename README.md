<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/wordmark-dark.svg">
    <img src="docs/assets/wordmark-light.svg" alt="Corpora" height="56">
  </picture>
</h1>

Self-hosted tool for translators. A **project** is one translation job, from one language into another: its **Source** side holds the texts to translate, its **Target** side the target-language reference documents (from chosen URLs and client documents) you explore to find how each concept is said.

- Local only: one SQLite file in a Docker volume.
- No external services, except fetching the URLs you ask for.

## Features

- **Projects** with a fixed language pair (e.g. `es → it`) and two sides, Source and Target. The rail follows the job in three steps (Source texts, Terminology, Validate); step 2 is a tree in the rail (Source, Target, Termbase), with shortcuts across the sides (*Translate now*, *Add as candidate for…*).
- **Documents** from URLs (single, lists, or an index page), uploads (DOCX, PDF with OCR, XLSX/CSV, XLIFF, SRT…) and pasted text, cleaned on import; a reader and a find/replace editor to fix the stored text; tags, text types and dates to filter.
- **Analyses**: frequency, concordance (KWIC, wildcards, an advanced token query language), collocations, n-grams, keyness, dispersion plot, word cloud, related terms.
- **Aligned texts** (TMX/XLIFF import, aligning two documents, equivalents, segment lookup) are not available in this version: see [docs/aligned-texts.md](docs/aligned-texts.md).
- **Termbase** per project, in the project's direction: build terminology from any result, concepts with synonyms (grouped by lemma, or joined by you), one *Terms & translations* page that weighs your translations against the target documents, TBX/Excel/CSV import and export, term checks in concordances.
- **Validate a translation**: check a finished translation against its source and the termbase (forbidden, missing or mixed translations, highlighted in the text) and against the Target documents (wording with little or no evidence). The texts are analysed and forgotten.
- **Languages** you choose: add, edit or remove them, with a spaCy model, OCR data, a base corpus and hand corrections of wrong lemmas for each.
- Interface in English (ready for more languages); optional password and encrypted backups.

## Quick start

```bash
docker compose build            # builds the UI too
docker compose up
# open http://localhost:8000, then install the models in the Languages screen
# (a new install has no languages: add yours there; models are downloaded into `~/.spacy` when you ask)
```

Docker uses the `lg` spaCy models by default; data lives in the `corpora-data` volume.
Configuration: [Getting started](docs/getting-started.md). Backups: [Operations](docs/operations.md).

## Documentation

| Page | Contents |
|---|---|
| [Getting started](docs/getting-started.md) | Install and run, the workflow in three steps, projects and their two sides, document details and filters |
| [Importing documents](docs/importing.md) | Supported formats, PDF layout and quality, OCR, language check, near-duplicates, limits |
| [Analyses](docs/analysis.md) | Frequency, concordance, collocations, n-grams, keyness, **advanced query language**, related terms |
| [Aligned texts](docs/aligned-texts.md) | Not available in this version; how translation memories, aligning documents, equivalents and segment lookup worked |
| [Termbase](docs/termbase.md) | Adding, reviewing, importing and exporting terminology (TBX, Excel, CSV) |
| [Validate a translation](docs/validate.md) | Checking a translation against its source, the termbase and the Target documents; flags, corpus evidence, saved reports |
| [Languages](docs/languages.md) | Setting up languages, their models, OCR data and base corpora |
| [Base corpora](docs/base-corpora.md) | General-language reference corpora and how to build a reliable one |
| [The interface](docs/interface.md) | Layout, the rail and the three steps, step 2 and its tree, first-run checklist, keyboard shortcuts, interface language |
| [Accessibility](docs/accessibility.md) | Colour contrast (checked by the test suite), non-colour cues, keyboard and screen readers |
| [Password and encryption](docs/security.md) | Login, reverse proxy, encrypted backups, what is and is not protected |
| [Operations](docs/operations.md) | Backup and trash, upgrades, logging, offline model installs, performance, known limitations |

Sample TBX files to try in a CAT tool are in [`docs/samples/`](docs/samples/).

## Development

Tooling: [mise](https://mise.jdx.dev) (Python 3.14 + uv), [uv](https://docs.astral.sh/uv/) for dependencies.

```bash
mise install     # Python 3.14 and uv
mise run sync    # dependencies + small (sm) spaCy models, for development and tests only
mise run test    # pytest
mise run lint    # ruff (CI runs lint + tests on every push and PR)
mise run dev     # uvicorn with auto-reload on http://localhost:8000
```

- Python ≥ 3.12. CI tests 3.12, 3.13, 3.14; Docker and `mise.toml` use 3.14.
- Types: `uv run mypy` (basic, in CI). Coverage: `uv run pytest --cov` (printed in CI).
- Add dependencies with `uv add <pkg>`; `uv.lock` is committed.
- **Models**: the loader uses the installed size nearest to `SPACY_SIZE` (default `lg`; then `md`, `sm`). `uv sync` installs `sm`: fine for tests, not for judging lemma quality. For that, install `md` or `lg` (`python -m spacy download es_core_news_lg it_core_news_lg`) and set `SPACY_SIZE`. `GET /api/status` shows what is in use.
- **Logging, offline models, benchmarks**: [docs/operations.md](docs/operations.md).

### Layout

| Path | Role |
|---|---|
| `src/corpora/ingest/` | URL/DOCX/PDF → text (`ingest/__init__.py`), with `formats`, `cleaning`, `pdftext` and `ocr` beside it |
| `src/corpora/nlp.py` | spaCy |
| `src/corpora/terms/` | The termbase: entries and statuses, hits in running text, glossary import/export, candidate review |
| `src/corpora/language/` | The registered languages and their catalog, language checks, spaCy model installs, OCR data |
| `src/corpora/analysis.py` | All statistics (SQL + Python) |
| `src/corpora/main.py` | The app: lifespan, middleware, the routers, and the built UI from `static/` |
| `src/corpora/api/` | The HTTP API, one router per area (`documents.py`, `terms.py`, `analysis.py`, ...); `deps.py` holds what they share |
| `tests/` | Python tests, one file per subject (see below) |
| `frontend/` | UI source. Build output `src/corpora/static/` is git-ignored. |
| `docs/` | User documentation, one page per topic |

### Tests

`tests/` is flat: **one file per subject, named after what it tests** (`test_termbase.py`, `test_scope.py`, `test_import.py`), not after how the tests came about. When a change needs a test, add it to the file of its subject, or start a new file named for that subject. Do not add `test_misc`, `test_fixes`, `test_leftovers` or a file named after a pull request.

- **Shared set-up** (sample texts, `make_project`, `make_corpus`, `add`, `doc`, `wait_for_jobs`, ...) lives in `tests/helpers.py`; the `client` fixture is in `tests/conftest.py`. Put new shared set-up there rather than importing it from another test file.
- **HTTP surface**: `tests/test_api_surface.py` compares the routes and the OpenAPI document with `tests/fixtures/openapi.json` and `routes.txt`. After an intended API change, regenerate them with `UPDATE_API_SNAPSHOT=1 uv run pytest tests/test_api_surface.py`.
- **Imports**: `tests/test_imports_resolve.py` checks that every import in `src/`, `tests/` and `scripts/` resolves, including imports inside functions, which fail only when they run.

### Frontend

Svelte 5 + TypeScript + Vite, in `frontend/`. mise pins Node (LTS).

```bash
mise run ui:build   # npm ci + vite build into src/corpora/static/, served by `mise run dev`
mise run dev        # API (and built UI) on http://localhost:8000
mise run ui:dev     # Vite dev server with hot reload; proxies /api to port 8000
mise run ui:test    # Vitest
mise run ui:lint    # eslint + svelte-check
mise run ui:e2e     # builds the UI, runs Playwright against a real API
```

- **Build output**: Vite empties and writes `src/corpora/static/` (refuses any other directory).
  - Fresh checkout: no UI until `mise run ui:build`; `/` shows a *UI not built* page, the API works.
  - `docker compose up --build` builds the UI in a Node stage: Docker users need neither Node nor a build.
  - A wheel (`uv build`) includes the UI only if built first.
- **Code**: screens `frontend/src/screens/`; components `frontend/src/lib/ui/`; API client, stores, routing `frontend/src/lib/`; tokens `frontend/src/lib/styles/`. Tests: `frontend/tests/` (Vitest), `frontend/e2e/` (Playwright).
- **Interface strings**: `frontend/src/lib/locales/en.ts`, one key per string, `{name}` placeholders. English is the only language for now.
  - English is the source. A unit test fails if another catalogue lacks a key, has an extra or changes a placeholder.
  - New language: copy `en.ts`, translate, register in `frontend/src/lib/locale.svelte.ts` and `frontend/src/lib/i18n.ts` (and the login page, `_TEXT` in `src/corpora/auth.py`). The Menu offers the choice once there are two.
- **Colours**: edit `frontend/src/lib/styles/tokens.css`. The contrast test fails below WCAG AA and regenerates the table in [docs/accessibility.md](docs/accessibility.md).
- **Docs**: keep the README to overview and development; user documentation goes in `docs/`.
