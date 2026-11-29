# Project language pair and two sides — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A project translates from one fixed source language into one fixed target language and owns exactly two corpora (Source, Target); the UI switches between the sides instead of picking corpora; the general termbase disappears.

**Architecture:** Corpora stay the internal unit every analysis uses (`corpus_id`). `projects` gains `src_lang`, `tgt_lang`, `deleted_at`; `corpora` gains `role` (`source`/`target`, NULL for base corpora). Creating a project creates both corpora. Term languages are filled by the server from the project. The frontend keeps `corpusStore` (working corpus) and adds a Source/Target switch that selects the project's other corpus.

**Tech Stack:** Python 3.12+, FastAPI, SQLite (`src/corpora`), pytest; Svelte 5 + TypeScript, Vitest, Playwright (`frontend/`).

**Spec:** `docs/superpowers/specs/2026-11-28-project-language-pair-design.md`

## Global Constraints

- Run backend tests with `mise run test` (or `uv run pytest`), lint with `mise run lint`; frontend `mise run ui:test`, `mise run ui:lint`, `mise run ui:e2e`.
- Every new UI string goes into `frontend/src/lib/locales/en.ts`, `es.ts` and `it.ts` (the locale test fails otherwise).
- Checklist copy (exact): step 1 `Install at least two languages` with counter `({n} of 2)`; step 2 `Start a project`.
- Side switch labels: `Source · {code}` / `Target · {code}`; header pair `{src} → {tgt}` in lower-case codes.
- Source-side size pill: `{words} words · texts to translate` (no band, no amber).
- Project languages must be installed (`nlp.SUPPORTED`) and different; they can never be changed.
- No compatibility with older data: migration v17 deletes projects, working corpora, terms, stop lists and job reports; keeps languages, base corpora, settings.
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Creating a project with the same language twice, or a language that is not installed → 400 with a clear message; nothing is created (no orphan corpora). Test in Task 1.
2. A trashed project's corpora must not be reachable: `/api/corpora` omits them and `/api/corpora/{id}/…` answers 404, otherwise the UI can keep a dead working corpus. Test in Task 4.
3. Purging a trashed project must delete its corpora (the FK is `ON DELETE SET NULL`, so a plain `DELETE FROM projects` leaves project-less corpora behind). Test in Task 4.
4. A term created on the Target side via the API (clicked word = Italian) must not become a source term: the API takes `project_id` only and fills languages from the project; the UI hides creation on Target. Tests in Tasks 2 and 8.
5. Reloading the app while working on the Target side must come back on the Target side of the same project (working corpus id persisted as today). Test in Task 6.

---

### Task 1: Schema v17, project with language pair and two sides

**Files:**
- Modify: `src/corpora/db.py` (add `_V17`, append to `MIGRATIONS`)
- Modify: `src/corpora/main.py:245-310` (ProjectIn, list/create/patch projects), `:313-322` (remove `CorpusIn`, `CorpusPatch.project_id`), `:508-582` (`/api/corpora` list adds `role`, remove `POST /api/corpora`, `PATCH` keeps name/description only)
- Modify: `tests/test_api.py:18-32` (helpers), `tests/test_projects.py`, `tests/test_migrations.py`, every test that posts to `/api/corpora` (`grep -rn 'post("/api/corpora"' tests`)
- Test: `tests/test_projects.py`, `tests/test_migrations.py`

