"""FastAPI application: JSON API + static single-page UI."""
import asyncio
import csv
import io
import json
import logging
import os
import sqlite3
import tempfile
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from typing import Annotated, Literal

import spacy
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import (
    align,
    analysis,
    auth,
    backup,
    backupcrypt,
    candidates,
    cleaning,
    db,
    dedup,
    docview,
    importer,
    ingest,
    jobanalysis,
    jobreports,
    langcatalog,
    languages,
    lemmafix,
    logsetup,
    metadata,
    models,
    nlp,
    ocrdata,
    parallel,
    related,
    segmentlookup,
    termbase,
    termexport,
    termhits,
    termimport,
    textedit,
    tmxexport,
    translations,
    trash,
    validation,
)


@asynccontextmanager
async def lifespan(_app):
    logsetup.configure()
    db.init_db()
    with db.session() as conn:
        trash.purge_expired(conn)
    yield


app = FastAPI(title="Corpora", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request, call_next):
    """One warning line for every request slower than CORPORA_SLOW_MS or ending in a server error."""
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logging.getLogger("corpora.http").exception("%s %s failed", request.method, request.url.path)
        raise
    ms = (time.perf_counter() - t0) * 1000
    if response.status_code >= 500:
        logging.getLogger("corpora.http").error("%s %s -> %s (%.0f ms)", request.method, request.url.path,
                                                response.status_code, ms)
    elif logsetup.slow_ms() and ms >= logsetup.slow_ms():
        logging.getLogger("corpora.http").warning("Slow: %s %s took %.0f ms", request.method, request.url.path, ms)
    return response


@app.middleware("http")
async def require_login(request, call_next):
    """With CORPORA_PASSWORD set, nothing but the login page answers without a session (see auth.py)."""
    path = request.url.path
    if auth.enabled() and path not in auth.PUBLIC and not auth.authenticated(request.headers, request.cookies):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Authentication required"}, status_code=401,
                                headers={"WWW-Authenticate": "Bearer"})
        return RedirectResponse(auth.login_redirect(path, request.url.query), status_code=303)
    return await call_next(request)


