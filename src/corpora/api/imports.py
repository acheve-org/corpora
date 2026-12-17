"""Bringing text in: previews, cleaning, URLs, uploads and documents added by hand."""
from typing import Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import (
    analysis,
    cleaning,
    db,
    importer,
    ingest,
    metadata,
    nlp,
    parallel,
)
from .deps import (
    _corpus,
    _meta,
    _partner_corpus,
)

router = APIRouter()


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


def _rejected(exc: importer.ImportRejected) -> HTTPException:
    return HTTPException(exc.status, {"message": exc.message, "code": exc.code, **exc.details}
                         if exc.details else exc.message)


@router.post("/api/preview-url")
def preview_url(body: PreviewUrlIn):
    """Fetch and extract a URL without saving, so the user can review and trim it. With `corpus_id`, cleaning
    uses the corpus language and the corpus's other pages of the same site."""
    try:
        return ingest.fetch_url(body.url.strip(), corpus_id=body.corpus_id)
    except ingest.IngestError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:  # network errors
        raise HTTPException(502, f"Could not fetch URL: {exc}") from exc


@router.post("/api/discover-links")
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


@router.post("/api/corpora/{corpus_id}/urls", status_code=202)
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


@router.post("/api/preview-file")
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


@router.post("/api/clean")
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


@router.get("/api/corpora/{corpus_id}/documents")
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


@router.post("/api/corpora/{corpus_id}/documents", status_code=201)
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


@router.post("/api/corpora/{corpus_id}/upload", status_code=202)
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


@router.post("/api/corpora/{corpus_id}/upload-pairs", status_code=202)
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
