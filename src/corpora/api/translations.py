"""A project's translation work: concepts, candidates, status, compare and restore."""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from .. import (
    db,
    translations,
)
from .deps import (
    _project,
)

router = APIRouter()


@router.get("/api/projects/{project_id}/translations")
def translations_worklist(project_id: int, filter: Literal["open", "all"] = "open"):
    """The termbase worklist: the project's concepts ("open": the unsettled ones), most frequent in the
    Source corpus first, with how many are settled."""
    with db.session() as conn:
        return translations.worklist(conn, _project(conn, project_id), filter)


@router.get("/api/projects/{project_id}/translations/progress")
def translations_progress(project_id: int):
    """How many of the project's concepts are settled, of all (the worklist's totals, without its search)."""
    with db.session() as conn:
        return translations.progress(conn, _project(conn, project_id))


@router.get("/api/projects/{project_id}/translations/entries")
def translations_entries(project_id: int):
    """Every concept of the project, unordered, without the worklist's search of the Source corpus."""
    with db.session() as conn:
        return translations.entries(conn, _project(conn, project_id))


class CompareIn(BaseModel):
    candidates: list[Annotated[str, StringConstraints(max_length=200, pattern=r"\S")]] = Field(min_length=1,
                                                                                                max_length=10)


@router.post("/api/projects/{project_id}/compare")
def translations_compare(project_id: int, body: CompareIn):
    """The candidate translations measured in the project's Target corpus: hits, documents, share and domain."""
    with db.session() as conn:
        return {"rows": translations.compare(conn, _project(conn, project_id), body.candidates)}


@contextmanager
def _bench() -> Iterator[sqlite3.Connection]:
    """A session for the concept routes, its refusals answered with their status (and, when they have one, their
    code: `{"message", "code"}`)."""
    try:
        with db.session() as conn:
            yield conn
    except translations.TranslationError as exc:
        raise HTTPException(exc.status, {"message": str(exc), "code": exc.code} if exc.code else str(exc)) from exc


@router.get("/api/projects/{project_id}/translations/{concept_id}")
def translations_entry(project_id: int, concept_id: int):
    """One concept: its header (source terms, source frequency, an example) and its candidates."""
    with _bench() as conn:
        project = _project(conn, project_id)
        return {"entry": translations.entry(conn, project, concept_id),
                "candidates": translations.candidates(conn, project, concept_id)}


@router.get("/api/projects/{project_id}/translations/{concept_id}/source-queries")
def translations_source_queries(project_id: int, concept_id: int):
    """The queries that count one concept's source terms, to ask the concordance for their lines."""
    with _bench() as conn:
        return {"queries": translations.source_queries(conn, _project(conn, project_id), concept_id)}


class CandidateIn(BaseModel):
    candidate: str = Field(max_length=1000)


@router.post("/api/projects/{project_id}/translations/{concept_id}/candidates", status_code=201)
def translations_add_candidate(project_id: int, concept_id: int, body: CandidateIn):
    """Adds a candidate translation to the entry (saved at once); see `translations.add_candidate`."""
    with _bench() as conn:
        return translations.add_candidate(conn, _project(conn, project_id), concept_id, body.candidate)


@router.delete("/api/projects/{project_id}/translations/{concept_id}/candidates/{term_id}", status_code=204)
def translations_remove_candidate(project_id: int, concept_id: int, term_id: int):
    """Removes a candidate (to the Trash; the entry's last one is emptied instead)."""
    with _bench() as conn:
        translations.remove_candidate(conn, _project(conn, project_id), concept_id, term_id)


class StatusIn(BaseModel):
    status: str


@router.patch("/api/projects/{project_id}/translations/{concept_id}/candidates/{term_id}")
def translations_set_status(project_id: int, concept_id: int, term_id: int, body: StatusIn):
    """Sets the status of a candidate (saved at once, with its evidence); see `translations.set_status`."""
    with _bench() as conn:
        project = _project(conn, project_id)
        return {"candidates": translations.set_status(conn, project, concept_id, term_id, body.status)}


ConceptNumber = Annotated[int, Field(ge=1, le=2**53)]


class JoinIn(BaseModel):
    concept_ids: list[ConceptNumber] = Field(max_length=1000)


@router.post("/api/projects/{project_id}/translations/{concept_id}/join")
def translations_join(project_id: int, concept_id: int, body: JoinIn):
    """Joins other entries into this one as synonyms; see `translations.join`."""
    with _bench() as conn:
        return translations.join(conn, _project(conn, project_id), concept_id, body.concept_ids)


class SourceTermIn(BaseModel):
    src_term: str = Field(max_length=1000)


@router.post("/api/projects/{project_id}/translations/{concept_id}/synonyms")
def translations_add_synonym(project_id: int, concept_id: int, body: SourceTermIn):
    """Adds a source term to the entry, joining the entries that already have it; see `translations.add_synonym`."""
    with _bench() as conn:
        return translations.add_synonym(conn, _project(conn, project_id), concept_id, body.src_term)


@router.post("/api/projects/{project_id}/translations/{concept_id}/separate")
def translations_separate(project_id: int, concept_id: int, body: SourceTermIn):
    """Takes a source term and its translations out of the entry, into a new one (`concept_id` in the answer)."""
    with _bench() as conn:
        return {"concept_id": translations.separate(conn, _project(conn, project_id), concept_id, body.src_term)}


class RestoreRow(BaseModel):
    id: int = Field(ge=1, le=2**53)
    concept_id: ConceptNumber
    status: str
    joined_status: str


class RestoreIn(BaseModel):
    rows: list[RestoreRow] = Field(max_length=10000)


@router.post("/api/projects/{project_id}/translations/restore", status_code=204)
def translations_restore(project_id: int, body: RestoreIn):
    """Undoes a join; see `translations.restore`."""
    with _bench() as conn:
        translations.restore(conn, _project(conn, project_id), [r.model_dump() for r in body.rows])