def _client_address(request) -> str:
    """The address failed logins are counted against (the first X-Forwarded-For hop only if CORPORA_TRUST_PROXY=1)."""
    if os.environ.get("CORPORA_TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


def _secure(request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "") if os.environ.get("CORPORA_TRUST_PROXY") == "1" else ""
    return request.url.scheme == "https" or proto == "https"


@app.get("/api/auth/status")
def auth_status(request: Request):
    """Whether a password is required and whether this request is signed in (public)."""
    return {"required": auth.enabled(), "authenticated": auth.authenticated(request.headers, request.cookies)}


@app.get("/login", include_in_schema=False)
def login_form(request: Request, next: str = "/"):
    target = auth.safe_next(next)
    if not auth.enabled() or auth.authenticated(request.headers, request.cookies):
        return RedirectResponse(target, status_code=303)
    return HTMLResponse(auth.login_page(auth.language(request.headers.get("accept-language", "")), target))


@app.post("/login", include_in_schema=False)
async def login(request: Request, password: str = Form(""), next: str = Form("/")):
    target = auth.safe_next(next)
    lang = auth.language(request.headers.get("accept-language", ""))
    if not auth.enabled():
        return RedirectResponse(target, status_code=303)
    who = _client_address(request)
    wait = auth.retry_after(who)
    if wait:
        return HTMLResponse(auth.login_page(lang, target, "limited", wait), status_code=429,
                            headers={"Retry-After": str(wait)})
    if not auth.check_password(password):
        auth.record_failure(who)
        logging.getLogger("corpora.auth").warning("Failed login from %s", who)
        await asyncio.sleep(0.5)                       # slows a guessing script a little more
        return HTMLResponse(auth.login_page(lang, target, "wrong"), status_code=401)
    auth.clear_failures(who)
    value, life = auth.make_cookie()
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(auth.COOKIE, value, max_age=life, httponly=True, samesite="strict", secure=_secure(request))
    return response


@app.post("/logout", include_in_schema=False)
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(auth.COOKIE)
    return response


@app.get("/healthz", include_in_schema=False)
def healthz():
    """For a reverse proxy or container health check; answers without a login and reveals nothing."""
    return {"ok": True}


# CORPORA_STATIC_DIR serves a UI build from elsewhere (end-to-end tests); the default is the packaged one.
STATIC = os.environ.get("CORPORA_STATIC_DIR") or os.path.join(os.path.dirname(__file__), "static")


# --------------------------------------------------------------------------- helpers
def _corpus(conn, corpus_id: int):
    row = conn.execute(f"SELECT * FROM corpora c WHERE id=? AND {trash.live_corpus('c')}", (corpus_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Corpus not found")
    return row


_csv_safe = termexport.csv_safe


def _reply(rows: list[dict], fmt: str, name: str):
    """JSON by default; CSV download with ?format=csv."""
    if fmt == "csv":
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows({k: _csv_safe(v) for k, v in row.items()} for row in rows)
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    return rows


def _base_corpus_id(conn, corpus) -> int:
    """The language's base corpus, for comparing `corpus` against general language."""
    if corpus["is_reference"]:
        raise HTTPException(400, "This is the base corpus itself; pick another corpus to compare against")
    lang = nlp.SUPPORTED[corpus["lang"]]
    ref = analysis.reference_corpus(conn, corpus["lang"])
    if not ref:
        raise HTTPException(400, f"There is no {lang} base corpus yet (create and fill it in the Base corpora tab)")
    if analysis.corpus_size(conn, ref["id"]) == 0:
        raise HTTPException(400, f"The {lang} base corpus is empty")
    return ref["id"]


def _meta(tags=None, text_type: str = "", doc_date: str = "", author: str = "") -> dict:
    try:
        return {"tags": metadata.normalize_tags(tags), **metadata.clean_meta(text_type, doc_date, author)}
    except metadata.MetadataError as exc:
        raise HTTPException(400, str(exc)) from exc


class ScopeQuery:
    """Query parameters restricting an analysis to some documents of the corpus.

    tags=a,b (documents with ALL tags) · text_type · date_from / date_to (YYYY, YYYY-MM, YYYY-MM-DD)
    · docs=1,2,3 (explicit document ids).
    """

    def __init__(self, tags: str = "", text_type: str = "", date_from: str = "", date_to: str = "",
                 docs: str = ""):
        self.tags, self.text_type, self.date_from, self.date_to, self.docs = tags, text_type, date_from, date_to, docs

    def scope(self, corpus_id: int) -> analysis.Scope:
        try:
            ids = tuple(int(x) for x in self.docs.split(",") if x.strip())
            return analysis.Scope(
                corpus_id, tuple(metadata.normalize_tags(self.tags)),
                " ".join(self.text_type.split()).lower(),
                metadata.normalize_date(self.date_from), metadata.normalize_date(self.date_to), ids)
        except (metadata.MetadataError, ValueError) as exc:
            raise HTTPException(400, f"Invalid filter: {exc}") from exc


def _pos_list(pos: str | None) -> list[str] | None:
    return [p.strip().upper() for p in pos.split(",") if p.strip()] if pos else None


def _run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# --------------------------------------------------------------------------- projects (clients)
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=5000)
    src_lang: str
    tgt_lang: str


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")      # the language pair is fixed when the project is created
    name: str | None = Field(default=None, min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=5000)


def _project(conn, project_id: int):
    row = conn.execute("SELECT * FROM projects WHERE id=? AND deleted_at IS NULL", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return row


def _project_sides(conn, project_id: int) -> tuple[int, int]:
    """Ids of the project's source and target corpora (409 when one is missing)."""
    sides = dict(conn.execute("SELECT role, id FROM corpora WHERE project_id=? AND role IS NOT NULL",
                              (project_id,)).fetchall())
    if "source" not in sides or "target" not in sides:
        raise HTTPException(409, f"Project {project_id} is missing its source or target corpus")
    return sides["source"], sides["target"]


@app.get("/api/projects")
def list_projects():
    """Live projects with their pair and, per side, the corpus, its live documents and words; plus live terms."""
    with db.session() as conn:
        rows = conn.execute(
            """SELECT p.id, p.name, p.notes, p.created, p.src_lang, p.tgt_lang,
                      s.id AS source_corpus_id, t.id AS target_corpus_id,
                      (SELECT COUNT(*) FROM documents d WHERE d.corpus_id=s.id AND d.deleted_at IS NULL) AS source_docs,
                      (SELECT COALESCE(SUM(d.n_tokens),0) FROM documents d
                       WHERE d.corpus_id=s.id AND d.deleted_at IS NULL) AS source_tokens,
                      (SELECT COUNT(*) FROM documents d WHERE d.corpus_id=t.id AND d.deleted_at IS NULL) AS target_docs,
                      (SELECT COALESCE(SUM(d.n_tokens),0) FROM documents d
                       WHERE d.corpus_id=t.id AND d.deleted_at IS NULL) AS target_tokens,
                      (SELECT COUNT(*) FROM terms x WHERE x.project_id=p.id AND x.deleted_at IS NULL) AS terms,
                      (SELECT COUNT(*) FROM terms x WHERE x.project_id=p.id AND x.deleted_at IS NULL
                       AND x.status='approved') AS terms_approved,
                      (SELECT COUNT(*) FROM terms x WHERE x.project_id=p.id AND x.deleted_at IS NULL
                       AND x.status='candidate') AS terms_candidate
               FROM projects p
               LEFT JOIN corpora s ON s.project_id=p.id AND s.role='source'
               LEFT JOIN corpora t ON t.project_id=p.id AND t.role='target'
               WHERE p.deleted_at IS NULL ORDER BY p.name COLLATE NOCASE""").fetchall()
        return [dict(r) for r in rows]


def _check_project_name(conn, name: str, project_id: int = 0) -> None:
    """Project names are unique (case-insensitively), the Trash included: a clash with a trashed project says so."""
    clash = conn.execute("SELECT deleted_at FROM projects WHERE name=? COLLATE NOCASE AND id<>?",
                         (name, project_id)).fetchone()
    if clash and clash["deleted_at"]:
        raise HTTPException(409, f"A project called '{name}' is in the Trash. Restore it or delete it there first.")
    if clash:
        raise HTTPException(409, f"A project called '{name}' already exists")


@app.post("/api/projects", status_code=201)
def create_project(body: ProjectIn):
    """A project and its two sides: a source corpus in `src_lang` and a target corpus in `tgt_lang`."""
    if body.src_lang not in nlp.SUPPORTED or body.tgt_lang not in nlp.SUPPORTED or body.src_lang == body.tgt_lang:
        raise HTTPException(400, "Choose two different installed languages")
    with db.session() as conn:
        name = body.name.strip()
        _check_project_name(conn, name)
        return db.create_project(conn, name, body.notes, body.src_lang, body.tgt_lang)


@app.patch("/api/projects/{project_id}")
def update_project(project_id: int, body: ProjectPatch):
    with db.session() as conn:
        _project(conn, project_id)
        if body.name is not None:
            name = body.name.strip()
            _check_project_name(conn, name, project_id)
            db.rename_project(conn, project_id, name)
        if body.notes is not None:
            conn.execute("UPDATE projects SET notes=? WHERE id=?", (body.notes, project_id))
    return {"ok": True}


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: int):
    """Moves the project, as one unit (its corpora, documents and terms), to the Trash."""
    with db.session() as conn:
        _project(conn, project_id)
        trash.trash_project(conn, project_id)


@app.get("/api/projects/{project_id}/translations")
def translations_worklist(project_id: int, filter: Literal["open", "all"] = "open"):
    """The Translations bench worklist: the project's concepts ("open": the unsettled ones), most frequent in the
    Source corpus first, with how many are settled."""
    with db.session() as conn:
        return translations.worklist(conn, _project(conn, project_id), filter)


@app.get("/api/projects/{project_id}/translations/progress")
def translations_progress(project_id: int):
    """How many of the project's concepts are settled, of all (the worklist's totals, without its search)."""
    with db.session() as conn:
        return translations.progress(conn, _project(conn, project_id))


class CompareIn(BaseModel):
    candidates: list[Annotated[str, StringConstraints(max_length=200, pattern=r"\S")]] = Field(min_length=1,
                                                                                                max_length=10)


@app.post("/api/projects/{project_id}/compare")
def translations_compare(project_id: int, body: CompareIn):
    """The candidate translations measured in the project's Target corpus: hits, documents, share and domain."""
    with db.session() as conn:
        return {"rows": translations.compare(conn, _project(conn, project_id), body.candidates)}


@contextmanager
def _bench() -> Iterator[sqlite3.Connection]:
    """A session for the Translations bench, its refusals answered with their status (and, when they have one, their
    code: `{"message", "code"}`)."""
    try:
        with db.session() as conn:
            yield conn
    except translations.TranslationError as exc:
        raise HTTPException(exc.status, {"message": str(exc), "code": exc.code} if exc.code else str(exc)) from exc


@app.get("/api/projects/{project_id}/translations/{concept_id}")
def translations_entry(project_id: int, concept_id: int):
    """One entry of the bench: its header (source terms, source frequency, an example) and its candidates."""
    with _bench() as conn:
        project = _project(conn, project_id)
        return {"entry": translations.entry(conn, project, concept_id),
                "candidates": translations.candidates(conn, project, concept_id)}


class CandidateIn(BaseModel):
    candidate: str = Field(max_length=1000)


@app.post("/api/projects/{project_id}/translations/{concept_id}/candidates", status_code=201)
def translations_add_candidate(project_id: int, concept_id: int, body: CandidateIn):
    """Adds a candidate translation to the entry (saved at once); see `translations.add_candidate`."""
    with _bench() as conn:
        return translations.add_candidate(conn, _project(conn, project_id), concept_id, body.candidate)


@app.delete("/api/projects/{project_id}/translations/{concept_id}/candidates/{term_id}", status_code=204)
def translations_remove_candidate(project_id: int, concept_id: int, term_id: int):
    """Removes a candidate (to the Trash; the entry's last one is emptied instead)."""
    with _bench() as conn:
        translations.remove_candidate(conn, _project(conn, project_id), concept_id, term_id)


class SaveIn(BaseModel):
    statuses: dict[int, str] = Field(default_factory=dict, max_length=1000)
    filter: Literal["open", "all"] = "open"


@app.post("/api/projects/{project_id}/translations/{concept_id}/save")
def translations_save(project_id: int, concept_id: int, body: SaveIn):
    """Measures the entry's candidates again and stores their statuses, evidence and target examples in one
    transaction; returns the next entry of the worklist under `filter`."""
    with _bench() as conn:
        return translations.save(conn, _project(conn, project_id), concept_id, body.statuses, body.filter)


# --------------------------------------------------------------------------- corpora
class CorpusPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")      # a corpus never changes project (nor language)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None


@app.get("/api/languages")
def registered_languages():
    return dict(nlp.SUPPORTED)


# --------------------------------------------------------------------------- language management
def _default_size() -> str:
    size = os.environ.get("SPACY_SIZE", "lg")
    return size if size in langcatalog.SIZES else "lg"


def _entry(code: str) -> langcatalog.Entry:
    entry = langcatalog.CATALOG.get(code)
    if entry is None:
        raise HTTPException(400, f"'{code}' is not in the language catalog")
    return entry


def _check_size(entry: langcatalog.Entry, size: str) -> str:
    if size not in entry.sizes:
        raise HTTPException(400, f"Model size must be one of {list(entry.sizes)}")
    return size


def _registered(code: str) -> languages.Language:
    lang = languages.get(code)
    if lang is None:
        raise HTTPException(404, f"Language '{code}' is not set up")
    return lang


def _install_model(code: str, size: str) -> None:
    try:
        models.install(code, size)
    except models.Busy:
        raise HTTPException(409, "An install for this language is already running") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


def _install_ocr(code: str) -> None:
    try:
        ocrdata.install(code)
    except models.Busy:
        raise HTTPException(409, "An install for this language is already running") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@app.get("/api/language-catalog")
def language_catalog():
    """The languages that can be added (spaCy's official pipelines) and whether each one already is."""
    have = set(nlp.SUPPORTED)
    return [{"code": e.code, "name": e.name, "sizes": list(e.sizes), "tesseract": e.tesseract,
             "added": e.code in have} for e in langcatalog.CATALOG.values()]


@app.get("/api/language-settings")
def language_settings():
    """Every set-up language with its model, OCR data and corpus count, for the Languages screen."""
    installed = nlp.status()
    engine = ocrdata.engine_present()
    out = []
    for lang in languages.all_languages():
        out.append({
            "code": lang.code, "name": lang.name, "model_size": lang.model_size, "tesseract": lang.tesseract,
            "corpus_count": languages.corpus_count(lang.code),
            "model": {**installed.get(lang.code, {"name": None, "version": None, "size": None, "small": False}),
                      **models.state(lang.code)},
            "ocr": {"engine": engine, "tesseract": lang.tesseract, "available": ocrdata.available(lang.tesseract),
                    **ocrdata.state(lang.code)},
        })
    return out


class LanguageIn(BaseModel):
    code: str
    name: str = Field(default="", max_length=80)
    size: str | None = None
    install_model: bool = True
    install_ocr: bool = False


class LanguagePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    model_size: str | None = None       # send null to follow SPACY_SIZE again
    tesseract: str | None = Field(default=None, max_length=16)


class ModelIn(BaseModel):
    size: str | None = None


@app.post("/api/languages", status_code=201)
def add_language(body: LanguageIn):
    entry = _entry(body.code)
    if body.size is not None:
        _check_size(entry, body.size)
    try:
        languages.add(entry.code, body.name.strip() or entry.name, body.size, entry.tesseract)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    if body.install_model:
        _install_model(entry.code, body.size or _default_size())
    if body.install_ocr:
        _install_ocr(entry.code)
    return {"code": entry.code}


@app.patch("/api/languages/{code}")
def update_language(code: str, body: LanguagePatch):
    _registered(code)
    entry = _entry(code)
    changes: dict = {"name": body.name, "tesseract": body.tesseract}
    if "model_size" in body.model_fields_set:
        changes["model_size"] = None if body.model_size is None else _check_size(entry, body.model_size)
    languages.update(code, **changes)
    nlp.evict(code)
    if body.model_size is not None:
        _install_model(code, body.model_size)
    return {"ok": True}


@app.delete("/api/languages/{code}", status_code=204)
def remove_language(code: str, uninstall_model: bool = False):
    _registered(code)
    try:
        languages.remove(code)
    except languages.LanguageInUse as exc:
        raise HTTPException(409, f"{exc.count} corpora (trashed ones included) use this language; "
                                 "delete them first") from None
    if uninstall_model:
        models.uninstall(code)
    return Response(status_code=204)


class LemmaFixIn(BaseModel):
    form: str = Field(min_length=1, max_length=lemmafix.MAX_LEN)
    upos: str = Field(default="", max_length=8)      # '' = any part of speech
    lemma: str = Field(min_length=1, max_length=lemmafix.MAX_LEN)


@app.get("/api/languages/{code}/lemma-fixes")
def lemma_fixes(code: str):
    _registered(code)
    with db.session() as conn:
        return lemmafix.listing(conn, code)


@app.put("/api/languages/{code}/lemma-fixes")
def save_lemma_fix(code: str, body: LemmaFixIn):
    """Add or change a correction and rewrite the stored tokens it applies to; `changed` = tokens rewritten."""
    _registered(code)
    try:
        with db.session() as conn:
            changed = lemmafix.save(conn, code, body.form, body.upos, body.lemma)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    lemmafix.forget(code)       # again once committed: a reader in between may have cached the old rules
    return {"changed": changed}


@app.delete("/api/languages/{code}/lemma-fixes")
def remove_lemma_fix(code: str, form: str, upos: str = ""):
    """Remove a correction: its tokens get spaCy's lemma back (or another correction's)."""
    _registered(code)
    try:
        with db.session() as conn:
            changed = lemmafix.remove(conn, code, form, upos)
    except KeyError:
        raise HTTPException(404, "No such correction") from None
    lemmafix.forget(code)
    return {"changed": changed}


@app.get("/api/corpora/{corpus_id}/lemma-forms")
def lemma_forms(corpus_id: int, lemma: str | None = None, form: list[str] | None = Query(None, max_length=50),
                sq: ScopeQuery = Depends()):
    """The word forms with this lemma (or these forms: `form` may repeat) in the corpus, for correcting their
    lemma."""
    if (lemma is None) == (not form):
        raise HTTPException(400, "Give either lemma or form")
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        return {"lang": corpus["lang"],
                "forms": lemmafix.forms(conn, sq.scope(corpus_id), corpus["lang"], lemma=lemma, form=form)}


@app.post("/api/languages/{code}/model", status_code=202)
def install_language_model(code: str, body: ModelIn):
    lang = _registered(code)
    entry = _entry(code)
    size = _check_size(entry, body.size) if body.size else (lang.model_size or _default_size())
    if body.size and body.size != lang.model_size:
        languages.update(code, model_size=body.size)
    _install_model(code, size)
    return {"code": code, "size": size}


@app.delete("/api/languages/{code}/model", status_code=204)
def uninstall_language_model(code: str):
    _registered(code)
    models.uninstall(code)
    return Response(status_code=204)


@app.post("/api/languages/{code}/ocr", status_code=202)
def install_language_ocr(code: str):
    _registered(code)
    _install_ocr(code)
    return {"code": code}


@app.delete("/api/languages/{code}/ocr", status_code=204)
def uninstall_language_ocr(code: str):
    _registered(code)
    try:
        ocrdata.uninstall(code)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return Response(status_code=204)


@app.get("/api/status")
def status():
    """The spaCy model in use for each language (name, version, size), without loading it."""
    return {"spacy": spacy.__version__, "models": nlp.status()}


_CORPUS_STATS = """SELECT c.*, COUNT(d.id) AS docs, COALESCE(SUM(d.n_tokens),0) AS tokens
                   FROM corpora c LEFT JOIN projects p ON p.id=c.project_id
                   LEFT JOIN documents d ON d.corpus_id=c.id AND d.deleted_at IS NULL
                   WHERE c.is_reference=? AND c.deleted_at IS NULL AND p.deleted_at IS NULL
                   GROUP BY c.id ORDER BY c.id"""


@app.get("/api/corpora")
def list_corpora():
    """Your own corpora. The per-language base corpora are listed by /api/references."""
    with db.session() as conn:
        return [dict(r) for r in conn.execute(_CORPUS_STATS, (0,)).fetchall()]


class ReferenceIn(BaseModel):
    lang: str
    name: str = Field(default="", max_length=120)


@app.get("/api/references")
def list_references():
    """The general (base) corpus of each language, used as reference for keyness and frequency comparison."""
    with db.session() as conn:
        return [dict(r) for r in conn.execute(_CORPUS_STATS, (1,)).fetchall()]


@app.post("/api/references", status_code=201)
def create_reference(body: ReferenceIn):
    """Create the (empty) base corpus of a language; fill it through the normal upload endpoints
    (`?sentences=true` for Leipzig-style sentence files) or with `corpora-import-reference`."""
    if body.lang not in nlp.SUPPORTED:
        raise HTTPException(400, f"Language must be one of {list(nlp.SUPPORTED)}")
    with db.session() as conn:
        if analysis.reference_corpus(conn, body.lang):
            raise HTTPException(409, f"A base corpus for {nlp.SUPPORTED[body.lang]} already exists "
                                     "(delete it first to replace it)")
        name = body.name.strip() or f"General {nlp.SUPPORTED[body.lang]} (base corpus)"
        cur = conn.execute("INSERT INTO corpora (name,lang,description,is_reference) VALUES (?,?,?,1)",
                           (name, body.lang, "General-language reference corpus"))
        return {"id": cur.lastrowid}


@app.patch("/api/corpora/{corpus_id}")
def update_corpus(corpus_id: int, body: CorpusPatch):
    """Rename a corpus or change its description."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        if body.name is not None:
            conn.execute("UPDATE corpora SET name=? WHERE id=?", (body.name.strip(), corpus_id))
        if body.description is not None:
            conn.execute("UPDATE corpora SET description=? WHERE id=?", (body.description, corpus_id))
    return {"ok": True}


@app.delete("/api/corpora/{corpus_id}", status_code=204)
def delete_corpus(corpus_id: int):
    """Moves a base corpus (with its documents) to the Trash; a project's side goes only with its project (409)."""
    try:
        with db.session() as conn:
            _corpus(conn, corpus_id)
            trash.trash_corpus(conn, corpus_id)
    except trash.TrashError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


# --------------------------------------------------------------------------- documents
Similar = Literal["warn", "import", "replace"]   # what an import does with a near-duplicate


class UrlIn(BaseModel):
    url: str


class PreviewUrlIn(UrlIn):
    corpus_id: int | None = None        # the corpus it will go to: its language and its pages of the same site


MAX_LINE_HASHES = 20_000                # hashes kept per document (8 bytes, 16 hex digits each)


class DocIn(BaseModel):
    title: str = ""
    text: str = Field(max_length=ingest.MAX_TEXT_CHARS)
    source: str = ""
    kind: str = "paste"
    tags: str | list[str] = ""          # comma-separated or a list
    text_type: str = ""
    doc_date: str = ""                  # YYYY, YYYY-MM or YYYY-MM-DD
    author: str = ""
    line_hashes: str = Field("", max_length=16 * MAX_LINE_HASHES, pattern=r"^(?:[0-9a-fA-F]{16})*$")


class DocPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    tags: str | list[str] | None = None
    text_type: str | None = None
    doc_date: str | None = None
    author: str | None = None


def _rejected(exc: importer.ImportRejected) -> HTTPException:
    return HTTPException(exc.status, {"message": exc.message, "code": exc.code, **exc.details}
                         if exc.details else exc.message)


@app.post("/api/preview-url")
def preview_url(body: PreviewUrlIn):
    """Fetch and extract a URL without saving, so the user can review and trim it. With `corpus_id`, cleaning
    uses the corpus language and the corpus's other pages of the same site."""
    try:
        return ingest.fetch_url(body.url.strip(), corpus_id=body.corpus_id)
    except ingest.IngestError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:  # network errors
        raise HTTPException(502, f"Could not fetch URL: {exc}") from exc


@app.post("/api/discover-links")
def discover_links_endpoint(body: UrlIn):
    """List the links of an index page or feed (nothing is fetched beyond that page, nothing is imported)."""
    try:
        return ingest.discover_links(body.url.strip())
    except ingest.IngestError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:  # network errors
        raise HTTPException(502, f"Could not fetch URL: {exc}") from exc


class UrlListIn(BaseModel):
    urls: list[str] = Field(max_length=500)   # one address each; blank lines and # comments are ignored
    tags: str | list[str] = ""
    text_type: str = ""
    doc_date: str = ""
    author: str = ""
    force_language: bool = False
    similar: Similar = "warn"


@app.post("/api/corpora/{corpus_id}/urls", status_code=202)
def add_urls(corpus_id: int, body: UrlListIn):
    """Import a list of web pages or PDFs without the preview step. Each address becomes a background job; the
    answer has one entry per line: {url, ok, job_id} or {url, ok: false, error}. Requests to one host are
    spaced (URL_DELAY_SECONDS), a list holds at most MAX_URL_LIST addresses and MAX_URLS_PER_HOST per host,
    and the same address checks as the single-URL preview apply. The metadata applies to every document."""
    meta = _meta(body.tags, body.text_type, body.doc_date, body.author)
    with db.session() as conn:
        _corpus(conn, corpus_id)
    urls, rejected = ingest.parse_url_list(body.urls)
    if not urls and not rejected:
        raise HTTPException(400, "The list has no addresses")
    results = [{"url": r["url"], "ok": False, "error": r["error"]} for r in rejected]
    for url in urls:
        def build(policy: str, url=url):
            return importer.import_url(corpus_id, url, meta, body.force_language, policy)
        job = importer.submit(corpus_id, "import", url, build(body.similar), build)
        results.append({"url": url, "ok": True, "job_id": job.id})
    return results


@app.post("/api/preview-file")
async def preview_file(file: UploadFile = File(...), corpus_id: int | None = None, columns: str = ""):
    """Read an uploaded file without saving it, like the URL preview: the text, the reader's warnings and, for a
    PDF, the quality of the extracted text (`quality`: score, level, issues), so it can be checked and trimmed
    before it is added. `corpus_id` gives the language for OCR and for an XLIFF side."""
    lang = None
    if corpus_id is not None:
        with db.session() as conn:
            lang = _corpus(conn, corpus_id)["lang"]
    data = await file.read(ingest.MAX_UPLOAD_BYTES + 1)
    if len(data) > ingest.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File is larger than {ingest.MAX_UPLOAD_BYTES // 1024 // 1024} MB")
    try:
        parsed = await run_in_threadpool(ingest.read_file, file.filename or "file", data, lang, columns)
    except ingest.IngestError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"source": file.filename or "file", **parsed}


class CleanIn(BaseModel):
    raw: list[str] = Field(max_length=1000)          # the `raw` pages of a preview
    fmt: Literal["pdf", "html", "text"]
    corpus_id: int | None = None
    source: str = ""
    lang: str | None = None
    skip: list[Literal["page_furniture", "site_furniture", "edges", "noise"]] = []


@app.post("/api/clean")
def clean_preview(body: CleanIn):
    """Clean the raw pages of a preview again without the steps in `skip` (to put back what a step removed):
    {text, removed, repaired, warnings} as in the preview, and for a PDF the new text's quality. For a web page
    (`fmt` html) with `corpus_id` and a URL `source`, the corpus's other pages of that site are compared; `lang`
    defaults to the corpus language."""
    if sum(len(p) for p in body.raw) > ingest.MAX_TEXT_CHARS:
        raise HTTPException(413, f"The text is longer than {ingest.MAX_TEXT_CHARS} characters")
    lang, counts = body.lang, None
    if body.corpus_id is not None:
        with db.session() as conn:
            lang = lang or _corpus(conn, body.corpus_id)["lang"]
            host = metadata.host_of(body.source, "url")
            if body.fmt == "html" and host:
                counts = cleaning.site_counts(conn, body.corpus_id, host, exclude_source=body.source)
    return ingest.reclean(body.raw, body.fmt, lang, counts, body.skip)


def _tags_by_doc(conn, corpus_id: int) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for r in conn.execute("""SELECT g.doc_id, g.tag FROM doc_tags g JOIN documents d ON d.id=g.doc_id
                             WHERE d.corpus_id=? AND d.deleted_at IS NULL ORDER BY g.tag""", (corpus_id,)):
        out.setdefault(r["doc_id"], []).append(r["tag"])
    return out


@app.get("/api/corpora/{corpus_id}/documents")
def list_documents(corpus_id: int):
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        rows = conn.execute(
            f"""SELECT id,title,source,kind,text_type,doc_date,author,n_tokens,pipeline,lang_check,added,
                      segmented,LENGTH(text) AS chars,
                      CASE WHEN {analysis.PARTNER_LIVE.format(a='documents')} THEN pair_doc_id END AS pair_doc_id
               FROM documents WHERE corpus_id=? AND deleted_at IS NULL ORDER BY id""", (corpus_id,)).fetchall()
        tags = _tags_by_doc(conn, corpus_id)
    try:
        current = nlp.pipeline_name(corpus["lang"])
    except (RuntimeError, ValueError):
        current = None   # no model installed: nothing can be re-annotated, so nothing is "stale"
    return [{**dict(r), "tags": tags.get(r["id"], []),
             "stale": current is not None and importer.is_stale(r["pipeline"], current)} for r in rows]


@app.post("/api/corpora/{corpus_id}/documents", status_code=201)
def add_document(corpus_id: int, body: DocIn, background: bool = False, force_language: bool = False,
                 similar: Similar = "warn"):
    """Add a text. With ?background=true it is queued and answered at once with 202 + a job.

    A text very similar to one already in the corpus is answered with 409 (`code: near_duplicate`, the matches
    and what overlaps in the body); send it again with `similar=import` to add it anyway or `similar=replace`
    to replace the most similar older document."""
    meta = _meta(body.tags, body.text_type, body.doc_date, body.author)
    hashes = bytes.fromhex(body.line_hashes) or None
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if not background:
            try:
                return importer.add_document(conn, corpus, body.title, body.text, body.source,
                                             body.kind, meta, force_language, similar=similar, line_hashes=hashes)
            except importer.ImportRejected as exc:
                raise _rejected(exc) from exc

    def build(policy: str):
        return importer.import_text(corpus_id, body.title, body.text, body.source, body.kind, meta,
                                    force_language, policy, line_hashes=hashes)
    job = importer.submit(corpus_id, "import", body.title or "Pasted text", build(similar), build)
    return JSONResponse({"job_id": job.id}, status_code=202)


@app.post("/api/corpora/{corpus_id}/upload", status_code=202)
async def upload(corpus_id: int, files: list[UploadFile] = File(...), tags: str = "",
                 text_type: str = "", doc_date: str = "", author: str = "",
                 force_language: bool = False, sentences: bool = False, columns: str = "",
                 similar: Similar = "warn"):
    """Queue each file as a background job. Per-file answers: {file, ok, job_id} or {file, ok:false, error}.

    With ?sentences=true a file is read as one sentence per line (Leipzig Corpora Collection files work as
    they are) and split into several documents. `columns` (spreadsheets and CSV) lists the text columns to
    import, by number or header name ("2,4" or "Texto"); empty = detect them. `tags`, `text_type`, `doc_date`
    and `author` apply to every file."""
    meta = _meta(tags, text_type, doc_date, author)
    with db.session() as conn:
        _corpus(conn, corpus_id)
    if len(files) > ingest.MAX_UPLOAD_FILES:
        raise HTTPException(413, f"Too many files in one upload (limit {ingest.MAX_UPLOAD_FILES})")
    limit_mb = ingest.MAX_UPLOAD_BYTES // 1024 // 1024
    results = []
    for f in files:
        name = f.filename or "file"
        data = await f.read(ingest.MAX_UPLOAD_BYTES + 1)   # never buffer more than the limit
        if len(data) > ingest.MAX_UPLOAD_BYTES:
            results.append({"file": name, "ok": False,
                            "error": f"File is larger than {limit_mb} MB (set MAX_UPLOAD_MB to change)"})
            continue
        def build(policy: str, name=name, data=data):
            return importer.import_file(corpus_id, name, data, meta, force_language, sentences, columns, policy)
        job = importer.submit(corpus_id, "import", name, build(similar), build)
        results.append({"file": name, "ok": True, "job_id": job.id})
    return results


def _target_lang(src_lang: str, requested: str = "") -> str:
    """The language of a translation of `src_lang`: the one asked for, or the only other language set up."""
    if requested:
        if requested not in nlp.SUPPORTED:
            raise HTTPException(400, f"Language “{requested}” is not set up; add it in the Languages screen")
        if requested == src_lang:
            raise HTTPException(400, "The target language must differ from the corpus language")
        return requested
    others = [code for code in nlp.SUPPORTED if code != src_lang]
    if len(others) == 1:
        return others[0]
    raise HTTPException(400, "Choose the target language: " + ("add a second language in the Languages screen"
                                                               if not others else "several languages are set up"))


def _partner_corpus(corpus_id: int, partner_corpus_id: int | None, partner_name: str, partner_lang: str = "") -> int:
    """The corpus that receives the translations: an existing one, or a new one in the same project."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if corpus["is_reference"]:
            raise HTTPException(400, "A base corpus cannot hold aligned texts")
        if partner_corpus_id is not None:
            partner = _corpus(conn, partner_corpus_id)
            if partner["id"] == corpus_id or partner["lang"] == corpus["lang"] or partner["is_reference"]:
                raise HTTPException(400, "The partner must be another, non-base corpus in the other language")
            return partner["id"]
        if partner_name.strip():
            return conn.execute(
                "INSERT INTO corpora (name,lang,description,project_id) VALUES (?,?,?,?)",
                (partner_name.strip()[:120], _target_lang(corpus["lang"], partner_lang),
                 f"Translations of “{corpus['name']}”", corpus["project_id"])).lastrowid
    raise HTTPException(400, "Choose the partner corpus (partner_corpus_id) or name a new one (partner_name)")


@app.post("/api/corpora/{corpus_id}/upload-pairs", status_code=202)
async def upload_pairs(corpus_id: int, files: list[UploadFile] = File(...), partner_corpus_id: int | None = None,
                       partner_name: str = "", partner_lang: str = "", swap: bool = False, tags: str = "",
                       text_type: str = "", doc_date: str = "", author: str = "", force_language: bool = False):
    """Import aligned texts (TMX, XLIFF, or two-column .tsv/.csv/.docx table) into this corpus and a partner corpus of
    the other language: pass `partner_corpus_id`, or `partner_name` to create the partner corpus (same project).
    This corpus receives the first language / column, the partner the second (`swap` flips two-column files)."""
    meta = _meta(tags, text_type, doc_date, author)
    partner_id = _partner_corpus(corpus_id, partner_corpus_id, partner_name, partner_lang)
    if len(files) > ingest.MAX_UPLOAD_FILES:
        raise HTTPException(413, f"Too many files in one upload (limit {ingest.MAX_UPLOAD_FILES})")
    results = []
    for f in files:
        name = f.filename or "file"
        data = await f.read(ingest.MAX_UPLOAD_BYTES + 1)
        if len(data) > ingest.MAX_UPLOAD_BYTES:
            results.append({"file": name, "ok": False, "error": "File is larger than "
                            f"{ingest.MAX_UPLOAD_BYTES // 1024 // 1024} MB (set MAX_UPLOAD_MB to change)"})
            continue
        job = importer.submit(corpus_id, "import", name, parallel.import_pairs(
            corpus_id, partner_id, name, data, swap, meta, force_language))
        results.append({"file": name, "ok": True, "job_id": job.id, "partner_corpus_id": partner_id})
    return results


class LookupIn(BaseModel):
    text: str = Field(max_length=segmentlookup.MAX_QUERY_CHARS * 2)
    min_percent: int = Field(default=50, ge=10, le=100)
    limit: int = Field(default=10, ge=1, le=50)


@app.post("/api/corpora/{corpus_id}/segment-lookup")
def segment_lookup(corpus_id: int, body: LookupIn, sq: ScopeQuery = Depends()):
    """Paste a source segment, get the most similar source segments of this corpus's aligned documents, each with
    a match percentage (token-level edit distance: 100 only for identical words; case, punctuation and inline tags
    ignored), its band (100, 95-99, 85-94, 75-84, below 75), the aligned translation and the word-level
    difference (`extra`: in the stored segment only, `missing`: in your segment only). A lookup aid, not a CAT
    tool's match: see docs in the README."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        return _run(segmentlookup.lookup, conn, sq.scope(corpus_id), corpus["lang"], body.text, body.min_percent,
                    body.limit)


@app.get("/api/corpora/{corpus_id}/related")
def related_terms(corpus_id: int, q: str, source: str = "corpus", pos: str | None = None,
                  limit: int = Query(20, ge=1, le=100), with_base: bool = False, sq: ScopeQuery = Depends()):
    """Statistical "related terms" for a lemma: the words that keep similar company. `source=corpus` trains word
    vectors on this corpus (PPMI + SVD; `with_base=true` adds the language's base corpus); `source=model` uses the
    vectors of the spaCy md/lg model (general language; none in sm); `both` gives the two lists. Nothing is added
    to the termbase. The answer says what each source could do (`sources`) so a screen can explain an empty list."""
    if source not in ("corpus", "model", "both"):
        raise HTTPException(400, "source must be corpus, model or both")
    lemma = " ".join(q.lower().split())
    if not lemma:
        raise HTTPException(400, "Type a word (lemma)")
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        lang = corpus["lang"]
        wanted = {p.strip().upper() for p in pos.split(",") if p.strip()} if pos else None
        out: dict = {"query": lemma, "sources": {}, "related": {}}
        if source in ("corpus", "both"):
            emb = related.embedding(conn, sq.scope(corpus_id), lang, with_base)
            if emb is None:
                out["sources"]["corpus"] = {"trained": False, "tokens": 0, "small": True,
                                            "reason": "There is too little text to learn from (at least a few "
                                                      "thousand words, with words that repeat)"}
                out["related"]["corpus"] = []
            else:
                known = lemma in emb.index
                out["sources"]["corpus"] = {
                    "trained": True, "tokens": emb.tokens, "vocabulary": len(emb.lemmas),
                    "small": emb.tokens < related.SMALL_CORPUS, "known": known,
                    "reason": "" if known else f"“{lemma}” is too rare in this corpus to have a vector "
                                               f"(it needs {related.MIN_FREQ} occurrences and a place among the "
                                               f"{related.MAX_VOCAB} most frequent content words)"}
                out["related"]["corpus"] = emb.neighbours(lemma, limit, wanted) if known else []
        if source in ("model", "both"):
            info = related.available(lang)
            found = None
            if info["available"]:
                found = related.model_neighbours(nlp.load_model(lang), lemma, limit)
            out["sources"]["model"] = {**info, "known": found is not None,
                                       "reason": "" if found is not None else (
                                           "The spaCy model in use has no word vectors (use the md or lg model)"
                                           if not info["available"] else f"The model does not know “{lemma}”")}
            out["related"]["model"] = found or []
    return out


@app.get("/api/corpora/{corpus_id}/aligned-partners")
def aligned_partners(corpus_id: int, sq: ScopeQuery = Depends()):
    """The corpora that hold translations of this corpus's aligned documents (what a TMX export can pair it with)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return tmxexport.partners(conn, corpus_id, sq.scope(corpus_id))


@app.get("/api/corpora/{corpus_id}/export-tmx")
def export_tmx(corpus_id: int, partner_corpus_id: int | None = None, markup: bool = True,
               sq: ScopeQuery = Depends()):
    """Download this corpus and its aligned partner as a TMX 1.4b translation memory (this corpus's language is the
    source language). `partner_corpus_id` is needed when the aligned documents have several partner corpora;
    `markup=false` leaves out the inline markup kept from imported TMX files; the document filter narrows the
    documents. Each unit carries its document's title, source, type, date, author and tags as properties."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        scope = sq.scope(corpus_id)
        found = tmxexport.partners(conn, corpus_id, scope)
        if not found:
            raise HTTPException(409, "This corpus has no aligned documents (in the selected documents) to export")
        if partner_corpus_id is None:
            if len(found) > 1:
                raise HTTPException(400, "Several corpora hold translations; choose one with partner_corpus_id: "
                                    + ", ".join(f"{p['id']} ({p['name']})" for p in found))
            partner_corpus_id = found[0]["id"]
        elif partner_corpus_id not in {p["id"] for p in found}:
            raise HTTPException(400, "That corpus holds no translations of these documents")
        project = ""
        if corpus["project_id"]:
            row = conn.execute("SELECT name FROM projects WHERE id=?", (corpus["project_id"],)).fetchone()
            project = row["name"] if row else ""
        body, stats = tmxexport.to_tmx(conn, corpus_id, partner_corpus_id, scope, markup, project)
    name = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in corpus["name"]).strip("-") or "memory"
    return Response(body, media_type="application/x-tmx+xml; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}.tmx"',
        "X-Corpora-Units": str(stats["units"]), "X-Corpora-Skipped-Documents": str(stats["skipped_documents"])})