**Interfaces:**
- Produces:
  - Table `projects`: `src_lang TEXT NOT NULL DEFAULT ''`, `tgt_lang TEXT NOT NULL DEFAULT ''`, `deleted_at TEXT`.
  - Table `corpora`: `role TEXT` (`'source'|'target'|NULL`); partial unique index `idx_corpora_role ON corpora(project_id, role) WHERE role IS NOT NULL`.
  - Triggers `terms_need_project` / `rejections_need_project`: `BEFORE INSERT` (and `BEFORE UPDATE OF project_id`) `WHEN NEW.project_id IS NULL` → `RAISE(ABORT, 'a term needs a project')`.
  - `POST /api/projects` body `{name, notes?, src_lang, tgt_lang}` → 201 `{id, source_corpus_id, target_corpus_id}`. Corpus names `"<name> · source"` / `"<name> · target"`.
  - `GET /api/projects` → list of `{id, name, notes, created, src_lang, tgt_lang, source_corpus_id, target_corpus_id, source_docs, source_tokens, target_docs, target_tokens, terms, terms_approved, terms_candidate}` (only `deleted_at IS NULL`; counts of live documents/terms).
  - `GET /api/corpora` rows gain `role`.
  - `main._project_sides(conn, project_id) -> tuple[int, int]` (source id, target id).
  - Test helpers in `tests/test_api.py`: `make_project(client, src="es", tgt="it", name=None) -> dict` (the POST response + `src_lang`, `tgt_lang`), `make_corpus(client, lang="es", name="t", side="source") -> int` (new project `lang → other` where other is the first of `("es","it")` ≠ lang, returns that side's corpus id), `default_project(client) -> int` (shared `Test project`, es → it).

- [ ] **Step 1: Write failing tests** in `tests/test_projects.py` (replace the corpus-assignment tests that no longer apply: `test_move_and_rename_corpus`, `test_corpus_requires_a_project`, `test_corpus_cannot_leave_its_project`, `test_delete_project_refused_while_it_has_corpora`):

```python
def test_project_creates_its_two_sides(client):
    r = client.post("/api/projects", json={"name": "Rossi lease", "src_lang": "es", "tgt_lang": "it"})
    assert r.status_code == 201
    body = r.json()
    corpora = {c["id"]: c for c in client.get("/api/corpora").json()}
    assert corpora[body["source_corpus_id"]]["role"] == "source"
    assert corpora[body["source_corpus_id"]]["lang"] == "es"
    assert corpora[body["target_corpus_id"]]["role"] == "target"
    assert corpora[body["target_corpus_id"]]["lang"] == "it"
    p = next(p for p in client.get("/api/projects").json() if p["id"] == body["id"])
    assert (p["src_lang"], p["tgt_lang"]) == ("es", "it")
    assert (p["source_docs"], p["target_docs"], p["terms"]) == (0, 0, 0)

@pytest.mark.parametrize("pair", [("es", "es"), ("es", "xx"), ("", "it")])
def test_project_pair_must_be_two_installed_languages(client, pair):
    before = len(client.get("/api/corpora").json())
    r = client.post("/api/projects", json={"name": f"bad {pair}", "src_lang": pair[0], "tgt_lang": pair[1]})
    assert r.status_code == 400
    assert len(client.get("/api/corpora").json()) == before

def test_working_corpora_cannot_be_created_or_moved(client):
    assert client.post("/api/corpora", json={"name": "x", "lang": "es", "project_id": 1}).status_code in (404, 405)
    cid = make_corpus(client)
    assert client.patch(f"/api/corpora/{cid}", json={"project_id": default_project(client)}).status_code == 422

def test_project_pair_cannot_be_changed(client):
    pid = make_project(client)["id"]
    assert client.patch(f"/api/projects/{pid}", json={"src_lang": "it"}).status_code == 422
```

In `tests/test_migrations.py` add `test_v17_clears_working_data_and_keeps_base_corpora` (build a v16 database with a project, a working corpus, a base corpus, a term and a rejection, migrate, assert only the base corpus and languages remain, `user_version == 17`, and `INSERT INTO terms (project_id, …) VALUES (NULL, …)` raises `sqlite3.IntegrityError`).

- [ ] **Step 2: Run them and confirm they fail**
Run: `uv run pytest tests/test_projects.py tests/test_migrations.py -q`
Expected: the new tests FAIL (no `role`, 422 on missing langs…).

- [ ] **Step 3: Write `_V17` in `db.py`**: delete `job_reports` of working corpora, `DELETE FROM corpora WHERE is_reference=0` (documents/tokens cascade; also trashed working corpora with `was_reference=0`), `DELETE FROM terms`, `DELETE FROM term_rejections`, `DELETE FROM projects`; the ALTERs, index and triggers above. Comment block in the file's style explaining why (no users, pair now required).

- [ ] **Step 4: Implement the API** in `main.py`: `ProjectIn` gains `src_lang: str`, `tgt_lang: str` (validated in the handler: both in `nlp.SUPPORTED`, different → 400 `"Choose two different installed languages"`); `ProjectPatch` gets `model_config = ConfigDict(extra="forbid")` so `src_lang` is a 422; create inserts the project and both corpora in the same `db.session()`; `CorpusPatch` loses `project_id` with `extra="forbid"`; remove `POST /api/corpora`. `_CORPUS_STATS` also excludes corpora whose project has `deleted_at` (join `projects`).

- [ ] **Step 5: Update the test helpers** in `tests/test_api.py` as specified in Interfaces and fix the call sites that passed `project_id=` or created two corpora in one project (those now use `make_project` and its two corpus ids). Base-corpus tests keep `POST /api/references`.

- [ ] **Step 6: Run the whole suite**
Run: `uv run pytest -q`
Expected: all pass except tests owned by Tasks 2–5 that still post `src_lang`/general-termbase data; if any fail, note them in the commit message only if they are fixed by a later task, otherwise fix here.

- [ ] **Step 7: Commit**
```bash
git add src/corpora/db.py src/corpora/main.py tests
git commit -m "Projects carry a language pair and own a source and a target corpus"
```

---

### Task 2: Termbase belongs to the project; no general termbase

**Files:**
- Modify: `src/corpora/main.py:1640-1800` (`TermIn`, `TermPatch`, `/api/terms*`, export), `:1845-1856` (check-text)
- Modify: `src/corpora/termbase.py:38-58,117-176,204` (`project_where`, `list_terms`, `assign_concept`, `drop_trashed_twin`, `other_lang` removed)
- Modify: `src/corpora/candidates.py:20-90` (side-aware index)
- Modify: `src/corpora/termhits.py:38-60` (no `project_id IS NULL`)
- Modify: `src/corpora/jobanalysis.py:21-30`
- Test: `tests/test_termbase.py`, `tests/test_candidates.py`, `tests/test_termhits.py`, `tests/test_jobanalysis.py`, `tests/test_concepts.py`

**Interfaces:**
- Consumes: `projects.src_lang/tgt_lang`, `make_project`, `make_corpus(side=…)` from Task 1.
- Produces:
  - `TermIn` has `project_id: int` (required) and no `src_lang`/`tgt_lang`; the handler copies them from the project (404 `"Project not found"`).
  - `termbase.project_where(project: str) -> tuple[str, list]`: `''` → every live project; a digit string → that project; anything else (incl. `'none'`) → `TermError`.
  - `GET /api/terms` and `/api/terms/export`: `src_lang`/`tgt_lang` query params removed.
  - `candidates.termbase_index(conn, corpus)` matches `src_term` when `corpus.lang == project.src_lang`, `tgt_term` (non-empty) when it equals `project.tgt_lang`.
  - `check-text`: `lang` must be the project's `src_lang` or `tgt_lang` (400 otherwise), default the corpus's language.

- [ ] **Step 1: Failing tests**

```python
def test_term_languages_come_from_the_project(client):
    p = make_project(client)                    # es → it
    r = client.post("/api/terms", json={"project_id": p["id"], "src_term": "vivienda", "tgt_term": "abitazione",
                                        "status": "approved"})
    assert r.status_code == 201
    row = client.get("/api/terms", params={"project": p["id"]}).json()["items"][0]
    assert (row["src_lang"], row["tgt_lang"]) == ("es", "it")

def test_term_without_project_is_refused(client):
    assert client.post("/api/terms", json={"src_term": "x"}).status_code == 422
    assert client.get("/api/terms", params={"project": "none"}).status_code == 400

def test_target_side_badges_match_translations(client):
    p = make_project(client)
    client.post("/api/terms", json={"project_id": p["id"], "src_term": "vivienda", "tgt_term": "abitazione",
                                    "status": "approved"})
    add(client, p["target_corpus_id"], "L'abitazione è in affitto. L'abitazione è grande.")
    wait_for_jobs(client, p["target_corpus_id"])
    rows = {r["item"]: r for r in client.get(f"/api/corpora/{p['target_corpus_id']}/frequency",
                                             params={"min_freq": 1}).json()}
    assert rows["abitazione"]["in_termbase"]
```
(Use the actual response keys of `/api/terms` and the frequency flags — check `termbase.list_terms` and `candidates.annotate` for their names.)
Also: `test_check_text_refuses_a_language_outside_the_pair` (project es → it, `lang="fr"` or another installed code → 400; skip if only two languages are installed in tests by registering a third in the test via the `languages` table like `conftest._ensure_test_languages`).

- [ ] **Step 2: Run, expect FAIL**
Run: `uv run pytest tests/test_termbase.py tests/test_candidates.py tests/test_termhits.py -q`

- [ ] **Step 3: Implement** the Interfaces above. Remove every `project_id IS NULL` branch in `candidates.py`, `termhits.py`, `jobanalysis.py`, `termbase.py` (the trigger from Task 1 guarantees a project). Delete or rewrite tests that exercised the general termbase (`grep -rn "'none'\|project_id\": None\|general termbase" tests`).

- [ ] **Step 4: Run the suite** — `uv run pytest -q` — expected PASS (except Task 3–5 areas).

- [ ] **Step 5: Commit** — `git commit -m "Terms belong to a project and take its language pair; remove the general termbase"`

---

### Task 3: Glossary import follows the project's pair

**Files:**
- Modify: `src/corpora/termimport.py:247-395` (`_detect_pair`, `tbx_records`, `plan`, `run`)
- Modify: `src/corpora/main.py:1799-1844` (`/api/terms/import*`: `project_id` required, `src_lang`/`tgt_lang` form fields removed)
- Test: `tests/test_termimport.py`

**Interfaces:**
- Produces: `termimport.run(conn, data: bytes, filename: str, *, project_id: int, mapping=…, header=…, dry_run: bool) -> dict` (keep the other existing keyword args; drop `src_lang`/`tgt_lang`). Report gains `"swapped": bool`. Rejected rows from other pairs carry reason `"Language pair {a} → {b} is not this project's ({src} → {tgt})"`. A file with no matching pair raises `ImportFailure("This file has no {src} → {tgt} terms")`.

- [ ] **Step 1: Failing tests** in `tests/test_termimport.py`:
  - `test_reversed_tbx_is_swapped`: project es → it, TBX with `it` langSec first and `es` second marked as it→es (build with the existing TBX test helper) → imported rows have `src_term` Spanish, report `swapped is True`.
  - `test_other_pairs_are_rejected_with_reason`: TBX concept with es, it and fr terms in a project es → it imports the es/it pair; a TBX whose concepts are only es/fr is refused with the message above (400 from the API).
  - `test_sheet_columns_follow_project_direction`: CSV `source,target` into an it → es project stores `src_lang='it'`.
- [ ] **Step 2: Run, expect FAIL** — `uv run pytest tests/test_termimport.py -q`
- [ ] **Step 3: Implement** in `termimport.py`; `_detect_pair(root, entries, src_lang, tgt_lang)` becomes `_match_pair(root, entries, src: str, tgt: str) -> bool` returning whether the file is reversed (raise `ImportFailure` when neither direction is present).
- [ ] **Step 4: Run** `uv run pytest tests/test_termimport.py tests/test_tbx_schema.py -q` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "Glossary import uses the project's language pair"`

---

### Task 4: A project goes to the Trash as one unit

**Files:**
- Modify: `src/corpora/trash.py` (all of it)
- Modify: `src/corpora/main.py:300-311` (`DELETE /api/projects/{id}`), `:573-581` (`DELETE /api/corpora/{id}` refuses side corpora), `_corpus()` (404 when its project is trashed), `/api/trash*` (`kind` accepts `"project"`)
- Test: `tests/test_api.py` trash tests (or new `tests/test_trash_projects.py`)

**Interfaces:**
- Produces: `trash.KINDS = ("project", "corpus", "document", "term")`; `trash.trash_project(conn, project_id) -> int`; `listing()` adds `"projects": [{id, name, src_lang, tgt_lang, deleted_at, docs, terms}]` and hides documents/terms whose project is trashed; `restore(conn, "project", ids)`; `delete_forever`/`empty`/`purge_expired` for projects delete the project's corpora first, then the project (terms, rejections cascade); `"corpus"` kind only accepts base corpora (`role IS NULL`), else `TrashError("A project's side can't be removed on its own", 409)`.
- `DELETE /api/projects/{id}` → 204, moves to Trash.

- [ ] **Step 1: Failing tests**

```python
def test_project_goes_to_the_trash_as_one_row_and_comes_back(client):
    p = make_project(client)
    add(client, p["source_corpus_id"], "El contrato.")
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert all(x["id"] != p["id"] for x in client.get("/api/projects").json())
    assert all(c["id"] not in (p["source_corpus_id"], p["target_corpus_id"]) for c in client.get("/api/corpora").json())
    assert client.get(f"/api/corpora/{p['source_corpus_id']}/documents").status_code == 404
    listing = client.get("/api/trash").json()
    assert [x["id"] for x in listing["projects"]].count(p["id"]) == 1
    assert all(c["id"] != p["source_corpus_id"] for c in listing["corpora"])
    client.post("/api/trash/restore", json={"kind": "project", "ids": [p["id"]]})
    assert client.get(f"/api/corpora/{p['source_corpus_id']}/documents").status_code == 200

def test_purging_a_project_deletes_its_corpora(client):
    p = make_project(client)
    client.delete(f"/api/projects/{p['id']}")
    client.request("DELETE", "/api/trash", json={"kind": "project", "ids": [p["id"]]})
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE id IN (?,?)",
                            (p["source_corpus_id"], p["target_corpus_id"])).fetchone()[0] == 0

