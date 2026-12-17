"""Corpus analyses: facets, frequency, concordance, collocations, n-grams, keyness and examples."""

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import (
    analysis,
    candidates,
    db,
    termhits,
)
from .deps import (
    ScopeQuery,
    _base_corpus_id,
    _corpus,
    _pos_list,
    _reply,
    _run,
)

router = APIRouter()


@router.get("/api/corpora/{corpus_id}/facets")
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


@router.get("/api/corpora/{corpus_id}/scope")
def scope_info(corpus_id: int, sq: ScopeQuery = Depends()):
    """How many documents and words a filter selects (the size every analysis will then use)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        scope = sq.scope(corpus_id)
        return {"filtered": scope.filtered, "docs": analysis.n_docs(conn, scope),
                "words": analysis.corpus_size(conn, scope),
                "total_docs": analysis.n_docs(conn, corpus_id), "total_words": analysis.corpus_size(conn, corpus_id)}


@router.get("/api/corpora/{corpus_id}/frequency")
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


@router.get("/api/query/explain")
def explain_query(q: str, unit: str = "lemma", case_sensitive: bool = False, advanced: bool = False,
                  accent_insensitive: bool = False):
    """The query in words, or `ok: false` with the message and the 1-based `position` of the mistake."""
    try:
        return {"ok": True, "parsed": analysis.explain(q, unit, case_sensitive, advanced, accent_insensitive)}
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "position": getattr(exc, "position", None)}


@router.get("/api/corpora/{corpus_id}/concordance")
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


@router.get("/api/corpora/{corpus_id}/dispersion")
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


@router.get("/api/corpora/{corpus_id}/collocations")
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


@router.get("/api/corpora/{corpus_id}/ngrams")
def ngrams(corpus_id: int, n: int = 3, unit: str = "form", min_freq: int = 2, min_docs: int = 1,
           edge_stop: bool = False, limit: int = Query(300, le=3000), format: str = "json",
           sq: ScopeQuery = Depends()):
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        rows = _run(analysis.ngrams, conn, sq.scope(corpus_id), n, unit, min_freq, min_docs, edge_stop, limit)
        if format != "csv":
            candidates.annotate(conn, corpus, rows)
    return _reply(rows, format, "ngrams")


@router.get("/api/corpora/{corpus_id}/keyness")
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


@router.get("/api/corpora/{corpus_id}/examples")
def examples(corpus_id: int, q: str, unit: str = "lemma", limit: int = Query(5, ge=1, le=20),
             sq: ScopeQuery = Depends()):
    """Whole sentences containing a word or phrase: candidates for a term's example sentence."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return _run(analysis.examples, conn, sq.scope(corpus_id), q, unit, limit)