class AlignLink(BaseModel):
    src: list[str] = Field(max_length=200)
    tgt: list[str] = Field(max_length=200)
    low: bool = False


class AlignConfirm(BaseModel):
    links: list[AlignLink] = Field(max_length=100_000)
    title: str = Field(default="", max_length=200)
    partner_corpus_id: int | None = None
    partner_name: str = ""
    partner_lang: str = ""
    tags: str = ""
    text_type: str = ""
    doc_date: str = ""
    author: str = ""
    force_language: bool = False


async def _read_upload(f: UploadFile) -> dict:
    data = await f.read(ingest.MAX_UPLOAD_BYTES + 1)
    if len(data) > ingest.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"{f.filename or 'file'} is larger than {ingest.MAX_UPLOAD_BYTES // 1024 // 1024} MB "
                                 "(set MAX_UPLOAD_MB to change)")
    try:
        return await run_in_threadpool(ingest.read_file, f.filename or "file", data, clean=False)
    except ingest.IngestError as exc:
        raise HTTPException(400, f"{f.filename or 'file'}: {exc}") from exc


@app.post("/api/corpora/{corpus_id}/align/propose")
async def align_propose(corpus_id: int, source: UploadFile = File(...), target: UploadFile = File(...),
                        target_lang: str = ""):
    """Align a document (this corpus's language) with its translation (the other language). Only proposes:
    nothing is stored until `/align/confirm`. Paragraph breaks of the files are used as anchors."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
    if corpus["is_reference"]:
        raise HTTPException(400, "A base corpus cannot hold aligned texts")
    src_lang, tgt_lang = corpus["lang"], _target_lang(corpus["lang"], target_lang)
    a, b = await _read_upload(source), await _read_upload(target)
    links = await run_in_threadpool(align.propose, a["text"], b["text"], src_lang, tgt_lang)
    return {"title": a["title"], "source_lang": src_lang, "target_lang": tgt_lang,
            "links": [{"src": lk.src, "tgt": lk.tgt, "type": lk.type, "confidence": lk.confidence, "low": lk.low}
                      for lk in links],
            "report": align.links_report(links)}


@app.post("/api/corpora/{corpus_id}/align/confirm", status_code=202)
def align_confirm(corpus_id: int, body: AlignConfirm):
    """Store the reviewed links as an aligned document pair (a background job, like any aligned import).
    Merged sentences become one segment; links with an empty side are not stored (counted in the report)."""
    meta = _meta(body.tags, body.text_type, body.doc_date, body.author)
    pairs, rep = align.confirm_pairs([(lk.src, lk.tgt, lk.low) for lk in body.links])
    if not pairs:
        raise HTTPException(400, "No link has a text on both sides, nothing to store")
    partner_id = _partner_corpus(corpus_id, body.partner_corpus_id, body.partner_name, body.partner_lang)
    title = body.title.strip() or "Aligned documents"
    work = parallel.import_pairs(corpus_id, partner_id, f"{title}.align", b"", False, meta, body.force_language,
                                 preread=pairs)

    def run(job: importer.Job) -> dict:
        return {**work(job), "report": rep}
    job = importer.submit(corpus_id, "import", title, run)
    return {"job_id": job.id, "partner_corpus_id": partner_id, "report": rep}


@app.get("/api/corpora/{corpus_id}/parallel")
def parallel_info(corpus_id: int):
    """Aligned documents of this corpus and the corpora holding their translations."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        row = conn.execute(f"""SELECT COUNT(*) AS docs, COALESCE(SUM(s.n),0) AS segments FROM documents d
                              LEFT JOIN (SELECT doc_id, COUNT(*) AS n FROM segments GROUP BY doc_id) s ON s.doc_id=d.id
                              WHERE d.corpus_id=? AND d.deleted_at IS NULL AND d.segmented=1
                                AND {analysis.PARTNER_LIVE.format(a='d')}""",
                           (corpus_id,)).fetchone()
        partners = conn.execute("""SELECT DISTINCT c.id, c.name, c.lang FROM documents d
                                   JOIN documents p ON p.id=d.pair_doc_id JOIN corpora c ON c.id=p.corpus_id
                                   WHERE d.corpus_id=? AND d.deleted_at IS NULL AND p.deleted_at IS NULL
                                     AND c.deleted_at IS NULL ORDER BY c.name""", (corpus_id,)).fetchall()
        return {"documents": row["docs"], "segments": row["segments"], "partners": [dict(r) for r in partners]}


@app.get("/api/corpora/{corpus_id}/bilingual")
def bilingual(corpus_id: int, q: str, unit: str = "lemma", width: int = Query(8, le=40),
              limit: int = Query(300, ge=1, le=2000), sort: str = "doc", format: str = "json",
              case_sensitive: bool = False, any_order: bool = False, sample: int | None = None,
              advanced: bool = False, accent_insensitive: bool = False, sq: ScopeQuery = Depends()):
    """Concordance over aligned documents, each hit with its segment and the aligned translation."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        res = _run(parallel.bilingual_concordance, conn, sq.scope(corpus_id), q, unit, width, limit, sort,
                   case_sensitive, any_order, sample, advanced, accent_insensitive)
    if format == "csv":
        hidden = ("pos", "doc_id", "span", "matches", "source_marks", "target_marks", "source_terms", "target_terms")
        return _reply([{k: v for k, v in ln.items() if k not in hidden} for ln in res["lines"]],
                      format, "bilingual")
    return res


