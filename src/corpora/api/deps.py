"""Helpers shared by the API routers: lookups that answer 404, CSV/JSON replies and query-parameter parsing."""
import csv
import io

from fastapi import HTTPException
from fastapi.responses import Response

from .. import analysis, db, metadata, nlp, trash
from ..terms import termexport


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
