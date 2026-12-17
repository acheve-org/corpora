"""One document: its text, blocks and context; editing, bulk changes, deletion and revert."""

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import (
    db,
    docview,
    importer,
    metadata,
    textedit,
    trash,
)
from .deps import (
    _meta,
)

router = APIRouter()


class DocPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    tags: str | list[str] | None = None
    text_type: str | None = None
    doc_date: str | None = None
    author: str | None = None


@router.get("/api/documents/{doc_id}")
def get_document(doc_id: int):
    with db.session() as conn:
        row = conn.execute(f"""SELECT d.* FROM documents d JOIN corpora c ON c.id=d.corpus_id
                               WHERE d.id=? AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                           (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        tags = [r[0] for r in conn.execute("SELECT tag FROM doc_tags WHERE doc_id=? ORDER BY tag", (doc_id,))]
        doc = dict(row)
        doc.pop("fingerprint")      # internal: binary sketch and line hashes, not for the API
        doc.pop("line_hashes")
        doc["can_revert"] = doc.pop("prev_text") is not None
        return {**doc, "tags": tags}


@router.get("/api/documents/{doc_id}/blocks")
def document_blocks(doc_id: int, start: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=docview.MAX_BLOCKS)):
    """A page of the whole document to read: `limit` blocks from block `start` (paragraphs of the original
    text, or aligned segments with their translations), the total number of blocks, and the document's
    metadata. For reading a long document page by page without downloading it all at once."""
    with db.session() as conn:
        try:
            return docview.blocks(conn, doc_id, start, limit)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc


@router.get("/api/documents/{doc_id}/context")
def document_context(doc_id: int, pos: int = Query(ge=0), span: int = Query(1, ge=1, le=200),
                     radius: int = Query(3, ge=0, le=docview.MAX_RADIUS)):
    """The text around the token at `pos`: `radius` sentences (or aligned segments, with their translations)
    on each side, the hit marked by character offsets, and the document's metadata. For 'open the document
    at this hit' without downloading the whole text."""
    with db.session() as conn:
        try:
            return docview.context(conn, doc_id, pos, span, radius)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.patch("/api/documents/{doc_id}")
def update_document(doc_id: int, body: DocPatch):
    """Edit a document's title and metadata (only the fields you send are changed)."""
    sent = body.model_fields_set
    with db.session() as conn:
        row = conn.execute(f"""SELECT d.* FROM documents d JOIN corpora c ON c.id=d.corpus_id
                               WHERE d.id=? AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                           (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        if "title" in sent and body.title:
            conn.execute("UPDATE documents SET title=? WHERE id=?", (body.title.strip(), doc_id))
        meta = _meta(body.tags if "tags" in sent else None,
                     (body.text_type if "text_type" in sent else row["text_type"]) or "",
                     (body.doc_date if "doc_date" in sent else row["doc_date"]) or "",
                     (body.author if "author" in sent else row["author"]) or "")
        conn.execute("UPDATE documents SET text_type=?, doc_date=?, author=? WHERE id=?",
                     (meta["text_type"], meta["doc_date"], meta["author"], doc_id))
        if "tags" in sent:
            metadata.set_tags(conn, doc_id, meta["tags"])
    return {"ok": True}


class DocBulk(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20000)
    add_tags: str | list[str] | None = None
    remove_tags: str | list[str] | None = None
    text_type: str | None = None
    doc_date: str | None = None
    author: str | None = None


class DocIds(BaseModel):
    ids: list[int] = Field(max_length=20000)


@router.patch("/api/documents")
def bulk_update_documents(body: DocBulk):
    """Add/remove tags on, and set the text type, date or author of, the selected documents (only the fields
    you send are changed; all or nothing)."""
    ids = list(dict.fromkeys(body.ids))
    try:
        add = metadata.normalize_tags(body.add_tags)
        remove = metadata.normalize_tags(body.remove_tags)
        clean = metadata.clean_meta(body.text_type or "", body.doc_date or "", body.author or "")
    except metadata.MetadataError as exc:
        raise HTTPException(400, str(exc)) from exc
    fields: dict[str, str] = {k: clean[k] for k in ("text_type", "doc_date", "author") if k in body.model_fields_set}
    with db.session() as conn:
        marks = ",".join("?" * len(ids))
        found = conn.execute(f"""SELECT COUNT(*) FROM documents d JOIN corpora c ON c.id=d.corpus_id
                                 WHERE d.id IN ({marks}) AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                             ids).fetchone()[0]
        if found != len(ids):
            raise HTTPException(404, "Document not found")
        try:
            return {"updated": metadata.bulk_update(conn, ids, add, remove, fields)}
        except metadata.MetadataError as exc:
            raise HTTPException(400, str(exc)) from exc


@router.post("/api/documents/delete")
def bulk_delete_documents(body: DocIds):
    """Moves the selected documents to the Trash; returns how many were moved."""
    with db.session() as conn:
        return {"deleted": trash.trash_documents(conn, list(dict.fromkeys(body.ids)))}


@router.delete("/api/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int):
    """Moves the document to the Trash (its metadata and aligned-partner link are kept for a restore)."""
    with db.session() as conn:
        trash.trash_documents(conn, [doc_id])


class DocText(BaseModel):
    text: str


def _reindex(corpus_id: int, doc_id: int, title: str, change) -> JSONResponse:
    """Runs `change(conn)` (which stores the new text) and the re-index in one transaction, in a job: a failure
    keeps the document as it was."""
    def work(job: importer.Job) -> dict:
        with db.session() as conn:
            change(conn)
            return {"updated": int(importer.reannotate_document(conn, doc_id, job.set_progress))}
    job = importer.submit(corpus_id, "reannotate", title, work)
    return JSONResponse({"job_id": job.id}, status_code=202)


def _checked(doc_id: int, check) -> tuple[int, str, object]:
    """Runs `check(conn)` (the edit without storing it): its result, with the document's corpus and title.
    Refusals are answered at once."""
    with db.session() as conn:
        try:
            result = check(conn)
            row = conn.execute("SELECT corpus_id, title FROM documents WHERE id=?", (doc_id,)).fetchone()
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except importer.ImportRejected as exc:
            raise HTTPException(exc.status, {"message": exc.message, "code": exc.code}) from exc
    return row["corpus_id"], row["title"], result


@router.post("/api/documents/{doc_id}/text")
def edit_document_text(doc_id: int, body: DocText):
    """Replace the document's text (the old one is kept for one revert) and re-index it in a background job:
    202 + {job_id}. Text and index change together: if the re-index fails, nothing changes. The same text answers
    200 + {job_id: null}. Refused like an import: too short or large (400, 413), identical to another document of
    the corpus (409 `duplicate`), and for an aligned document, a different number of lines (400 `line_count`)."""
    corpus_id, title, changed = _checked(doc_id, lambda conn: textedit.set_text(conn, doc_id, body.text, False))
    if not changed:
        return {"job_id": None}
    return _reindex(corpus_id, doc_id, title, lambda conn: textedit.set_text(conn, doc_id, body.text))


@router.post("/api/documents/{doc_id}/revert")
def revert_document_text(doc_id: int):
    """Go back to the text before the last edit (a second revert undoes the revert) and re-index: 202 + {job_id}.
    404 when the document has never been edited."""
    corpus_id, title, _ = _checked(doc_id, lambda conn: textedit.revert(conn, doc_id, False))
    return _reindex(corpus_id, doc_id, title, lambda conn: textedit.revert(conn, doc_id))
