"""Parallel corpora: segment lookup, related terms, alignment, TMX export, bilingual views and near-duplicates."""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import (
    align,
    analysis,
    db,
    dedup,
    importer,
    ingest,
    nlp,
    parallel,
    related,
    segmentlookup,
    tmxexport,
)
from .deps import (
    ScopeQuery,
    _corpus,
    _meta,
    _partner_corpus,
    _pos_list,
    _reply,
    _run,
    _target_lang,
)

router = APIRouter()


class LookupIn(BaseModel):
    text: str = Field(max_length=segmentlookup.MAX_QUERY_CHARS * 2)
    min_percent: int = Field(default=50, ge=10, le=100)
    limit: int = Field(default=10, ge=1, le=50)


@router.post("/api/corpora/{corpus_id}/segment-lookup")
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


@router.get("/api/corpora/{corpus_id}/related")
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


@router.get("/api/corpora/{corpus_id}/aligned-partners")
def aligned_partners(corpus_id: int, sq: ScopeQuery = Depends()):
    """The corpora that hold translations of this corpus's aligned documents (what a TMX export can pair it with)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return tmxexport.partners(conn, corpus_id, sq.scope(corpus_id))


@router.get("/api/corpora/{corpus_id}/export-tmx")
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


@router.post("/api/corpora/{corpus_id}/align/propose")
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


@router.post("/api/corpora/{corpus_id}/align/confirm", status_code=202)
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


@router.get("/api/corpora/{corpus_id}/parallel")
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


@router.get("/api/corpora/{corpus_id}/bilingual")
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


@router.get("/api/corpora/{corpus_id}/equivalents")
def equivalents(corpus_id: int, q: str, unit: str = "lemma", min_freq: int = 2, exclude_stop: bool = True,
                pos: str | None = None, limit: int = Query(100, le=1000), format: str = "json",
                sq: ScopeQuery = Depends()):
    """Candidate translations of a word or phrase, from the aligned segments of its occurrences."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        res = _run(parallel.equivalents, conn, sq.scope(corpus_id), q, unit, min_freq, exclude_stop,
                   _pos_list(pos), limit)
    return _reply(res["rows"], format, "equivalents") if format == "csv" else res


@router.get("/api/corpora/{corpus_id}/near-duplicates")
def near_duplicates(corpus_id: int, threshold: float = Query(dedup.THRESHOLD, ge=0.5, le=1.0)):
    """Pairs of documents of this corpus whose wording overlaps at least `threshold` (0.5 to 1). Documents
    imported before fingerprints existed are fingerprinted on the first call."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return dedup.report(conn, corpus_id, threshold)
