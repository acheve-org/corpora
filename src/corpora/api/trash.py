"""The Trash: deleted projects, corpora, documents and terms."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import (
    db,
    importer,
    trash,
)

router = APIRouter()


@router.get("/api/trash")
def list_trash():
    """Everything that was deleted and can still be restored (projects, corpora, documents, terms) and the
    retention."""
    with db.session() as conn:
        trash.purge_expired(conn)
        return trash.listing(conn)


class TrashItems(BaseModel):
    kind: Literal["project", "corpus", "document", "term"]
    ids: list[int] = Field(max_length=20000)


class TrashSettings(BaseModel):
    retention_days: int = Field(ge=0, le=trash.MAX_DAYS)


@router.put("/api/trash/settings")
def trash_settings(body: TrashSettings):
    """How long deleted items stay in the Trash (days; 0 = until emptied by hand)."""
    with db.session() as conn:
        return {"retention_days": trash.set_retention_days(conn, body.retention_days)}


@router.post("/api/trash/restore")
def restore_from_trash(body: TrashItems):
    try:
        with db.session() as conn:
            return {"restored": trash.restore(conn, body.kind, body.ids)}
    except trash.TrashError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/api/trash/delete")
def delete_from_trash(body: TrashItems):
    """Permanently removes the chosen items (they must already be in the Trash). This cannot be undone."""
    try:
        with db.session() as conn:
            gone = trash.corpora_removed_with(conn, body.kind, body.ids)
            removed = trash.delete_forever(conn, body.kind, body.ids)
    except trash.TrashError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    for corpus_id in gone:
        importer.forget_jobs(corpus_id)
    return {"deleted": removed}


@router.delete("/api/trash")
def empty_trash(confirm: bool = False):
    """Permanently removes everything in the Trash; needs `confirm=true`."""
    if not confirm:
        raise HTTPException(400, "Emptying the Trash cannot be undone: pass confirm=true")
    with db.session() as conn:
        gone = trash.corpora_removed_with(conn, None)
        removed = trash.empty(conn)
    for corpus_id in gone:
        importer.forget_jobs(corpus_id)
    return {"deleted": removed}
