"""FastAPI application: JSON API + static single-page UI."""
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import (
    align,
    analysis,
    auth,
    cleaning,
    db,
    dedup,
    docview,
    importer,
    ingest,
    jobreports,
    logsetup,
    metadata,
    nlp,
    parallel,
    related,
    segmentlookup,
    textedit,
    tmxexport,
    trash,
    validation,
)
from .api import analysis as analysis_api
from .api import backup as backup_api
from .api import corpora as corpora_api
from .api import languages as languages_api
from .api import projects as projects_api
from .api import session as session_api
from .api import terms as terms_api
from .api import translations as translations_api
from .api import trash as trash_api
from .api.deps import (
    _EXPORTS,
    ScopeQuery,
    _corpus,
    _meta,
    _pos_list,
    _project,
    _project_sides,
    _reply,
    _run,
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


# CORPORA_STATIC_DIR serves a UI build from elsewhere (end-to-end tests); the default is the packaged one.
STATIC = os.environ.get("CORPORA_STATIC_DIR") or os.path.join(os.path.dirname(__file__), "static")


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
                force_language=force_language, progress=lambda f: job.set_progress(0.3 + 0.7 * f),
                source_pasted=source_doc_id is None)
        # what the labels stand for, so the screen can word them in its own language
        job.payload.update({"source_words": source_words, "translation_pasted": data is None})
        job.meta = {"source": name, "params": {"kind": "validation", "force_language": force_language,
                                               "source_words": source_words, "translation_pasted": data is None}}
        return {"summary": job.payload["summary"], "warnings": parsed["warnings"]}
    job = importer.submit(source_id, "validation", name, work)
    return {"job_id": job.id}


def _report_reply(payload: dict, section: str, fmt: str, title: str):
    """Shared by a finished job and a saved report: the whole report as JSON, or as one workbook (`format=xlsx`).
    A validation report has no sections to download on their own."""
    if section:
        raise HTTPException(400, "A validation report has no sections to download")
    if fmt == "xlsx":
        media, ext = _EXPORTS["xlsx"]
        return Response(jobreports.to_xlsx(payload, title), media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="validation-report.{ext}"'})
    return dict(payload)


@app.get("/api/jobs/{job_id}/result")
def job_result(job_id: int, section: str = "", format: str = "json"):
    """The report of a validation job; `format=xlsx` downloads it as one workbook."""
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or job.payload is None:
        raise HTTPException(409, "The job has no result (yet)")
    return _report_reply(job.payload, section, format, job.label)


class ReportSave(BaseModel):
    title: str = Field(default="", max_length=200)


@app.post("/api/jobs/{job_id}/save")
def save_report(job_id: int, body: ReportSave):
    """Keep the findings of a finished validation (never its texts) so they can be reopened after a restart.
    Saving twice returns the same report."""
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
            conn, job.corpus_id, job.payload, title, source, meta.get("params", {}))
    return {"id": job.report_id, "saved_before": False}


def _stored_report(conn, report_id: int):
    row = jobreports.get(conn, report_id)
    if not row:
        raise HTTPException(404, "Report not found")
    return row


@app.get("/api/corpora/{corpus_id}/reports")
def list_reports(corpus_id: int, kind: Literal["validation"] = "validation"):
    """The saved validation reports of this corpus, newest first (`kind` is accepted for older callers)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return jobreports.listing(conn, corpus_id)


@app.get("/api/reports/{report_id}/result")
def report_result(report_id: int, section: str = "", format: str = "json"):
    """A saved report, as GET /api/jobs/{id}/result gives it, plus `title`, `source`, `created` and `has_text`."""
    with db.session() as conn:
        row = _stored_report(conn, report_id)
    payload = json.loads(row["payload"])
    res = _report_reply(payload, section, format, row["title"])
    if isinstance(res, dict):
        res.update({"report_id": row["id"], "title": row["title"], "source": row["source"],
                    "created": row["created"], "has_text": row["text"] is not None,
                    "params": json.loads(row["params"])})
        res.update({"highlights": [], "text_kept": False})            # a validation report never keeps the text
    return res


@app.delete("/api/reports/{report_id}", status_code=204)
def delete_report(report_id: int):
    """Delete a saved report for good."""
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


def _static_app() -> _StaticApp:
    return _StaticApp()


# The routers answer before the static UI, which takes whatever is left.
for _router in (session_api, projects_api, translations_api, languages_api, corpora_api, analysis_api, terms_api,
                trash_api, backup_api):
    app.include_router(_router.router)
app.mount("/", _static_app(), name="static")
