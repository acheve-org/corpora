"""Candidate review: the stop list (dropped terms) and the "already in the termbase" lookup.

A candidate is a word or phrase shown in an analysis table (keyness, frequency, n-grams, collocations, the
job report). Two facts are attached to it, per project and language:
  * `in_termbase`: the status of the termbase entry that has it ("" when there is none). On the project's source
    side the entry's source term is looked up, on its target side its translation (a base corpus has no termbase).
    Single words match by lemma (and by form), phrases by their lowercase word forms. Every status counts,
    `candidate` too;
  * `dropped`: it is on the project's stop list (`term_rejections`).
"""
import threading

from .. import nlp
from . import termbase

_lock = threading.Lock()
_cache: dict[tuple, dict] = {}
_CACHE_MAX = 32
# the entry shown when several have the same source term: the most "settled" status first
_RANK = ("approved", "admitted", "forbidden", "superseded", "candidate")


def _scope(corpus) -> tuple[int | None, str]:
    return corpus["project_id"], corpus["lang"]


def norm(term: str) -> str:
    return " ".join(term.lower().split())


def _column(conn, project_id, lang) -> str | None:
    """The term column a text of `lang` is matched against: `src_term` in the project's source language,
    `tgt_term` in its target language, None for a base corpus (no project) or another language."""
    pair = conn.execute("SELECT src_lang, tgt_lang FROM projects WHERE id=?", (project_id,)).fetchone()
    if not pair:
        return None
    return {pair["src_lang"]: "src_term", pair["tgt_lang"]: "tgt_term"}.get(lang)


def _version(conn, project_id, column) -> tuple:
    """Changes whenever an entry of the project is added, removed or edited, so the lemmatised index is rebuilt only
    then. `updated` has second resolution, so each row's status (as its place in `STATUSES`) and text length are
    added in, weighted by the row's id: a status changed twice within a second, or two rows swapping statuses, still
    give another version."""
    rank = "CASE status " + " ".join(f"WHEN '{s}' THEN {i}" for i, s in enumerate(termbase.STATUSES, 1)) + " ELSE 0 END"
    return tuple(conn.execute(
        f"""SELECT COUNT(*), IFNULL(MAX(id), 0), IFNULL(MAX(updated), ''),
                   IFNULL(SUM(id * (1 + length({column}) * 8 + {rank})), 0)
            FROM terms WHERE project_id=? AND deleted_at IS NULL""", (project_id,)).fetchone())


def _build(conn, project_id, lang, column) -> dict[str, str]:
    rows = [{"term": r[0], "status": r[1]} for r in conn.execute(
        f"SELECT {column}, status FROM terms WHERE project_id=? AND deleted_at IS NULL ORDER BY id", (project_id,))]
    rows = [r for r in rows if r["term"].split()]
    if not rows:
        return {}
    spans: list[tuple[int, int]] = []
    toks = list(nlp.annotate("\n".join(" ".join(r["term"].split()) for r in rows), lang, None, spans))
    index: dict[str, str] = {}

    def put(key: str, status: str) -> None:
        old = index.get(key)
        if old is None or _RANK.index(status) < _RANK.index(old):
            index[key] = status

    for r, (a, b) in zip(rows, spans, strict=True):
        part = toks[a:b]
        put(" ".join(t[3] for t in part), r["status"])                   # by form (phrases and words)
        if len(part) == 1:
            put(part[0][4].lower(), r["status"])                          # a single word also by lemma
    return index


def termbase_index(conn, corpus) -> dict[str, str]:
    """Lowercase form or lemma -> best status of the project's entries whose source term (the corpus is the source
    side) or translation (the target side) it is; cached per (project, language, termbase version)."""
    project_id, lang = _scope(corpus)
    column = _column(conn, project_id, lang)
    if column is None:
        return {}
    key = (project_id, lang, _version(conn, project_id, column))
    with _lock:
        hit = _cache.get(key)
    if hit is not None:
        return hit
    index = _build(conn, project_id, lang, column)
    with _lock:
        for k in [k for k in _cache if k[:2] == key[:2]]:        # older versions of this termbase
            del _cache[k]
        if len(_cache) >= _CACHE_MAX:
            _cache.pop(next(iter(_cache)))
        _cache[key] = index
    return index


def rejected(conn, corpus) -> set[str]:
    project_id, lang = _scope(corpus)
    return {r[0] for r in conn.execute(
        "SELECT term FROM term_rejections WHERE project_id=? AND lang=?", (project_id, lang))}


def annotate(conn, corpus, rows: list[dict], field: str = "item") -> list[dict]:
    """Adds `in_termbase` ('' or the entry's status) and `dropped` to each row, in place."""
    index = termbase_index(conn, corpus)
    stop = rejected(conn, corpus)
    for r in rows:
        key = norm(r[field])
        r["in_termbase"] = index.get(key, "")
        r["dropped"] = key in stop
    return rows


def list_rejections(conn, corpus) -> list[dict]:
    project_id, lang = _scope(corpus)
    return [dict(r) for r in conn.execute(
        "SELECT term, created FROM term_rejections WHERE project_id=? AND lang=? ORDER BY term", (project_id, lang))]


def reject(conn, corpus, terms: list[str]) -> int:
    project_id, lang = _scope(corpus)
    n = 0
    for term in {norm(t)[:200] for t in terms if norm(t)}:
        cur = conn.execute(
            "INSERT OR IGNORE INTO term_rejections (project_id, lang, term) VALUES (?,?,?)",
            (project_id, lang, term))
        n += cur.rowcount
    return n


def restore(conn, corpus, terms: list[str]) -> int:
    project_id, lang = _scope(corpus)
    n = 0
    for term in {norm(t) for t in terms}:
        cur = conn.execute(
            "DELETE FROM term_rejections WHERE project_id=? AND lang=? AND term=?", (project_id, lang, term))
        n += cur.rowcount
    return n
