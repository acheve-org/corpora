"""Background jobs, translation validation, saved reports and re-annotation."""
import json
import time
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import (
    db,
    importer,
    ingest,
    jobreports,
    trash,
    validation,
)
from .deps import (
    _EXPORTS,
    _corpus,
    _project,
    _project_sides,
)

router = APIRouter()


@router.get("/api/corpora/{corpus_id}/jobs")
def list_jobs(corpus_id: int):
    return importer.jobs_for(corpus_id)


@router.get("/api/jobs/{job_id}")
def get_job(job_id: int):
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return asdict(job)


class ResolveIn(BaseModel):
    action: Literal["import", "replace", "skip"]


@router.post("/api/jobs/{job_id}/resolve", status_code=202)
def resolve_job(job_id: int, body: ResolveIn):
    """Decide a held import (a job that failed with code `near_duplicate`): import it anyway, replace the
    older document, or skip it. Import and replace queue a new job and answer `{job_id}`."""
    job = importer.resolve_near_duplicate(job_id, body.action)
    if not job:
        raise HTTPException(404, "Nothing is waiting for a decision on this job (the server may have restarted)")
    return {"job_id": job.id}


@router.post("/api/projects/{project_id}/validate", status_code=202)
async def validate_translation(project_id: int, source_doc_id: int | None = Form(None), source_text: str = Form(""),
                               file: UploadFile | None = File(None), text: str = Form(""),
                               force_language: bool = Form(False)):
    """Validate a translation against its source: a live document of the project's Source side (`source_doc_id`)
    or a pasted passage (`source_text`), and the translation as an uploaded file or `text`. Runs as a job on the
    Source corpus; fetch the report from GET /api/jobs/{id}/result. Nothing is stored unless the report is saved,
    and then only its findings (never the texts)."""
    with db.session() as conn:
        project = _project(conn, project_id)
        source_id, _ = _project_sides(conn, project_id)
        if (source_doc_id is None) == (not source_text.strip()):
            raise HTTPException(400, "Choose a source document or paste a source passage (one of them)")
        uploaded = file is not None and bool(file.filename)
        if uploaded == bool(text.strip()):
            raise HTTPException(400, "Upload the translation or paste it (one of them)")
        if source_doc_id is not None:
            row = conn.execute("SELECT title, text FROM documents WHERE id=? AND corpus_id=? AND deleted_at IS NULL",
                               (source_doc_id, source_id)).fetchone()
            if not row:
                raise HTTPException(404, "Document not found on the project's source side")
            source, source_label, source_words = row["text"], row["title"], None
        else:
            source_words = len(source_text.split())
            source, source_label = source_text, f"pasted passage, {source_words} words"
    data: bytes | None = None
    if file is not None and file.filename:
        data = await file.read(ingest.MAX_UPLOAD_BYTES + 1)
        if len(data) > ingest.MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"File is larger than {ingest.MAX_UPLOAD_BYTES // 1024 // 1024} MB")
        name = file.filename
    else:
        name = "pasted text"
    tgt_lang = project["tgt_lang"]

    def work(job):
        parsed = ingest.read_file(name, data, tgt_lang, progress=lambda f: job.set_progress(f * 0.3), clean=False) \
            if data is not None else {"text": text, "warnings": []}
        with db.session() as conn:
            job.payload = validation.validate(
                conn, project, source, parsed["text"], source_label=source_label, translation_label=name,
                force_language=force_language, progress=lambda f: job.set_progress(0.3 + 0.7 * f),
                source_pasted=source_doc_id is None)
        # what the labels stand for, so the screen can word them in its own language
        job.payload.update({"source_words": source_words, "translation_pasted": data is None})
        job.meta = {"source": name, "params": {"kind": "validation", "force_language": force_language,
                                               "source_words": source_words, "translation_pasted": data is None}}
        return {"summary": job.payload["summary"], "warnings": parsed["warnings"]}
    job = importer.submit(source_id, "validation", name, work)
    return {"job_id": job.id}


