"""The Translations bench: a project's termbase concepts as a worklist, most frequent in the Source corpus first.

A concept is the rows of the project's termbase sharing `concept_id`; it is *settled* once one of its translations is
`approved`. Its frequency is that of its first source term in the project's Source corpus (see `source_hits`).
"""
import sqlite3
from collections import defaultdict
from typing import Literal

from . import analysis, trash


def _source_corpus(conn: sqlite3.Connection, project: sqlite3.Row) -> int | None:
    row = conn.execute(f"SELECT id FROM corpora c WHERE c.project_id=? AND c.role='source' AND {trash.live_corpus()}",
                       (project["id"],)).fetchone()
    return row[0] if row else None


def source_hits(conn: sqlite3.Connection, project: sqlite3.Row, term: str) -> tuple[int, int]:
    """(hits, distinct documents) of `term` in the project's Source corpus, matched on lemmas: a single word by its
    lemma, a multi-word term as a phrase whose words are each compared with the lemmas of consecutive tokens (as
    `analysis.search` reads a query), so it is found when written in its dictionary form (*casa rural* finds
    *casas rurales*). A term `analysis.search` cannot read as a plain query (more than 6 words, a misplaced `*`)
    counts as not found."""
    corpus = _source_corpus(conn, project)
    if corpus is None or not term.strip():
        return 0, 0
    try:
        hits, _, _ = analysis.search(conn, corpus, term, unit="lemma")
    except ValueError:
        return 0, 0
    return len(hits), len({h["doc_id"] for h in hits})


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