@app.get("/api/corpora/{corpus_id}/equivalents")
def equivalents(corpus_id: int, q: str, unit: str = "lemma", min_freq: int = 2, exclude_stop: bool = True,
                pos: str | None = None, limit: int = Query(100, le=1000), format: str = "json",
                sq: ScopeQuery = Depends()):
    """Candidate translations of a word or phrase, from the aligned segments of its occurrences."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        res = _run(parallel.equivalents, conn, sq.scope(corpus_id), q, unit, min_freq, exclude_stop,
                   _pos_list(pos), limit)
    return _reply(res["rows"], format, "equivalents") if format == "csv" else res


@app.get("/api/corpora/{corpus_id}/jobs")
def list_jobs(corpus_id: int):
    return importer.jobs_for(corpus_id)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int):
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return asdict(job)


class ResolveIn(BaseModel):
    action: Literal["import", "replace", "skip"]


@app.post("/api/jobs/{job_id}/resolve", status_code=202)
def resolve_job(job_id: int, body: ResolveIn):
    """Decide a held import (a job that failed with code `near_duplicate`): import it anyway, replace the
    older document, or skip it. Import and replace queue a new job and answer `{job_id}`."""
    job = importer.resolve_near_duplicate(job_id, body.action)
    if not job:
        raise HTTPException(404, "Nothing is waiting for a decision on this job (the server may have restarted)")
    return {"job_id": job.id}


@app.get("/api/corpora/{corpus_id}/near-duplicates")
def near_duplicates(corpus_id: int, threshold: float = Query(dedup.THRESHOLD, ge=0.5, le=1.0)):
    """Pairs of documents of this corpus whose wording overlaps at least `threshold` (0.5 to 1). Documents
    imported before fingerprints existed are fingerprinted on the first call."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return dedup.report(conn, corpus_id, threshold)