def test_a_side_cannot_be_trashed_alone(client):
    p = make_project(client)
    assert client.delete(f"/api/corpora/{p['source_corpus_id']}").status_code == 409
```
(Match the existing restore/delete-forever endpoint shapes in `main.py` `/api/trash*`.) Add `test_documents_trashed_before_the_project_stay_in_the_trash` per the spec's Trash section.

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.** "Live" corpus check in `_corpus()` joins `projects` and treats `p.deleted_at IS NOT NULL` like a trashed corpus.
- [ ] **Step 4: Run** `uv run pytest -q` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "Delete a project to the Trash as one unit"`

---

### Task 5: Backup and project export carry the pair

**Files:**
- Modify: `src/corpora/backup.py:54-110` (payload: project `src_lang`, `tgt_lang`; corpus `role`), `:233-…` (`import_payload` without `project_id`, no `general_project`)
- Modify: `src/corpora/main.py:1960-2020` (`/api/backup/import` drops the `project_id` form field)
- Test: `tests/test_backup.py`

**Interfaces:**
- Produces: `backup.FORMAT_VERSION = 2`; `import_payload(conn, payload) -> _Report`. A payload with `format_version < 2` raises `BackupError("This export comes from an older version of Corpora and can't be imported")`. Project merge: same name and same pair → merge (sides matched by `role`); same name, other pair → new project `"<name> (2)"`, `(3)`…; a project row without a valid pair → rejected with a conflict line.

