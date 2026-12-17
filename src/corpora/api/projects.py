"""Projects: a client with a source and a target corpus."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import (
    db,
    nlp,
    trash,
)
from .deps import (
    _project,
)

router = APIRouter()


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=5000)
    src_lang: str
    tgt_lang: str


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")      # the language pair is fixed when the project is created
    name: str | None = Field(default=None, min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=5000)



@router.get("/api/projects")
def list_projects():
    """Live projects with their pair and, per side, the corpus, its live documents and words; plus live terms."""
    with db.session() as conn:
        rows = conn.execute(
            """SELECT p.id, p.name, p.notes, p.created, p.src_lang, p.tgt_lang,
                      s.id AS source_corpus_id, t.id AS target_corpus_id,
                      (SELECT COUNT(*) FROM documents d WHERE d.corpus_id=s.id AND d.deleted_at IS NULL) AS source_docs,
                      (SELECT COALESCE(SUM(d.n_tokens),0) FROM documents d
                       WHERE d.corpus_id=s.id AND d.deleted_at IS NULL) AS source_tokens,
                      (SELECT COUNT(*) FROM documents d WHERE d.corpus_id=t.id AND d.deleted_at IS NULL) AS target_docs,
                      (SELECT COALESCE(SUM(d.n_tokens),0) FROM documents d
                       WHERE d.corpus_id=t.id AND d.deleted_at IS NULL) AS target_tokens,
                      (SELECT COUNT(*) FROM terms x WHERE x.project_id=p.id AND x.deleted_at IS NULL) AS terms,
                      (SELECT COUNT(*) FROM terms x WHERE x.project_id=p.id AND x.deleted_at IS NULL
                       AND x.status='approved') AS terms_approved,
                      (SELECT COUNT(*) FROM terms x WHERE x.project_id=p.id AND x.deleted_at IS NULL
                       AND x.status='candidate') AS terms_candidate
               FROM projects p
               LEFT JOIN corpora s ON s.project_id=p.id AND s.role='source'
               LEFT JOIN corpora t ON t.project_id=p.id AND t.role='target'
               WHERE p.deleted_at IS NULL ORDER BY p.name COLLATE NOCASE""").fetchall()
        return [dict(r) for r in rows]


def _check_project_name(conn, name: str, project_id: int = 0) -> None:
    """Project names are unique (case-insensitively), the Trash included: a clash with a trashed project says so."""
    clash = conn.execute("SELECT deleted_at FROM projects WHERE name=? COLLATE NOCASE AND id<>?",
                         (name, project_id)).fetchone()
    if clash and clash["deleted_at"]:
        raise HTTPException(409, f"A project called '{name}' is in the Trash. Restore it or delete it there first.")
    if clash:
        raise HTTPException(409, f"A project called '{name}' already exists")


@router.post("/api/projects", status_code=201)
def create_project(body: ProjectIn):
    """A project and its two sides: a source corpus in `src_lang` and a target corpus in `tgt_lang`."""
    if body.src_lang not in nlp.SUPPORTED or body.tgt_lang not in nlp.SUPPORTED or body.src_lang == body.tgt_lang:
        raise HTTPException(400, "Choose two different installed languages")
    with db.session() as conn:
        name = body.name.strip()
        _check_project_name(conn, name)
        return db.create_project(conn, name, body.notes, body.src_lang, body.tgt_lang)


@router.patch("/api/projects/{project_id}")
def update_project(project_id: int, body: ProjectPatch):
    with db.session() as conn:
        _project(conn, project_id)
        if body.name is not None:
            name = body.name.strip()
            _check_project_name(conn, name, project_id)
            db.rename_project(conn, project_id, name)
        if body.notes is not None:
            conn.execute("UPDATE projects SET notes=? WHERE id=?", (body.notes, project_id))
    return {"ok": True}


@router.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: int):
    """Moves the project, as one unit (its corpora, documents and terms), to the Trash."""
    with db.session() as conn:
        _project(conn, project_id)
        trash.trash_project(conn, project_id)