@app.post("/api/corpora/{corpus_id}/analyse-job", status_code=202)
async def analyse_job(corpus_id: int, file: UploadFile | None = File(None), text: str = Form(""),
                      min_freq: int = Query(2, ge=1), min_corpus_freq: int = Query(3, ge=1),
                      force_language: bool = False, keep_text: bool = False, leverage: bool = False,
                      sq: ScopeQuery = Depends()):
    """Analyse a text you are about to translate (an uploaded file, or `text`) against this corpus and its
    project's termbase. Runs as a job; fetch the report from GET /api/jobs/{id}/result. Nothing is stored unless
    you save the report (POST /api/jobs/{id}/save); the analysed text is kept with a saved report only when
    `keep_text=true` was sent here. `leverage=true` adds a rough figure of how much of the text the aligned documents
    of the corpus already translate (`summary.leverage`, see segmentlookup.py)."""
    with db.session() as conn:
        corpus = dict(_corpus(conn, corpus_id))
    if corpus["is_reference"]:
        raise HTTPException(400, "Pick one of your own corpora, not a base corpus")
    scope = sq.scope(corpus_id)
    if file is not None and file.filename:
        data = await file.read(ingest.MAX_UPLOAD_BYTES + 1)
        if len(data) > ingest.MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"File is larger than {ingest.MAX_UPLOAD_BYTES // 1024 // 1024} MB")
        name = file.filename
    elif text.strip():
        data, name = None, "pasted text"
    else:
        raise HTTPException(400, "Upload a file or paste the text to analyse")
    params = {"min_freq": min_freq, "min_corpus_freq": min_corpus_freq, "force_language": force_language,
              "leverage": leverage,
              "tags": list(scope.tags), "text_type": scope.text_type, "date_from": scope.date_from,
              "date_to": scope.date_to, "docs": list(scope.doc_ids)}

    def work(job):
        parsed = ingest.read_file(name, data, corpus["lang"], progress=lambda f: job.set_progress(f * 0.5),
                                  clean=False) \
            if data is not None else {"text": text, "warnings": []}
        body = parsed["text"]
        with db.session() as conn:
            job.payload = jobanalysis.analyse(conn, scope, corpus, body, min_freq=min_freq,
                                              min_corpus_freq=min_corpus_freq, force_language=force_language,
                                              leverage=leverage, progress=job.set_progress)
        job.meta = {"source": "" if data is None else name, "params": params}
        job.text = body if keep_text else None
        return {"summary": job.payload["summary"], "warnings": parsed["warnings"]}
    job = importer.submit(corpus_id, "analysis", name, work)
    return {"job_id": job.id}


@app.post("/api/projects/{project_id}/validate", status_code=202)
async def validate_translation(project_id: int, source_doc_id: int | None = Form(None), source_text: str = Form(""),
                               file: UploadFile | None = File(None), text: str = Form(""),
                               force_language: bool = Form(False)):
    """Validate a translation against its source: a live document of the project's Source side (`source_doc_id`)
    or a pasted passage (`source_text`), and the translation as an uploaded file or `text`. Runs as a job on the
    Source corpus; fetch the report from GET /api/jobs/{id}/result. Nothing is stored unless the report is saved,
    and then only its findings (never the texts)."""
    with db.session() as conn:
        project = _project(conn, project_id)
        source_id, _ = _project_sides(conn, project_id)
        if (source_doc_id is None) == (not source_text.strip()):
            raise HTTPException(400, "Choose a source document or paste a source passage (one of them)")
        uploaded = file is not None and bool(file.filename)
        if uploaded == bool(text.strip()):
            raise HTTPException(400, "Upload the translation or paste it (one of them)")
        if source_doc_id is not None:
            row = conn.execute("SELECT title, text FROM documents WHERE id=? AND corpus_id=? AND deleted_at IS NULL",
                               (source_doc_id, source_id)).fetchone()
            if not row:
                raise HTTPException(404, "Document not found on the project's source side")
            source, source_label, source_words = row["text"], row["title"], None
        else:
            source_words = len(source_text.split())
            source, source_label = source_text, f"pasted passage, {source_words} words"
    data: bytes | None = None
    if file is not None and file.filename:
        data = await file.read(ingest.MAX_UPLOAD_BYTES + 1)
        if len(data) > ingest.MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"File is larger than {ingest.MAX_UPLOAD_BYTES // 1024 // 1024} MB")
        name = file.filename
    else:
        name = "pasted text"
    tgt_lang = project["tgt_lang"]

    def work(job):
        parsed = ingest.read_file(name, data, tgt_lang, progress=lambda f: job.set_progress(f * 0.3), clean=False) \
            if data is not None else {"text": text, "warnings": []}
        with db.session() as conn:
            job.payload = validation.validate(
                conn, project, source, parsed["text"], source_label=source_label, translation_label=name,
                force_language=force_language, progress=lambda f: job.set_progress(0.3 + 0.7 * f))
        # what the labels stand for, so the screen can word them in its own language
        job.payload.update({"source_words": source_words, "translation_pasted": data is None})
        job.meta = {"source": name, "params": {"kind": "validation", "force_language": force_language,
                                               "source_words": source_words, "translation_pasted": data is None}}
        job.text = None
        return {"summary": job.payload["summary"], "warnings": parsed["warnings"]}
    job = importer.submit(source_id, "validation", name, work)
    return {"job_id": job.id}


_JOB_SECTIONS = ("key_terms", "gaps", "known_terms", "phrases")


def _annotated_report(payload: dict, corpus_id: int) -> dict:
    """The report with `in_termbase` / `dropped` on its candidate tables, as of now (the termbase and the stop
    list may have changed since the analysis ran)."""
    report = dict(payload)
    with db.session() as conn:
        corpus = conn.execute("SELECT * FROM corpora WHERE id=?", (corpus_id,)).fetchone()
        if corpus:
            for name in ("key_terms", "gaps", "phrases"):
                report[name] = candidates.annotate(conn, corpus, [dict(r) for r in report[name]])
    return report


def _report_reply(payload: dict, corpus_id: int, section: str, fmt: str, title: str, source: str):
    """Shared by a finished job and a saved report: the whole report as JSON or one workbook (`format=xlsx`),
    or one table as JSON or CSV (`section`, Job reports only)."""
    is_validation = payload.get("kind") == "validation"
    if not section:
        if fmt == "xlsx":
            media, ext = _EXPORTS["xlsx"]
            body = jobreports.to_xlsx(payload, title, source)
            name = "validation-report" if is_validation else "job-report"
            return Response(body, media_type=media, headers={"Content-Disposition": 'attachment; '
                                                             f'filename="{name}.{ext}"'})
        return dict(payload) if is_validation else _annotated_report(payload, corpus_id)
    if is_validation:
        raise HTTPException(400, "A validation report has no sections to download")
    if section not in _JOB_SECTIONS:
        raise HTTPException(400, f"section must be one of {', '.join(_JOB_SECTIONS)}")
    rows = payload[section]
    if section == "known_terms":
        rows = [{"term": r["item"], "occurrences": r["occurrences"], "example": r["example"],
                 "translations": "; ".join(f"{t['term'] or '—'} [{t['status']}]" for t in r["translations"])}
                for r in rows]
    return _reply(rows, fmt, section)


@app.get("/api/jobs/{job_id}/result")
def job_result(job_id: int, section: str = "", format: str = "json"):
    """The report of an analysis job; `section` + `format=csv` downloads one table, `format=xlsx` the whole
    report as one workbook."""
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or job.payload is None:
        raise HTTPException(409, "The job has no result (yet)")
    meta = job.meta or {}
    return _report_reply(job.payload, job.corpus_id, section, format, job.label, meta.get("source", ""))


class ReportSave(BaseModel):
    title: str = Field(default="", max_length=200)


@app.post("/api/jobs/{job_id}/save")
def save_report(job_id: int, body: ReportSave):
    """Keep the report of a finished analysis (with the analysed text only if `keep_text` was asked when it ran)
    so it can be reopened after a restart. Saving twice returns the same report."""
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or job.payload is None:
        raise HTTPException(409, "The job has no result (yet)")
    with db.session() as conn:
        corpus = conn.execute(f"SELECT id FROM corpora c WHERE id=? AND {trash.live_corpus()}",
                              (job.corpus_id,)).fetchone()
        if not corpus:
            raise HTTPException(404, "Corpus not found")
        if job.report_id is not None and jobreports.get(conn, job.report_id):
            return {"id": job.report_id, "saved_before": True}
        meta = job.meta or {}
        source = meta.get("source", "")
        title = body.title.strip() or f"{source or 'Pasted text'} · {time.strftime('%Y-%m-%d %H:%M')}"
        job.report_id = jobreports.save(  # type: ignore[misc]   # per-job attribute, see importer.Job
            conn, job.corpus_id, job.payload, title, source, meta.get("params", {}), job.text)
    return {"id": job.report_id, "saved_before": False}


def _stored_report(conn, report_id: int):
    row = jobreports.get(conn, report_id)
    if not row:
        raise HTTPException(404, "Report not found")
    return row


