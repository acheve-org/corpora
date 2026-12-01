"""Editing the stored text of a document. The text before the last edit is kept in `prev_text`, so one revert can
undo it. Storing a text does not re-index it: the caller runs `importer.reannotate_document` afterwards, in the
same transaction, so a failed re-index stores nothing. With `write=False` the functions only check (for answering
a refusal at once, before the job runs)."""
import hashlib

from . import dedup, importer, ingest, trash


def _live(conn, doc_id: int):
    row = conn.execute(f"""SELECT d.id, d.corpus_id, d.text, d.prev_text, d.segmented FROM documents d
                           JOIN corpora c ON c.id=d.corpus_id
                           WHERE d.id=? AND d.deleted_at IS NULL AND {trash.live_corpus('c')}""",
                       (doc_id,)).fetchone()
    if not row:
        raise LookupError("Document not found")
    return row


def _store(conn, row, text: str, prev: str, write: bool) -> None:
    """Checks `text` for document `row` and (with `write`) stores it, with `prev` as the text to revert to."""
    if len(text) < importer.MIN_CHARS:
        raise importer.ImportRejected(400, "Text is too short", "too_short")
    if len(text) > ingest.MAX_TEXT_CHARS:
        raise importer.ImportRejected(413, f"Text is larger than {ingest.MAX_TEXT_CHARS // 1024 // 1024} MB",
                                      "too_large")
    if row["segmented"] and len(text.split("\n")) != len(row["text"].split("\n")):
        raise importer.ImportRejected(400, "An aligned document must keep one line per segment: edit within "
                                           "the lines, don't add or remove any", "line_count")
    digest = hashlib.sha256(" ".join(text.split()).lower().encode()).hexdigest()
    twin = conn.execute("SELECT deleted_at FROM documents WHERE corpus_id=? AND text_hash=? AND id<>?",
                        (row["corpus_id"], digest, row["id"])).fetchone()
    if twin:
        raise importer.ImportRejected(409, "An identical document is already in this corpus"
                                      + (" (in the Trash)" if twin["deleted_at"] else ""), "duplicate")
    if not write:
        return
    if row["segmented"]:
        # an edited segment of an imported TMX loses its inline markup: the export would give back the old text
        old = row["text"].split("\n")
        conn.executemany("DELETE FROM segment_markup WHERE doc_id=? AND seg=?",
                         [(row["id"], i) for i, line in enumerate(text.split("\n")) if line != old[i]])
    conn.execute("UPDATE documents SET text=?, prev_text=?, text_hash=?, fingerprint=? WHERE id=?",
                 (text, prev, digest, dedup.sketch(text), row["id"]))


def set_text(conn, doc_id: int, text: str, write: bool = True) -> bool:
    """Stores a new text for the document; False when it is the same text (nothing stored)."""
    row = _live(conn, doc_id)
    text = ingest.normalize_text(text)
    if text == row["text"]:
        return False
    _store(conn, row, text, row["text"], write)
    return True


def revert(conn, doc_id: int, write: bool = True) -> None:
    """Swaps the text with the one before the last edit (a second revert swaps them back)."""
    row = _live(conn, doc_id)
    if row["prev_text"] is None:
        raise LookupError("Nothing to revert")
    _store(conn, row, row["prev_text"], row["text"], write)
