"""The Translations bench: a project's termbase concepts as a worklist, most frequent in the Source corpus first,
and its candidate translations compared in the Target corpus.

A concept is the rows of the project's termbase sharing `concept_id`; it is *settled* once one of its translations is
`approved`. Its frequency is that of its first source term in the project's Source corpus (see `source_hits`).
"""
import sqlite3
from collections import defaultdict
from typing import Literal

from . import analysis, nlp, trash


def _side(conn: sqlite3.Connection, project: sqlite3.Row, role: Literal["source", "target"]) -> int | None:
    row = conn.execute(f"SELECT id FROM corpora c WHERE c.project_id=? AND c.role=? AND {trash.live_corpus()}",
                       (project["id"], role)).fetchone()
    return row[0] if row else None


def _words(text: str, lang: str) -> list[tuple]:
    """The word tokens of `text` (`nlp.annotate` tuples), punctuation and symbols dropped. The text is lower-cased
    first: a lemmatiser reads a capitalised word as a name and leaves it as it is."""
    return [t for t in nlp.annotate(text.lower(), lang) if t[6]]


def base_form(text: str, lang: str) -> str:
    """The lemmas of the words of `text`, lower-case, space-joined: *Moschettoni* -> *moschettone*."""
    return " ".join(t[4] for t in _words(text, lang))


def _search(conn: sqlite3.Connection, corpus: int, query: str) -> list[dict]:
    """Hits of `query` in `corpus` matched on lemmas, a multi-word query as a phrase whose words are each compared
    with the lemmas of consecutive tokens (as `analysis.search` reads a query). A query it cannot read (empty, more
    than 6 words) finds nothing."""
    if not query:
        return []
    try:
        hits, _, _ = analysis.search(conn, corpus, query, unit="lemma")
    except ValueError:
        return []
    return hits


def _hits(conn: sqlite3.Connection, corpus: int, words: list[tuple]) -> tuple[str, list[dict]]:
    """(query used, hits) of `words` (see `_words`) in `corpus`, counting inflected forms. The words as written are
    searched against the lemmas first (*hamaca* finds *hamacas*); only when that finds nothing is the base form
    searched (*hamacas* -> *hamaca*). A word alone may lemmatise as another word (*porta* alone reads as the verb
    *portare*), so the base form is a fallback, never added to what the written words find. Only words are
    searched, so a `*` is never a wildcard."""
    written = " ".join(t[3] for t in words)
    hits = _search(conn, corpus, written)
    if hits:
        return written, hits
    base = " ".join(t[4] for t in words)
    if base == written:
        return written, hits
    return base, _search(conn, corpus, base)


def source_hits(conn: sqlite3.Connection, project: sqlite3.Row, term: str) -> tuple[int, int]:
    """(hits, distinct documents) of `term` in the project's Source corpus, counting inflected forms (see `_hits`):
    *casa rural* and *casas rurales* both find *casas rurales*."""
    corpus = _side(conn, project, "source")
    if corpus is None:
        return 0, 0
    _, hits = _hits(conn, corpus, _words(term, project["src_lang"]))
    return len(hits), len({h["doc_id"] for h in hits})


Domain = Literal["domain", "general", "not found", "no base corpus"]


def compare(conn: sqlite3.Connection, project: sqlite3.Row, candidates: list[str]) -> list[dict]:
    """One row per candidate translation, in order, measured in the project's whole Target corpus (counting
    inflected forms, see `_hits`); `base_form` is the query that was counted, and the same query is counted in the
    base corpus. `share` is its part of all the candidates' hits; `domain` says whether it is significantly more
    frequent there than in the target language's base corpus (log-likelihood keyness)."""
    lang = project["tgt_lang"]
    corpus = _side(conn, project, "target")
    size = analysis.corpus_size(conn, corpus) if corpus else 0
    total_docs = analysis.n_docs(conn, corpus) if corpus else 0
    ref = analysis.reference_corpus(conn, lang)
    ref_size = analysis.corpus_size(conn, ref["id"]) if ref else 0
    rows: list[dict] = []
    for candidate in candidates:
        query, hits = _hits(conn, corpus, _words(candidate, lang)) if corpus else (base_form(candidate, lang), [])
        domain: Domain
        if not hits:
            domain = "not found"
        elif not ref_size:
            domain = "no base corpus"
        else:
            ref_hits = len(_search(conn, ref["id"], query))     # the query counted in the Target corpus
            ll = analysis.keyness_ll(len(hits), ref_hits, size, ref_size)
            domain = "domain" if ll >= 3.84 and len(hits) / size > ref_hits / ref_size else "general"
        rows.append({"candidate": candidate, "base_form": query, "hits": len(hits),
                     "per_million": round(len(hits) * 1e6 / size, 1) if size else 0.0,
                     "docs": len({h["doc_id"] for h in hits}), "total_docs": total_docs, "domain": domain})
    total = sum(r["hits"] for r in rows)
    for r in rows:
        r["share"] = round(r["hits"] / total, 4) if total else 0.0
    return rows


def worklist(conn: sqlite3.Connection, project: sqlite3.Row, filter: Literal["open", "all"]) -> dict:
    """The project's concepts: `settled` and `total` count them all; `items` are those `filter` keeps ("open": the
    unsettled ones), by source hits, most first, then by source term (any case)."""
    rows = conn.execute("""SELECT concept_id, src_term, tgt_term, status, pos, src_gender FROM terms
                           WHERE project_id=? AND deleted_at IS NULL AND concept_id IS NOT NULL
                           ORDER BY id""", (project["id"],)).fetchall()
    concepts: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for r in rows:
        concepts[r["concept_id"]].append(r)
    items = []
    for concept_id, members in concepts.items():
        first = members[0]
        seen, synonyms = {first["src_term"].lower()}, []
        for r in members:                                   # other source terms, each once (any case)
            if r["src_term"].lower() not in seen:
                seen.add(r["src_term"].lower())
                synonyms.append(r["src_term"])
        candidates = {r["tgt_term"].lower() for r in members if r["tgt_term"]}
        items.append({"concept_id": concept_id, "src_term": first["src_term"], "synonyms": synonyms,
                      "pos": first["pos"], "src_gender": first["src_gender"],
                      "candidates": len(candidates),
                      "settled": any(r["status"] == "approved" for r in members)})
    settled = sum(i["settled"] for i in items)
    shown = [i for i in items if filter == "all" or not i["settled"]]
    for item in shown:
        item["source_hits"], item["source_docs"] = source_hits(conn, project, item["src_term"])
    shown.sort(key=lambda i: (-i["source_hits"], i["src_term"].lower()))
    return {"settled": settled, "total": len(items), "items": shown}