@app.get("/api/corpora/{corpus_id}/reports")
def list_reports(corpus_id: int, kind: Literal["job", "validation"] = "job"):
    """The saved reports of this corpus of one kind (Job analyses by default, or validations), newest first."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return jobreports.listing(conn, corpus_id, kind)


@app.get("/api/reports/{report_id}/result")
def report_result(report_id: int, section: str = "", format: str = "json"):
    """A saved report, as GET /api/jobs/{id}/result gives it (the table flags are as of now), plus `title`,
    `source`, `created` and `has_text`."""
    with db.session() as conn:
        row = _stored_report(conn, report_id)
    payload = json.loads(row["payload"])
    res = _report_reply(payload, row["corpus_id"], section, format, row["title"], row["source"])
    if isinstance(res, dict):
        res.update({"report_id": row["id"], "title": row["title"], "source": row["source"],
                    "created": row["created"], "has_text": row["text"] is not None,
                    "params": json.loads(row["params"])})
        if payload.get("kind") == "validation":
            res.update({"highlights": [], "text_kept": False})        # a validation report never keeps the text
    return res


@app.get("/api/reports/{report_id}/text")
def report_text(report_id: int):
    """The analysed text, if it was kept with the report."""
    with db.session() as conn:
        row = _stored_report(conn, report_id)
        if row["text"] is None:
            raise HTTPException(404, "The text was not kept with this report")
        lang = conn.execute("SELECT lang FROM corpora WHERE id=?", (row["corpus_id"],)).fetchone()["lang"]
    return {"text": row["text"], "lang": lang}


@app.delete("/api/reports/{report_id}", status_code=204)
def delete_report(report_id: int):
    """Delete a saved report for good, with the text kept in it."""
    with db.session() as conn:
        _stored_report(conn, report_id)
        jobreports.delete(conn, report_id)
    return Response(status_code=204)


@app.post("/api/corpora/{corpus_id}/reannotate", status_code=202)
def reannotate(corpus_id: int, only_stale: bool = True):
    """Re-run the current NLP model over the stored texts (all documents, or just outdated ones)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
    job = importer.submit(corpus_id, "reannotate", "Re-annotate documents",
                          importer.reannotate_corpus(corpus_id, only_stale))
    return {"job_id": job.id}


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: int):
    with db.session() as conn:
        row = conn.execute(f"""SELECT d.* FROM documents d JOIN corpora c ON c.id=d.corpus_id
                               WHERE d.id=? AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                           (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        tags = [r[0] for r in conn.execute("SELECT tag FROM doc_tags WHERE doc_id=? ORDER BY tag", (doc_id,))]
        doc = dict(row)
        doc.pop("fingerprint")      # internal: binary sketch and line hashes, not for the API
        doc.pop("line_hashes")
        doc["can_revert"] = doc.pop("prev_text") is not None
        return {**doc, "tags": tags}


@app.get("/api/documents/{doc_id}/blocks")
def document_blocks(doc_id: int, start: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=docview.MAX_BLOCKS)):
    """A page of the whole document to read: `limit` blocks from block `start` (paragraphs of the original
    text, or aligned segments with their translations), the total number of blocks, and the document's
    metadata. For reading a long document page by page without downloading it all at once."""
    with db.session() as conn:
        try:
            return docview.blocks(conn, doc_id, start, limit)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc


@app.get("/api/documents/{doc_id}/context")
def document_context(doc_id: int, pos: int = Query(ge=0), span: int = Query(1, ge=1, le=200),
                     radius: int = Query(3, ge=0, le=docview.MAX_RADIUS)):
    """The text around the token at `pos`: `radius` sentences (or aligned segments, with their translations)
    on each side, the hit marked by character offsets, and the document's metadata. For 'open the document
    at this hit' without downloading the whole text."""
    with db.session() as conn:
        try:
            return docview.context(conn, doc_id, pos, span, radius)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.patch("/api/documents/{doc_id}")
def update_document(doc_id: int, body: DocPatch):
    """Edit a document's title and metadata (only the fields you send are changed)."""
    sent = body.model_fields_set
    with db.session() as conn:
        row = conn.execute(f"""SELECT d.* FROM documents d JOIN corpora c ON c.id=d.corpus_id
                               WHERE d.id=? AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                           (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        if "title" in sent and body.title:
            conn.execute("UPDATE documents SET title=? WHERE id=?", (body.title.strip(), doc_id))
        meta = _meta(body.tags if "tags" in sent else None,
                     (body.text_type if "text_type" in sent else row["text_type"]) or "",
                     (body.doc_date if "doc_date" in sent else row["doc_date"]) or "",
                     (body.author if "author" in sent else row["author"]) or "")
        conn.execute("UPDATE documents SET text_type=?, doc_date=?, author=? WHERE id=?",
                     (meta["text_type"], meta["doc_date"], meta["author"], doc_id))
        if "tags" in sent:
            metadata.set_tags(conn, doc_id, meta["tags"])
    return {"ok": True}


class DocBulk(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20000)
    add_tags: str | list[str] | None = None
    remove_tags: str | list[str] | None = None
    text_type: str | None = None
    doc_date: str | None = None
    author: str | None = None


class DocIds(BaseModel):
    ids: list[int] = Field(max_length=20000)


@app.patch("/api/documents")
def bulk_update_documents(body: DocBulk):
    """Add/remove tags on, and set the text type, date or author of, the selected documents (only the fields
    you send are changed; all or nothing)."""
    ids = list(dict.fromkeys(body.ids))
    try:
        add = metadata.normalize_tags(body.add_tags)
        remove = metadata.normalize_tags(body.remove_tags)
        clean = metadata.clean_meta(body.text_type or "", body.doc_date or "", body.author or "")
    except metadata.MetadataError as exc:
        raise HTTPException(400, str(exc)) from exc
    fields: dict[str, str] = {k: clean[k] for k in ("text_type", "doc_date", "author") if k in body.model_fields_set}
    with db.session() as conn:
        marks = ",".join("?" * len(ids))
        found = conn.execute(f"""SELECT COUNT(*) FROM documents d JOIN corpora c ON c.id=d.corpus_id
                                 WHERE d.id IN ({marks}) AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                             ids).fetchone()[0]
        if found != len(ids):
            raise HTTPException(404, "Document not found")
        try:
            return {"updated": metadata.bulk_update(conn, ids, add, remove, fields)}
        except metadata.MetadataError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.post("/api/documents/delete")
def bulk_delete_documents(body: DocIds):
    """Moves the selected documents to the Trash; returns how many were moved."""
    with db.session() as conn:
        return {"deleted": trash.trash_documents(conn, list(dict.fromkeys(body.ids)))}


@app.delete("/api/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int):
    """Moves the document to the Trash (its metadata and aligned-partner link are kept for a restore)."""
    with db.session() as conn:
        trash.trash_documents(conn, [doc_id])


class DocText(BaseModel):
    text: str


def _reindex(corpus_id: int, doc_id: int, title: str, change) -> JSONResponse:
    """Runs `change(conn)` (which stores the new text) and the re-index in one transaction, in a job: a failure
    keeps the document as it was."""
    def work(job: importer.Job) -> dict:
        with db.session() as conn:
            change(conn)
            return {"updated": int(importer.reannotate_document(conn, doc_id, job.set_progress))}
    job = importer.submit(corpus_id, "reannotate", title, work)
    return JSONResponse({"job_id": job.id}, status_code=202)


def _checked(doc_id: int, check) -> tuple[int, str, object]:
    """Runs `check(conn)` (the edit without storing it): its result, with the document's corpus and title.
    Refusals are answered at once."""
    with db.session() as conn:
        try:
            result = check(conn)
            row = conn.execute("SELECT corpus_id, title FROM documents WHERE id=?", (doc_id,)).fetchone()
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except importer.ImportRejected as exc:
            raise HTTPException(exc.status, {"message": exc.message, "code": exc.code}) from exc
    return row["corpus_id"], row["title"], result


@app.post("/api/documents/{doc_id}/text")
def edit_document_text(doc_id: int, body: DocText):
    """Replace the document's text (the old one is kept for one revert) and re-index it in a background job:
    202 + {job_id}. Text and index change together: if the re-index fails, nothing changes. The same text answers
    200 + {job_id: null}. Refused like an import: too short or large (400, 413), identical to another document of
    the corpus (409 `duplicate`), and for an aligned document, a different number of lines (400 `line_count`)."""
    corpus_id, title, changed = _checked(doc_id, lambda conn: textedit.set_text(conn, doc_id, body.text, False))
    if not changed:
        return {"job_id": None}
    return _reindex(corpus_id, doc_id, title, lambda conn: textedit.set_text(conn, doc_id, body.text))


@app.post("/api/documents/{doc_id}/revert")
def revert_document_text(doc_id: int):
    """Go back to the text before the last edit (a second revert undoes the revert) and re-index: 202 + {job_id}.
    404 when the document has never been edited."""
    corpus_id, title, _ = _checked(doc_id, lambda conn: textedit.revert(conn, doc_id, False))
    return _reindex(corpus_id, doc_id, title, lambda conn: textedit.revert(conn, doc_id))


@app.get("/api/corpora/{corpus_id}/facets")
def facets(corpus_id: int):
    """The metadata values present in a corpus, to build filters."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        tags = conn.execute("""SELECT g.tag AS tag, COUNT(*) AS docs FROM doc_tags g JOIN documents d ON d.id=g.doc_id
                               WHERE d.corpus_id=? AND d.deleted_at IS NULL
                               GROUP BY g.tag ORDER BY docs DESC, tag""", (corpus_id,))
        types = conn.execute("""SELECT text_type, COUNT(*) AS docs FROM documents
                                WHERE corpus_id=? AND deleted_at IS NULL AND text_type<>''
                                GROUP BY text_type ORDER BY docs DESC, text_type""", (corpus_id,))
        dates = conn.execute("""SELECT MIN(doc_date), MAX(doc_date) FROM documents
                                WHERE corpus_id=? AND deleted_at IS NULL AND doc_date<>''""", (corpus_id,)).fetchone()
        return {"tags": [dict(r) for r in tags], "text_types": [dict(r) for r in types],
                "date_min": dates[0] or "", "date_max": dates[1] or ""}


@app.get("/api/corpora/{corpus_id}/scope")
def scope_info(corpus_id: int, sq: ScopeQuery = Depends()):
    """How many documents and words a filter selects (the size every analysis will then use)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        scope = sq.scope(corpus_id)
        return {"filtered": scope.filtered, "docs": analysis.n_docs(conn, scope),
                "words": analysis.corpus_size(conn, scope),
                "total_docs": analysis.n_docs(conn, corpus_id), "total_words": analysis.corpus_size(conn, corpus_id)}


# --------------------------------------------------------------------------- analyses
@app.get("/api/corpora/{corpus_id}/frequency")
def frequency(corpus_id: int, unit: str = "lemma", pos: str | None = None, min_freq: int = 1,
              exclude_stop: bool = True, limit: int = Query(500, le=5000), format: str = "json",
              with_reference: bool = False, sq: ScopeQuery = Depends()):
    """`with_reference=true` adds ref_freq / ref_per_million from the language's base corpus."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        ref_id = _base_corpus_id(conn, corpus) if with_reference else None
        rows = _run(analysis.frequency, conn, sq.scope(corpus_id), unit, _pos_list(pos), min_freq,
                    exclude_stop, True, limit)
        if ref_id:
            analysis.add_reference_columns(conn, rows, ref_id, unit)
        if format != "csv":
            candidates.annotate(conn, corpus, rows)
    return _reply(rows, format, "frequency")


@app.get("/api/query/explain")
def explain_query(q: str, unit: str = "lemma", case_sensitive: bool = False, advanced: bool = False,
                  accent_insensitive: bool = False):
    """The query in words, or `ok: false` with the message and the 1-based `position` of the mistake."""
    try:
        return {"ok": True, "parsed": analysis.explain(q, unit, case_sensitive, advanced, accent_insensitive)}
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "position": getattr(exc, "position", None)}


@app.get("/api/corpora/{corpus_id}/concordance")
def concordance(corpus_id: int, q: str, unit: str = "lemma", width: int = Query(8, le=40),
                limit: int = Query(300, ge=1, le=2000), sort: str = "doc", format: str = "json",
                case_sensitive: bool = False, any_order: bool = False, sample: int | None = None,
                advanced: bool = False, accent_insensitive: bool = False, sq: ScopeQuery = Depends()):
    """`case_sensitive` matches the written form; `*` starts or ends a word (contrat*, *miento); `any_order`
    finds the words anywhere in one sentence; `sample=<seed>` returns a reproducible random selection of
    `limit` hits; `sort` is doc, left, right, or l1 l2 r1 r2 (the 1st/2nd word to the left/right).
    `advanced=true` reads `q` as a token query (regex, lemma/pos conditions, `|`, gaps;
    docs/analysis.md, "Advanced query language") and returns it in words as `parsed`;
    `accent_insensitive=true` makes `cafe` find `café`."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        res = _run(analysis.concordance, conn, sq.scope(corpus_id), q, unit, width, limit, sort,
                   case_sensitive, any_order, sample, advanced, accent_insensitive)
        termhits.mark_kwic(conn, corpus_id, res["lines"], width)
    if format == "csv":
        hidden = ("pos", "matches", "span", "left_terms", "node_terms", "right_terms")
        return _reply([{k: v for k, v in ln.items() if k not in hidden} for ln in res["lines"]],
                      format, "concordance")
    return res


@app.get("/api/corpora/{corpus_id}/dispersion")
def dispersion(corpus_id: int, q: str, unit: str = "lemma", format: str = "json", case_sensitive: bool = False,
               any_order: bool = False, advanced: bool = False, accent_insensitive: bool = False,
               sq: ScopeQuery = Depends()):
    """Where a query occurs across the documents (a "plot"): per document the hit count, the figure per million
    words and the relative position of each hit. Takes the same query options as the concordance, so the
    counts match it; documents without a hit are listed too. CSV: one row per document."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        res = _run(analysis.dispersion, conn, sq.scope(corpus_id), q, unit, case_sensitive, any_order, advanced,
                   accent_insensitive)
    if format == "csv":
        return _reply([{k: v for k, v in d.items() if k not in ("marks", "length")} for d in res["docs"]],
                      format, "dispersion")
    return res


@app.get("/api/corpora/{corpus_id}/collocations")
def collocations(corpus_id: int, q: str, left: int = Query(4, ge=0, le=15),
                 right: int = Query(4, ge=0, le=15), min_freq: int = 2, exclude_stop: bool = True,
                 pos: str | None = None, limit: int = Query(200, le=2000), format: str = "json",
                 with_reference: bool = False, sq: ScopeQuery = Depends()):
    """`with_reference=true` adds the collocate's ref_freq / ref_per_million from the base corpus."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        ref_id = _base_corpus_id(conn, corpus) if with_reference else None
        res = _run(analysis.collocations, conn, sq.scope(corpus_id), q, left, right, min_freq,
                   exclude_stop, _pos_list(pos), limit)
        if ref_id:
            analysis.add_reference_columns(conn, res["rows"], ref_id, "lemma")
        if format != "csv":
            candidates.annotate(conn, corpus, res["rows"])
    return _reply(res["rows"], format, "collocations") if format == "csv" else res


@app.get("/api/corpora/{corpus_id}/ngrams")
def ngrams(corpus_id: int, n: int = 3, unit: str = "form", min_freq: int = 2, min_docs: int = 1,
           edge_stop: bool = False, limit: int = Query(300, le=3000), format: str = "json",
           sq: ScopeQuery = Depends()):
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        rows = _run(analysis.ngrams, conn, sq.scope(corpus_id), n, unit, min_freq, min_docs, edge_stop, limit)
        if format != "csv":
            candidates.annotate(conn, corpus, rows)
    return _reply(rows, format, "ngrams")


@app.get("/api/corpora/{corpus_id}/keyness")
def keyness(corpus_id: int, ref: int | None = None, unit: str = "lemma", min_freq: int = 3,
            exclude_stop: bool = True, pos: str | None = None,
            both_directions: bool = False,
            limit: int = Query(300, le=3000), format: str = "json", sq: ScopeQuery = Depends()):
    """Compare (the selected documents of) this corpus with `ref`, or, when omitted, with the language's
    base corpus. The filter narrows the studied corpus only, never the reference. `both_directions` also
    lists the words found only in the reference (under-used), each row tagged with `direction`."""
    with db.session() as conn:
        c = _corpus(conn, corpus_id)
        if ref is None:
            ref = _base_corpus_id(conn, c)
        elif ref == corpus_id:
            raise HTTPException(400, "A corpus cannot be compared with itself")
        elif _corpus(conn, ref)["lang"] != c["lang"]:
            raise HTTPException(400, "Reference corpus must have the same language")
        rows = _run(analysis.keyness, conn, sq.scope(corpus_id), ref, unit, min_freq, exclude_stop,
                    _pos_list(pos), limit, both_directions)
        if format != "csv":
            candidates.annotate(conn, c, rows)
    return _reply(rows, format, "keyness")


# --------------------------------------------------------------------------- examples & termbase
@app.get("/api/corpora/{corpus_id}/examples")
def examples(corpus_id: int, q: str, unit: str = "lemma", limit: int = Query(5, ge=1, le=20),
             sq: ScopeQuery = Depends()):
    """Whole sentences containing a word or phrase: candidates for a term's example sentence."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return _run(analysis.examples, conn, sq.scope(corpus_id), q, unit, limit)


# --- candidate review: the stop list (T02)
class RejectionIn(BaseModel):
    terms: list[str] = Field(min_length=1, max_length=5000)


@app.get("/api/corpora/{corpus_id}/rejections")
def list_rejections(corpus_id: int):
    """Terms dropped from this corpus's project and language (the stop list)."""
    with db.session() as conn:
        return candidates.list_rejections(conn, _corpus(conn, corpus_id))


@app.post("/api/corpora/{corpus_id}/rejections")
def reject_terms(corpus_id: int, body: RejectionIn):
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if corpus["project_id"] is None:
            raise HTTPException(400, "A base corpus has no stop list: drop terms in a project")
        return {"added": candidates.reject(conn, corpus, body.terms)}


@app.post("/api/corpora/{corpus_id}/rejections/restore")
def restore_terms(corpus_id: int, body: RejectionIn):
    with db.session() as conn:
        return {"restored": candidates.restore(conn, _corpus(conn, corpus_id), body.terms)}


@app.post("/api/corpora/{corpus_id}/term-status")
def term_status(corpus_id: int, body: RejectionIn):
    """`in_termbase` and `dropped` for arbitrary terms (candidates kept on the client)."""
    with db.session() as conn:
        rows = [{"item": t} for t in body.terms]
        return candidates.annotate(conn, _corpus(conn, corpus_id), rows)


class TermIn(BaseModel):
    project_id: int                    # the entry takes the project's language pair
    src_term: str
    tgt_term: str = ""
    pos: str = ""
    status: str = "candidate"
    domain: str = ""
    definition: str = ""
    notes: str = ""
    context: str = ""
    context_source: str = ""
    tgt_context: str = ""              # an example sentence in the target language
    origin: str = "manual"
    concept_id: int | None = None      # join this concept as a synonym (same project and language pair)
    src_gender: str = ""
    src_number: str = ""
    tgt_gender: str = ""
    tgt_number: str = ""
    src_note: str = ""
    tgt_note: str = ""


class TermPatch(BaseModel):
    src_term: str | None = None
    tgt_term: str | None = None
    pos: str | None = None
    status: str | None = None
    domain: str | None = None
    definition: str | None = None
    notes: str | None = None
    context: str | None = None
    context_source: str | None = None
    tgt_context: str | None = None
    src_gender: str | None = None
    src_number: str | None = None
    tgt_gender: str | None = None
    tgt_number: str | None = None
    src_note: str | None = None
    tgt_note: str | None = None


_TERM_CONFLICT = "This term and translation are already in the termbase"


def _term_error(exc: Exception) -> HTTPException:
    return HTTPException(400, str(exc))


@app.get("/api/terms")
def list_terms(project: str = "", status: str = "", q: str = "", limit: int = Query(5000, le=20000), sort: str = "",
               dir: str = "asc", domain: str = "", pos: str = "", modified_since: str = ""):
    """Termbase entries. project: '' (every live project) or a project id. status: comma list.
    sort: a column name (src_term, tgt_term, pos, status, domain, updated...), dir: asc or desc;
    domain, pos and modified_since (YYYY-MM-DD) filter."""
    try:
        with db.session() as conn:
            return termbase.list_terms(conn, project, tuple(x for x in status.split(",") if x), q, limit, sort=sort,
                                       desc=dir == "desc", domain=domain, pos=pos, modified_since=modified_since)
    except termbase.TermError as exc:
        raise _term_error(exc) from exc


@app.get("/api/terms/lemma-matches")
def term_lemma_matches(project_id: int, src_term: str = Query("", max_length=200), exclude_id: int | None = None):
    """The project's entries whose source term has the same lemmas as `src_term` (asked while the term is typed),
    and `lemma`: the lemma form of a single inflected word ("paredes" -> "pared"), else null."""
    with db.session() as conn:
        project = _project(conn, project_id)
        if not src_term.strip():
            return {"lemma": None, "matches": []}
        return {"lemma": termbase.suggested_lemma(src_term, project["src_lang"]),
                "matches": termbase.lemma_matches(conn, project_id, project["src_lang"], project["tgt_lang"],
                                                  src_term, exclude_id=exclude_id)}


@app.post("/api/terms", status_code=201)
def create_term(body: TermIn):
    with db.session() as conn:
        project = _project(conn, body.project_id)
        try:
            entry = termbase.clean({**body.model_dump(exclude={"project_id", "concept_id"}),
                                    "src_lang": project["src_lang"], "tgt_lang": project["tgt_lang"]})
            termbase.check_consistency(entry)
        except termbase.TermError as exc:
            raise _term_error(exc) from exc
        termbase.drop_trashed_twin(conn, body.project_id, entry["src_lang"], entry["tgt_lang"], entry["src_term"],
                                   entry["tgt_term"])
        try:
            termbase.check_lemma_duplicate(conn, body.project_id, entry["src_lang"], entry["tgt_lang"],
                                           entry["src_term"], entry["tgt_term"])
        except termbase.TermConflict as exc:
            raise HTTPException(409, _TERM_CONFLICT) from exc
        try:
            concept = termbase.assign_concept(conn, body.project_id, entry["src_lang"], entry["tgt_lang"],
                                              entry["src_term"], body.concept_id)
        except termbase.TermError as exc:
            raise _term_error(exc) from exc
        try:
            cur = conn.execute(
                """INSERT INTO terms (project_id,src_lang,tgt_lang,src_term,tgt_term,pos,status,domain,definition,
                                      notes,context,context_source,origin,concept_id,src_gender,src_number,
                                      tgt_gender,tgt_number,src_note,tgt_note,tgt_context)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (body.project_id, entry["src_lang"], entry["tgt_lang"], entry["src_term"], entry["tgt_term"],
                 entry.get("pos", ""), entry.get("status", "candidate"), entry.get("domain", ""),
                 entry.get("definition", ""), entry.get("notes", ""), entry.get("context", ""),
                 entry.get("context_source", ""), entry.get("origin", "manual"), concept,
                 entry.get("src_gender", ""), entry.get("src_number", ""), entry.get("tgt_gender", ""),
                 entry.get("tgt_number", ""), entry.get("src_note", ""), entry.get("tgt_note", ""),
                 entry.get("tgt_context", "")))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, _TERM_CONFLICT) from exc
        return {"id": cur.lastrowid, "concept_id": concept}


class TermBulk(BaseModel):
    ids: list[int] = Field(max_length=20000)
    status: str | None = None
    domain: str | None = None


@app.patch("/api/terms")
def bulk_update_terms(body: TermBulk):
    """Set the status and/or domain of the selected entries (all or nothing)."""
    try:
        with db.session() as conn:
            return {"updated": termbase.bulk_update(conn, body.ids, status=body.status, domain=body.domain)}
    except termbase.TermError as exc:
        raise _term_error(exc) from exc


class TermIds(BaseModel):
    ids: list[int] = Field(max_length=20000)


@app.post("/api/terms/delete")
def bulk_delete_terms(body: TermIds):
    try:
        with db.session() as conn:
            return {"deleted": termbase.bulk_delete(conn, body.ids)}
    except termbase.TermError as exc:
        raise _term_error(exc) from exc


@app.patch("/api/terms/{term_id}")
def update_term(term_id: int, body: TermPatch):
    sent = {k: getattr(body, k) for k in body.model_fields_set}
    with db.session() as conn:
        row = conn.execute("SELECT * FROM terms WHERE id=? AND deleted_at IS NULL", (term_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Term not found")
        try:
            changes = termbase.clean(sent, partial=True)
            termbase.check_consistency({**dict(row), **changes})
            if "src_term" in changes and not changes["src_term"]:
                raise termbase.TermError("The source term is required")
        except termbase.TermError as exc:
            raise _term_error(exc) from exc
        if "tgt_term" in changes and (changes["tgt_term"] or "").lower() != (row["tgt_term"] or "").lower():
            # another word: the bench's measure and the target example were of the old one
            changes["evidence"] = ""
            changes.setdefault("tgt_context", "")
        if changes:
            cols = ", ".join(f"{k}=?" for k in changes)
            merged = {**dict(row), **changes}
            termbase.drop_trashed_twin(conn, row["project_id"], merged["src_lang"], merged["tgt_lang"],
                                       merged["src_term"], merged["tgt_term"], keep_id=term_id)
            if termbase.pair_changed(row["src_term"], row["tgt_term"], merged["src_term"], merged["tgt_term"],
                                     merged["src_lang"]):
                try:
                    termbase.check_lemma_duplicate(conn, row["project_id"], merged["src_lang"], merged["tgt_lang"],
                                                   merged["src_term"], merged["tgt_term"], exclude_id=term_id)
                except termbase.TermConflict as exc:
                    raise HTTPException(409, _TERM_CONFLICT) from exc
            try:
                conn.execute(f"UPDATE terms SET {cols}, updated=CURRENT_TIMESTAMP WHERE id=?",
                             [*changes.values(), term_id])
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, _TERM_CONFLICT) from exc
    return {"ok": True}


@app.delete("/api/terms/{term_id}", status_code=204)
def delete_term(term_id: int):
    """Moves the entry to the Trash."""
    with db.session() as conn:
        trash.trash_terms(conn, [term_id])


_EXPORTS = {"csv": ("text/csv; charset=utf-8", "csv"), "xlsx": (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "tbx": ("application/xml", "tbx"), "tbx2": ("application/xml", "tbx")}


@app.get("/api/terms/export")
def export_terms(format: str = "tbx", project: str = "", status: str = "approved,admitted", ids: str = ""):
    """Download the termbase as `tbx` (ISO 30042:2019), `tbx2` (ISO 30042:2008, most CAT tools),
    `xlsx` or `csv`. By default approved and admitted entries; add `candidate` to status to include candidates.
    `ids=1,2,3` exports exactly those entries (any status), e.g. the glossary of an analysed job."""
    if format not in _EXPORTS:
        raise HTTPException(400, f"format must be one of {', '.join(_EXPORTS)}")
    try:
        with db.session() as conn:
            if ids:
                wanted = {int(x) for x in ids.split(",") if x.strip().isdigit()}
                rows = [r for r in termbase.list_terms(conn, project) if r["id"] in wanted]
            else:
                rows = termbase.list_terms(conn, project, tuple(x for x in status.split(",") if x))
    except termbase.TermError as exc:
        raise _term_error(exc) from exc
    if format == "csv":
        body = termexport.to_csv(rows).encode("utf-8")
    elif format == "xlsx":
        body = termexport.to_xlsx(rows)
    else:
        body = termexport.to_tbx(rows, 2 if format == "tbx2" else 3)
    media, ext = _EXPORTS[format]
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="termbase.{ext}"'})


# --------------------------------------------------------------------------- glossary import (T03)
async def _import_input(file: UploadFile, project_id: int):
    data = await file.read(termimport.MAX_BYTES + 1)
    with db.session() as conn:
        _project(conn, project_id)
    return data, file.filename or ""


@app.post("/api/terms/import/preview")
async def import_preview(file: UploadFile = File(...), project_id: int = Form(...)):
    """The first rows of a spreadsheet and a guessed column mapping (or just `kind: tbx`)."""
    data, name = await _import_input(file, project_id)
    try:
        return termimport.preview(data, name)
    except termimport.ImportFailure as exc:
        raise _term_error(exc) from exc


@app.post("/api/terms/import")
async def import_terms(file: UploadFile = File(...), project_id: int = Form(...), dry_run: bool = Form(True),
                       mapping: str = Form("{}"), header: bool = Form(True), default_status: str = Form("candidate")):
    """Import a glossary (.xlsx, .csv, .tsv, .tbx) into the project, in its language pair. `dry_run` (the default)
    only reports what would be added, skipped as duplicates and rejected; send the same request with dry_run=false
    to store the new rows. `mapping` is JSON {field: column index (0-based)} for a spreadsheet, whose columns are
    read the project's way; a TBX file needs none, is swapped when written the other way round (`swapped`), and
    its terms in other languages are rejected."""
    data, name = await _import_input(file, project_id)
    try:
        columns = json.loads(mapping or "{}")
        if not isinstance(columns, dict):
            raise ValueError
    except ValueError as exc:
        raise HTTPException(400, "mapping must be a JSON object {field: column index}") from exc
    try:
        with db.session() as conn:
            return termimport.run(conn, data, name, project_id=project_id, mapping=columns, header=header,
                                  default_status=default_status, dry_run=dry_run)
    except termimport.ImportFailure as exc:
        raise _term_error(exc) from exc


# --------------------------------------------------------------------------- check text (termbase hits)
class CheckTextIn(BaseModel):
    text: str = Field(max_length=termhits.MAX_CHECK_CHARS)
    lang: str = ""            # the project's source language (a source segment) or target one (a draft translation)


@app.post("/api/corpora/{corpus_id}/check-text")
def check_text(corpus_id: int, body: CheckTextIn):
    """Mark the termbase hits of the corpus's project in a pasted source segment or draft translation, and flag
    forbidden translations. `lang` is the project's source or target language (default: the corpus's). Returns the
    text per line with character offsets."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if corpus["project_id"] is None:
            raise HTTPException(400, "A base corpus has no termbase: check the text in a project")
        project = _project(conn, corpus["project_id"])
        lang = body.lang or corpus["lang"]
        if lang not in (project["src_lang"], project["tgt_lang"]):
            raise HTTPException(400, f"lang must be {project['src_lang']} or {project['tgt_lang']}")
        if not body.text.strip():
            raise HTTPException(400, "Paste the text to check")
        return termhits.check(conn, corpus["project_id"], lang, body.text)


_UI_MISSING = (
    "<!doctype html><meta charset=utf-8><title>Corpora</title>"
    "<h1>UI not built</h1><p>Run <code>mise run ui:build</code> and reload.</p>"
)


class _StaticApp:
    """Serves the built UI, or a 503 page when it is missing. Other methods than GET/HEAD get a 405 either way, so a
    write to a removed API route (or the GET-only path of one) says so instead of reporting a missing UI.

    STATIC is looked up per request so the check follows the directory's current state.
    """

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD"):
            await Response("Method Not Allowed", status_code=405, headers={"Allow": "GET, HEAD"})(scope, receive, send)
            return
        if scope["type"] == "http" and not os.path.isfile(os.path.join(STATIC, "index.html")):
            await HTMLResponse(_UI_MISSING, status_code=503)(scope, receive, send)
            return
        await StaticFiles(directory=STATIC, html=True)(scope, receive, send)


# --------------------------------------------------------------------------- Trash
@app.get("/api/trash")
def list_trash():
    """Everything that was deleted and can still be restored (projects, corpora, documents, terms) and the
    retention."""
    with db.session() as conn:
        trash.purge_expired(conn)
        return trash.listing(conn)


class TrashItems(BaseModel):
    kind: Literal["project", "corpus", "document", "term"]
    ids: list[int] = Field(max_length=20000)


class TrashSettings(BaseModel):
    retention_days: int = Field(ge=0, le=trash.MAX_DAYS)


@app.put("/api/trash/settings")
def trash_settings(body: TrashSettings):
    """How long deleted items stay in the Trash (days; 0 = until emptied by hand)."""
    with db.session() as conn:
        return {"retention_days": trash.set_retention_days(conn, body.retention_days)}


@app.post("/api/trash/restore")
def restore_from_trash(body: TrashItems):
    try:
        with db.session() as conn:
            return {"restored": trash.restore(conn, body.kind, body.ids)}
    except trash.TrashError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@app.post("/api/trash/delete")
def delete_from_trash(body: TrashItems):
    """Permanently removes the chosen items (they must already be in the Trash). This cannot be undone."""
    try:
        with db.session() as conn:
            gone = trash.corpora_removed_with(conn, body.kind, body.ids)
            removed = trash.delete_forever(conn, body.kind, body.ids)
    except trash.TrashError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    for corpus_id in gone:
        importer.forget_jobs(corpus_id)
    return {"deleted": removed}


@app.delete("/api/trash")
def empty_trash(confirm: bool = False):
    """Permanently removes everything in the Trash; needs `confirm=true`."""
    if not confirm:
        raise HTTPException(400, "Emptying the Trash cannot be undone: pass confirm=true")
    with db.session() as conn:
        gone = trash.corpora_removed_with(conn, None)
        removed = trash.empty(conn)
    for corpus_id in gone:
        importer.forget_jobs(corpus_id)
    return {"deleted": removed}


# --------------------------------------------------------------------------- backup and restore
def _zip_response(path: str, name: str) -> FileResponse:
    return FileResponse(path, media_type="application/zip", filename=name, background=BackgroundTask(os.unlink, path))


@app.get("/api/backup")
def backup_database(include_sqlite: bool = True):
    """The whole database as one zip: portable data.json (+ a consistent SQLite copy with tokens). Trash excluded."""
    with db.session() as conn:
        path = backup.write_zip(conn, None, with_db=include_sqlite)
    return _zip_response(path, f"corpora-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip")


class EncryptedBackupIn(BaseModel):
    passphrase: str = Field(min_length=backupcrypt.MIN_PASSPHRASE, max_length=500)
    include_sqlite: bool = True
    project_id: int | None = None      # one project (no tokens) instead of the whole database


@app.post("/api/backup/encrypted")
def backup_encrypted(body: EncryptedBackupIn):
    """The same zip as GET /api/backup (or one project's export), encrypted with a passphrase (AES-256-GCM, see
    backupcrypt.py). A POST, so the passphrase is never in a URL or a log line. Import it with the same
    passphrase; there is no way to recover a backup whose passphrase is lost."""
    with db.session() as conn:
        if body.project_id is not None:
            _project(conn, body.project_id)
        plain = backup.write_zip(conn, body.project_id, with_db=body.include_sqlite and body.project_id is None)
    fd, path = tempfile.mkstemp(suffix=".enc", prefix="corpora-export-")
    os.close(fd)
    try:
        backupcrypt.encrypt_file(plain, path, body.passphrase)
    except Exception:
        os.unlink(path)
        raise
    finally:
        os.unlink(plain)
    name = f"corpora-{'project' if body.project_id is not None else 'backup'}-{time.strftime('%Y%m%d-%H%M%S')}.zip.enc"
    return FileResponse(path, media_type="application/octet-stream", filename=name,
                        background=BackgroundTask(os.unlink, path))


@app.get("/api/projects/{project_id}/export")
def export_project(project_id: int):
    """One project (its corpora, documents, aligned links and termbase) as a zip, without tokens."""
    with db.session() as conn:
        project = _project(conn, project_id)
        path = backup.write_zip(conn, project_id)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in project["name"])[:40] or "project"
    return _zip_response(path, f"corpora-project-{safe}-{time.strftime('%Y%m%d')}.zip")


