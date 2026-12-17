"""Backup, restore and project export."""
import os
import tempfile
import time

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .. import (
    backup,
    backupcrypt,
    db,
    importer,
)
from .deps import _project

router = APIRouter()


def _zip_response(path: str, name: str) -> FileResponse:
    return FileResponse(path, media_type="application/zip", filename=name, background=BackgroundTask(os.unlink, path))


@router.get("/api/backup")
def backup_database(include_sqlite: bool = True):
    """The whole database as one zip: portable data.json (+ a consistent SQLite copy with tokens). Trash excluded."""
    with db.session() as conn:
        path = backup.write_zip(conn, None, with_db=include_sqlite)
    return _zip_response(path, f"corpora-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip")


class EncryptedBackupIn(BaseModel):
    passphrase: str = Field(min_length=backupcrypt.MIN_PASSPHRASE, max_length=500)
    include_sqlite: bool = True
    project_id: int | None = None      # one project (no tokens) instead of the whole database


@router.post("/api/backup/encrypted")
def backup_encrypted(body: EncryptedBackupIn):
    """The same zip as GET /api/backup (or one project's export), encrypted with a passphrase (AES-256-GCM, see
    backupcrypt.py). A POST, so the passphrase is never in a URL or a log line. Import it with the same
    passphrase; there is no way to recover a backup whose passphrase is lost."""
    with db.session() as conn:
        if body.project_id is not None:
            _project(conn, body.project_id)
        plain = backup.write_zip(conn, body.project_id, with_db=body.include_sqlite and body.project_id is None)
    fd, path = tempfile.mkstemp(suffix=".enc", prefix="corpora-export-")
    os.close(fd)
    try:
        backupcrypt.encrypt_file(plain, path, body.passphrase)
    except Exception:
        os.unlink(path)
        raise
    finally:
        os.unlink(plain)
    name = f"corpora-{'project' if body.project_id is not None else 'backup'}-{time.strftime('%Y%m%d-%H%M%S')}.zip.enc"
    return FileResponse(path, media_type="application/octet-stream", filename=name,
                        background=BackgroundTask(os.unlink, path))


@router.get("/api/projects/{project_id}/export")
def export_project(project_id: int):
    """One project (its corpora, documents, aligned links and termbase) as a zip, without tokens."""
    with db.session() as conn:
        project = _project(conn, project_id)
        path = backup.write_zip(conn, project_id)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in project["name"])[:40] or "project"
    return _zip_response(path, f"corpora-project-{safe}-{time.strftime('%Y%m%d')}.zip")


@router.post("/api/import")
async def import_backup(file: UploadFile = File(...), dry_run: bool = Form(True), annotate: bool = Form(True),
                        passphrase: str = Form("")):
    """Import an export zip (or its data.json). A dry run (the default) returns the same conflict report
    without writing anything. With `annotate`, the re-annotation job starts for every corpus that received
    documents, which rebuilds tokens and aligned segments.
    An encrypted export (POST /api/backup/encrypted) needs its `passphrase`."""
    data = await file.read(backup.MAX_BACKUP_BYTES + 1)
    try:
        if backupcrypt.is_encrypted(data):
            if not passphrase:
                raise backup.BackupError("This file is encrypted: enter its passphrase", 400)
            try:
                data = await run_in_threadpool(backupcrypt.decrypt_bytes, data, passphrase, backup.MAX_BACKUP_BYTES)
            except backupcrypt.CryptError as exc:
                raise backup.BackupError(str(exc), 400) from exc
        payload = backup.read_backup(data)
        del data
        conn = db.connect()
        try:
            report = backup.import_payload(conn, payload)
            if dry_run:
                conn.rollback()
            else:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except backup.BackupError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    out = report.as_dict(dry_run)
    out["jobs"] = []
    if not dry_run and annotate:
        for corpus_id in report.corpus_ids:
            job = importer.submit(corpus_id, "reannotate", "Annotate imported documents",
                                  importer.reannotate_corpus(corpus_id, True))
            out["jobs"].append({"corpus_id": corpus_id, "job_id": job.id})
    return out
