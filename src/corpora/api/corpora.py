"""Status, corpora and base corpora."""

import spacy
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import (
    analysis,
    db,
    nlp,
    trash,
)
from .deps import _corpus

router = APIRouter()


class CorpusPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")      # a corpus never changes project (nor language)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None


@router.get("/api/status")
def status():
    """The spaCy model in use for each language (name, version, size), without loading it."""
    return {"spacy": spacy.__version__, "models": nlp.status()}


_CORPUS_STATS = """SELECT c.*, COUNT(d.id) AS docs, COALESCE(SUM(d.n_tokens),0) AS tokens
                   FROM corpora c LEFT JOIN projects p ON p.id=c.project_id
                   LEFT JOIN documents d ON d.corpus_id=c.id AND d.deleted_at IS NULL
                   WHERE c.is_reference=? AND c.deleted_at IS NULL AND p.deleted_at IS NULL
                   GROUP BY c.id ORDER BY c.id"""


@router.get("/api/corpora")
def list_corpora():
    """Your own corpora. The per-language base corpora are listed by /api/references."""
    with db.session() as conn:
        return [dict(r) for r in conn.execute(_CORPUS_STATS, (0,)).fetchall()]


class ReferenceIn(BaseModel):
    lang: str
    name: str = Field(default="", max_length=120)


@router.get("/api/references")
def list_references():
    """The general (base) corpus of each language, used as reference for keyness and frequency comparison."""
    with db.session() as conn:
        return [dict(r) for r in conn.execute(_CORPUS_STATS, (1,)).fetchall()]


@router.post("/api/references", status_code=201)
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


@router.patch("/api/corpora/{corpus_id}")
def update_corpus(corpus_id: int, body: CorpusPatch):
    """Rename a corpus or change its description."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        if body.name is not None:
            conn.execute("UPDATE corpora SET name=? WHERE id=?", (body.name.strip(), corpus_id))
        if body.description is not None:
            conn.execute("UPDATE corpora SET description=? WHERE id=?", (body.description, corpus_id))
    return {"ok": True}


@router.delete("/api/corpora/{corpus_id}", status_code=204)
def delete_corpus(corpus_id: int):
    """Moves a base corpus (with its documents) to the Trash; a project's side goes only with its project (409)."""
    try:
        with db.session() as conn:
            _corpus(conn, corpus_id)
            trash.trash_corpus(conn, corpus_id)
    except trash.TrashError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
