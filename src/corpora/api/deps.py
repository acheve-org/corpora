"""Helpers shared by the API routers: lookups that answer 404, CSV/JSON replies and query-parameter parsing."""
import csv
import io

from fastapi import HTTPException
from fastapi.responses import Response

from .. import analysis, metadata, nlp, termexport, trash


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


# What a download is served as, by its `format` parameter.
_EXPORTS = {"csv": ("text/csv; charset=utf-8", "csv"), "xlsx": (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "tbx": ("application/xml", "tbx"), "tbx2": ("application/xml", "tbx")}