- [ ] **Step 1: Failing tests**: round trip of a project export (pair, both sides' documents, terms) into an empty database; same-name/same-pair merges; same-name/other-pair creates `"<name> (2)"`; a v1 payload is refused.
- [ ] **Step 2: Run, expect FAIL** — `uv run pytest tests/test_backup.py -q`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` and `mise run lint` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "Backups and project exports carry the language pair and the sides"`

---

### Task 6: Frontend model, side switch and Projects screen

**Files:**
- Modify: `frontend/src/lib/types.ts` (`Project`, `Corpus.role`)
- Modify: `frontend/src/lib/projects.svelte.ts` (`projectOf` unchanged; add `sideOf`)
- Create: `frontend/src/lib/ui/SideSwitch.svelte`
- Modify: `frontend/src/lib/ui/ContextHeader.svelte`, `frontend/src/lib/context.svelte.ts`
- Modify: `frontend/src/screens/Projects.svelte` (new-project dialog with pair; panel with three cards; remove corpus table, *Corpus settings*, *New corpus*)
- Delete: `frontend/src/screens/NewCorpusDialog.svelte`
- Modify: locales `en.ts`, `es.ts`, `it.ts`
- Test: `frontend/tests/ContextHeader.test.ts`, `frontend/tests/Projects.test.ts` (create if absent), `frontend/tests/SideSwitch.test.ts`

**Interfaces:**
- Consumes: API from Tasks 1 and 4.
- Produces:
  - `interface Project { id; name; notes; src_lang; tgt_lang; source_corpus_id; target_corpus_id; source_docs; source_tokens; target_docs; target_tokens; terms; terms_approved; terms_candidate }`
  - `Corpus.role: 'source' | 'target' | null`
  - `sideOf(c: Corpus | null): 'source' | 'target' | null` in `projects.svelte.ts`
  - `SideSwitch.svelte` (no props): two buttons with `aria-pressed`, labels `Source · {code}` / `Target · {code}`; clicking calls `corpusStore.select(project.source_corpus_id | target_corpus_id)`; renders nothing when the working corpus has no project.
  - Project creation: `post('/api/projects', { name, notes: '', src_lang, tgt_lang })`, then `corpusStore.reload()` and `corpusStore.select(source_corpus_id)`.

- [ ] **Step 1: Failing Vitest tests**: SideSwitch shows both sides with the codes and the current one pressed; clicking Target selects the target corpus id; ContextHeader shows the project name and `es → it`, no corpus name; the new-project dialog lists installed languages for *Translate from* / *Into*, refuses the same language twice inline (`proj.samePair` message) and posts the pair; the project panel shows the three cards with counts from `Project`.
- [ ] **Step 2: Run** `cd frontend && npx vitest run tests/SideSwitch.test.ts tests/ContextHeader.test.ts tests/Projects.test.ts` — FAIL.
- [ ] **Step 3: Implement** per the spec's UI section and the mockups (header: *Working in*, project name, pair; switch; gear). Clicking a Source/Target card selects that corpus and goes to `sources`. The working corpus id persists exactly as today (reload returns to the same side). Remove now-unused locale keys in all three files.
- [ ] **Step 4: Run** `mise run ui:test && mise run ui:lint` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "Side switch in the header; Projects show the language pair and the two sides"`

---

### Task 7: First-run checklist asks for at least two languages and a project

**Files:**
- Modify: `frontend/src/lib/setup.svelte.ts`, `frontend/src/lib/ui/SetupSteps.svelte`, `frontend/src/lib/ui/SetupGate.svelte`
- Modify: locales
- Test: `frontend/tests/SetupSteps.test.ts` (or the existing setup test file: `grep -rl SetupSteps frontend/tests`)

**Interfaces:**
- Produces: `type SetupStep = 'language' | 'project'`; `setupStep()` returns `'language'` while `languageCount() < 2`, `'project'` while there is no live project, `null` once a working corpus is selected. Locale keys `setup.step.language` = `Install at least two languages`, `setup.step.languageCount` = `({n} of 2)`.

- [ ] **Step 1: Failing tests**: with one language the first step is current and reads `Install at least two languages (1 of 2)`; with three languages and no project the second step is current and the first is done; the corpus step is gone.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement**; the "go to step" redirect sends `'project'` to `projects` with the new-project dialog open, as the corpus step used to.
- [ ] **Step 4: Run** `mise run ui:test` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "First-run checklist: at least two languages, then a project"`

---

### Task 8: Screens follow the side

**Files:**
- Modify: `frontend/src/lib/term.svelte.ts:107-160` (context from the project, no language guess), `frontend/src/screens/TermDialog.svelte`
- Modify: `frontend/src/lib/corpus.svelte.ts` (add `canAddTerms`)
- Modify: `frontend/src/screens/{Concordance,Collocations,Frequency,Keyness,Ngrams,Related,Candidates,Job}.svelte`, `frontend/src/lib/ui/ReviewActions.svelte`, `frontend/src/lib/shortcuts.svelte.ts` (Ctrl/Cmd+E)
- Modify: `frontend/src/screens/Termbase.svelte` (scope fixed to the current project; project selector and `none` removed), `frontend/src/screens/TermImport.svelte` (no project/pair pickers)
- Modify: `frontend/src/screens/CheckText.svelte` (language = current side; no draft-language select)
- Modify: `frontend/src/screens/Sources.svelte` / `frontend/src/lib/ui/CorpusSizeGauge.svelte` (source-side pill)
- Modify: `frontend/src/screens/AddDocuments.svelte` (hide the *Aligned texts* method), `frontend/src/lib/nav.ts` (hide Equivalents and Segment lookup tabs)
- Modify: `frontend/src/screens/Trash.svelte` (projects section; corpora section only lists base corpora)
- Modify: locales
- Test: matching files in `frontend/tests/` (`Concordance.test.ts`, `CheckText.test.ts`, `CorpusSizeGauge.test.ts`, `AddDocumentsPage.test.ts`, `Trash` tests, termbase tests)

**Interfaces:**
- Consumes: `sideOf`, `Project` (Task 6).
- Produces: `canAddTerms(): boolean` — `sideOf(corpusStore.current) === 'source'`. `TermContext` becomes `{ project_id: number; src_lang; tgt_lang; origin; concept_id? }` filled from the project; `saveTerm()` posts `project_id` and no languages.

- [ ] **Step 1: Failing tests**: on the Target side `+ Term` buttons, *Accept* and Ctrl/Cmd+E do nothing / are absent while *Drop* stays; the term dialog header reads the project's pair; Check text posts the side's language; the source-side pill reads `8,412 words · texts to translate` with no band; *Add documents* has no *Aligned texts* tab; the Trash shows a trashed project as one row with *Restore*.
- [ ] **Step 2: Run, expect FAIL** — `cd frontend && npx vitest run`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `mise run ui:test && mise run ui:lint` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "Screens follow the working side; no term creation on the target side yet"`

---

### Task 9: End-to-end tests and documentation

**Files:**
- Modify: `frontend/e2e/*.spec.ts` that post `/api/corpora` or use corpora/projects (`grep -rln "api/corpora'\|api/projects" frontend/e2e`), `frontend/e2e/setup.ts`, `frontend/e2e/helpers.ts`
- Create: `frontend/e2e/sides.spec.ts`
- Modify: `README.md`, `docs/getting-started.md`, `docs/termbase.md`, `docs/interface.md`, `docs/aligned-texts.md`, `docs/operations.md` (v17 migration note), `docs/job-analysis.md` (side)

**Interfaces:**
- Consumes: everything above. e2e helper `createProject(request, { name, src: 'es', tgt: 'it' }) -> { id, source_corpus_id, target_corpus_id }` in `helpers.ts`.

- [ ] **Step 1: Write `sides.spec.ts`**: create a project in the UI (dialog with pair) → lands on Source › Sources; switch to Target, add a pasted text, reload the page → still on Target with that document; Projects panel shows the counts; delete the project → it appears once in the Trash and the header shows the empty state.
- [ ] **Step 2: Run** `mise run ui:e2e` — new spec FAILS only where old helpers break; fix the helpers and the existing specs.
- [ ] **Step 3: Update the docs** listed above to describe the project pair, the sides, the checklist, the Trash behaviour, the removed general termbase, and that aligned texts are unavailable in this version.
- [ ] **Step 4: Run everything**: `mise run lint && mise run test && mise run ui:lint && mise run ui:test && mise run ui:e2e` — all PASS.
- [ ] **Step 5: Commit** — `git commit -m "E2E and docs for projects with a language pair"`