@app.post("/api/import")
async def import_backup(file: UploadFile = File(...), dry_run: bool = Form(True), annotate: bool = Form(True),
                        passphrase: str = Form("")):
    """Import an export zip (or its data.json). A dry run (the default) returns the same conflict report
    without writing anything. With `annotate`, the re-annotation job starts for every corpus that received
    documents, which rebuilds tokens and aligned segments.
    An encrypted export (POST /api/backup/encrypted) needs its `passphrase`."""
    data = await file.read(backup.MAX_BACKUP_BYTES + 1)
    try:
        if backupcrypt.is_encrypted(data):
            if not passphrase:
                raise backup.BackupError("This file is encrypted: enter its passphrase", 400)
            try:
                data = await run_in_threadpool(backupcrypt.decrypt_bytes, data, passphrase, backup.MAX_BACKUP_BYTES)
            except backupcrypt.CryptError as exc:
                raise backup.BackupError(str(exc), 400) from exc
        payload = backup.read_backup(data)
        del data
        conn = db.connect()
        try:
            report = backup.import_payload(conn, payload)
            if dry_run:
                conn.rollback()
            else:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except backup.BackupError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    out = report.as_dict(dry_run)
    out["jobs"] = []
    if not dry_run and annotate:
        for corpus_id in report.corpus_ids:
            job = importer.submit(corpus_id, "reannotate", "Annotate imported documents",
                                  importer.reannotate_corpus(corpus_id, True))
            out["jobs"].append({"corpus_id": corpus_id, "job_id": job.id})
    return out


def _static_app() -> _StaticApp:
    return _StaticApp()


app.mount("/", _static_app(), name="static")