def _report_reply(payload: dict, section: str, fmt: str, title: str):
    """Shared by a finished job and a saved report: the whole report as JSON, or as one workbook (`format=xlsx`).
    A validation report has no sections to download on their own."""
    if section:
        raise HTTPException(400, "A validation report has no sections to download")
    if fmt == "xlsx":
        media, ext = _EXPORTS["xlsx"]
        return Response(jobreports.to_xlsx(payload, title), media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="validation-report.{ext}"'})
    return dict(payload)


@router.get("/api/jobs/{job_id}/result")
def job_result(job_id: int, section: str = "", format: str = "json"):
    """The report of a validation job; `format=xlsx` downloads it as one workbook."""
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or job.payload is None:
        raise HTTPException(409, "The job has no result (yet)")
    return _report_reply(job.payload, section, format, job.label)


class ReportSave(BaseModel):
    title: str = Field(default="", max_length=200)


@router.post("/api/jobs/{job_id}/save")
def save_report(job_id: int, body: ReportSave):
    """Keep the findings of a finished validation (never its texts) so they can be reopened after a restart.
    Saving twice returns the same report."""
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status != "done" or job.payload is None:
        raise HTTPException(409, "The job has no result (yet)")
    with db.session() as conn:
        corpus = conn.execute(f"SELECT id FROM corpora c WHERE id=? AND {trash.live_corpus()}",
                              (job.corpus_id,)).fetchone()
        if not corpus:
            raise HTTPException(404, "Corpus not found")
        if job.report_id is not None and jobreports.get(conn, job.report_id):
            return {"id": job.report_id, "saved_before": True}
        meta = job.meta or {}
        source = meta.get("source", "")
        title = body.title.strip() or f"{source or 'Pasted text'} · {time.strftime('%Y-%m-%d %H:%M')}"
        job.report_id = jobreports.save(  # type: ignore[misc]   # per-job attribute, see importer.Job
            conn, job.corpus_id, job.payload, title, source, meta.get("params", {}))
    return {"id": job.report_id, "saved_before": False}


def _stored_report(conn, report_id: int):
    row = jobreports.get(conn, report_id)
    if not row:
        raise HTTPException(404, "Report not found")
    return row


@router.get("/api/corpora/{corpus_id}/reports")
def list_reports(corpus_id: int, kind: Literal["validation"] = "validation"):
    """The saved validation reports of this corpus, newest first (`kind` is accepted for older callers)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
        return jobreports.listing(conn, corpus_id)


@router.get("/api/reports/{report_id}/result")
def report_result(report_id: int, section: str = "", format: str = "json"):
    """A saved report, as GET /api/jobs/{id}/result gives it, plus `title`, `source`, `created` and `has_text`."""
    with db.session() as conn:
        row = _stored_report(conn, report_id)
    payload = json.loads(row["payload"])
    res = _report_reply(payload, section, format, row["title"])
    if isinstance(res, dict):
        res.update({"report_id": row["id"], "title": row["title"], "source": row["source"],
                    "created": row["created"], "has_text": row["text"] is not None,
                    "params": json.loads(row["params"])})
        res.update({"highlights": [], "text_kept": False})            # a validation report never keeps the text
    return res


@router.delete("/api/reports/{report_id}", status_code=204)
def delete_report(report_id: int):
    """Delete a saved report for good."""
    with db.session() as conn:
        _stored_report(conn, report_id)
        jobreports.delete(conn, report_id)
    return Response(status_code=204)


@router.post("/api/corpora/{corpus_id}/reannotate", status_code=202)
def reannotate(corpus_id: int, only_stale: bool = True):
    """Re-run the current NLP model over the stored texts (all documents, or just outdated ones)."""
    with db.session() as conn:
        _corpus(conn, corpus_id)
    job = importer.submit(corpus_id, "reannotate", "Re-annotate documents",
                          importer.reannotate_corpus(corpus_id, only_stale))
    return {"job_id": job.id}
