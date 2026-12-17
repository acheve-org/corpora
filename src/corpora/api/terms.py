"""The termbase: candidate review, terms, import and export, and checking a text against it."""
import json
import sqlite3

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import (
    candidates,
    db,
    termbase,
    termexport,
    termhits,
    termimport,
    trash,
)
from .deps import (
    _EXPORTS,
    _corpus,
    _project,
)

router = APIRouter()


# --- candidate review: the stop list (T02)
class RejectionIn(BaseModel):
    terms: list[str] = Field(min_length=1, max_length=5000)


@router.get("/api/corpora/{corpus_id}/rejections")
def list_rejections(corpus_id: int):
    """Terms dropped from this corpus's project and language (the stop list)."""
    with db.session() as conn:
        return candidates.list_rejections(conn, _corpus(conn, corpus_id))


@router.post("/api/corpora/{corpus_id}/rejections")
def reject_terms(corpus_id: int, body: RejectionIn):
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if corpus["project_id"] is None:
            raise HTTPException(400, "A base corpus has no stop list: drop terms in a project")
        return {"added": candidates.reject(conn, corpus, body.terms)}


@router.post("/api/corpora/{corpus_id}/rejections/restore")
def restore_terms(corpus_id: int, body: RejectionIn):
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if corpus["project_id"] is None:
            raise HTTPException(400, "A base corpus has no stop list: there is nothing to restore")
        return {"restored": candidates.restore(conn, corpus, body.terms)}


@router.post("/api/corpora/{corpus_id}/term-status")
def term_status(corpus_id: int, body: RejectionIn):
    """`in_termbase` and `dropped` for arbitrary terms (candidates kept on the client)."""
    with db.session() as conn:
        rows = [{"item": t} for t in body.terms]
        return candidates.annotate(conn, _corpus(conn, corpus_id), rows)


class TermIn(BaseModel):
    project_id: int                    # the entry takes the project's language pair
    src_term: str
    tgt_term: str = ""
    pos: str = ""
    status: str = "candidate"
    domain: str = ""
    definition: str = ""
    notes: str = ""
    context: str = ""
    context_source: str = ""
    tgt_context: str = ""              # an example sentence in the target language
    origin: str = "manual"
    concept_id: int | None = None      # join this concept as a synonym (same project and language pair)
    src_gender: str = ""
    src_number: str = ""
    tgt_gender: str = ""
    tgt_number: str = ""
    src_note: str = ""
    tgt_note: str = ""


class TermPatch(BaseModel):
    src_term: str | None = None
    tgt_term: str | None = None
    pos: str | None = None
    status: str | None = None
    domain: str | None = None
    definition: str | None = None
    notes: str | None = None
    context: str | None = None
    context_source: str | None = None
    tgt_context: str | None = None
    src_gender: str | None = None
    src_number: str | None = None
    tgt_gender: str | None = None
    tgt_number: str | None = None
    src_note: str | None = None
    tgt_note: str | None = None


_TERM_CONFLICT = "This term and translation are already in the termbase"


def _term_error(exc: Exception) -> HTTPException:
    return HTTPException(400, str(exc))


@router.get("/api/terms")
def list_terms(project: str = "", status: str = "", q: str = "", limit: int = Query(5000, le=20000), sort: str = "",
               dir: str = "asc", domain: str = "", pos: str = "", modified_since: str = ""):
    """Termbase entries. project: '' (every live project) or a project id. status: comma list.
    sort: a column name (src_term, tgt_term, pos, status, domain, updated...), dir: asc or desc;
    domain, pos and modified_since (YYYY-MM-DD) filter."""
    try:
        with db.session() as conn:
            return termbase.list_terms(conn, project, tuple(x for x in status.split(",") if x), q, limit, sort=sort,
                                       desc=dir == "desc", domain=domain, pos=pos, modified_since=modified_since)
    except termbase.TermError as exc:
        raise _term_error(exc) from exc


@router.get("/api/terms/lemma-matches")
def term_lemma_matches(project_id: int, src_term: str = Query("", max_length=200), exclude_id: int | None = None):
    """The project's entries whose source term has the same lemmas as `src_term` (asked while the term is typed),
    and `lemma`: the lemma form of a single inflected word ("paredes" -> "pared"), else null."""
    with db.session() as conn:
        project = _project(conn, project_id)
        if not src_term.strip():
            return {"lemma": None, "matches": []}
        return {"lemma": termbase.suggested_lemma(src_term, project["src_lang"]),
                "matches": termbase.lemma_matches(conn, project_id, project["src_lang"], project["tgt_lang"],
                                                  src_term, exclude_id=exclude_id)}


@router.post("/api/terms", status_code=201)
def create_term(body: TermIn):
    with db.session() as conn:
        project = _project(conn, body.project_id)
        try:
            entry = termbase.clean({**body.model_dump(exclude={"project_id", "concept_id"}),
                                    "src_lang": project["src_lang"], "tgt_lang": project["tgt_lang"]})
            termbase.check_consistency(entry)
        except termbase.TermError as exc:
            raise _term_error(exc) from exc
        termbase.drop_trashed_twin(conn, body.project_id, entry["src_lang"], entry["tgt_lang"], entry["src_term"],
                                   entry["tgt_term"])
        try:
            termbase.check_lemma_duplicate(conn, body.project_id, entry["src_lang"], entry["tgt_lang"],
                                           entry["src_term"], entry["tgt_term"])
        except termbase.TermConflict as exc:
            raise HTTPException(409, _TERM_CONFLICT) from exc
        try:
            concept = termbase.assign_concept(conn, body.project_id, entry["src_lang"], entry["tgt_lang"],
                                              entry["src_term"], body.concept_id)
        except termbase.TermError as exc:
            raise _term_error(exc) from exc
        try:
            cur = conn.execute(
                """INSERT INTO terms (project_id,src_lang,tgt_lang,src_term,tgt_term,pos,status,domain,definition,
                                      notes,context,context_source,origin,concept_id,src_gender,src_number,
                                      tgt_gender,tgt_number,src_note,tgt_note,tgt_context)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (body.project_id, entry["src_lang"], entry["tgt_lang"], entry["src_term"], entry["tgt_term"],
                 entry.get("pos", ""), entry.get("status", "candidate"), entry.get("domain", ""),
                 entry.get("definition", ""), entry.get("notes", ""), entry.get("context", ""),
                 entry.get("context_source", ""), entry.get("origin", "manual"), concept,
                 entry.get("src_gender", ""), entry.get("src_number", ""), entry.get("tgt_gender", ""),
                 entry.get("tgt_number", ""), entry.get("src_note", ""), entry.get("tgt_note", ""),
                 entry.get("tgt_context", "")))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, _TERM_CONFLICT) from exc
        # a concept's translation has one status, whichever synonym it is on
        shared = termbase.same_translation(conn, [cur.lastrowid])
        if entry.get("status", "candidate") != "candidate":
            termbase.set_row_status(conn, [r["id"] for r in shared], entry["status"])
        elif shared:
            termbase.set_row_status(conn, [cur.lastrowid], termbase.strongest_status(shared))
        return {"id": cur.lastrowid, "concept_id": concept}


class TermBulk(BaseModel):
    ids: list[int] = Field(max_length=20000)
    status: str | None = None
    domain: str | None = None


@router.patch("/api/terms")
def bulk_update_terms(body: TermBulk):
    """Set the status and/or domain of the selected entries (all or nothing)."""
    try:
        with db.session() as conn:
            return {"updated": termbase.bulk_update(conn, body.ids, status=body.status, domain=body.domain)}
    except termbase.TermError as exc:
        raise _term_error(exc) from exc


class TermIds(BaseModel):
    ids: list[int] = Field(max_length=20000)


@router.post("/api/terms/delete")
def bulk_delete_terms(body: TermIds):
    try:
        with db.session() as conn:
            return {"deleted": termbase.bulk_delete(conn, body.ids)}
    except termbase.TermError as exc:
        raise _term_error(exc) from exc


@router.patch("/api/terms/{term_id}")
def update_term(term_id: int, body: TermPatch):
    sent = {k: getattr(body, k) for k in body.model_fields_set}
    with db.session() as conn:
        row = None
        if trash.live_term_ids(conn, [term_id]):
            row = conn.execute("SELECT * FROM terms WHERE id=?", (term_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Term not found")
        try:
            changes = termbase.clean(sent, partial=True)
            termbase.check_consistency({**dict(row), **changes})
            if "src_term" in changes and not changes["src_term"]:
                raise termbase.TermError("The source term is required")
        except termbase.TermError as exc:
            raise _term_error(exc) from exc
        renamed = "tgt_term" in changes and (changes["tgt_term"] or "").lower() != (row["tgt_term"] or "").lower()
        if renamed:
            # another word: the stored measure and the target example were of the old one
            changes["evidence"] = ""
            changes.setdefault("tgt_context", "")
        if changes:
            cols = ", ".join(f"{k}=?" for k in changes)
            merged = {**dict(row), **changes}
            termbase.drop_trashed_twin(conn, row["project_id"], merged["src_lang"], merged["tgt_lang"],
                                       merged["src_term"], merged["tgt_term"], keep_id=term_id)
            if termbase.pair_changed(row["src_term"], row["tgt_term"], merged["src_term"], merged["tgt_term"],
                                     merged["src_lang"]):
                try:
                    termbase.check_lemma_duplicate(conn, row["project_id"], merged["src_lang"], merged["tgt_lang"],
                                                   merged["src_term"], merged["tgt_term"], exclude_id=term_id)
                except termbase.TermConflict as exc:
                    raise HTTPException(409, _TERM_CONFLICT) from exc
            try:
                conn.execute(f"UPDATE terms SET {cols}, updated=CURRENT_TIMESTAMP WHERE id=?",
                             [*changes.values(), term_id])
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, _TERM_CONFLICT) from exc
            try:
                termbase.rename_in_concept(conn, row, changes)
            except termbase.TermConflict as exc:
                raise HTTPException(409, _TERM_CONFLICT) from exc
            # a concept's translation has one status, whichever synonym it is on. A status sent unchanged says
            # nothing about the others: only a new one spreads, or a new translation meets theirs.
            new_status = changes.get("status", row["status"]) != row["status"]
            if new_status or renamed:
                shared = termbase.same_translation(conn, [term_id])
                if shared:
                    status = changes["status"] if new_status else termbase.strongest_status(shared)
                    termbase.set_row_status(conn, [r["id"] for r in shared], status)
    return {"ok": True}


@router.delete("/api/terms/{term_id}", status_code=204)
def delete_term(term_id: int):
    """Moves the entry to the Trash."""
    with db.session() as conn:
        if not trash.live_term_ids(conn, [term_id]):
            raise HTTPException(404, "Term not found")
        trash.trash_terms(conn, [term_id])


@router.get("/api/terms/export")
def export_terms(format: str = "tbx", project: str = "", status: str = "approved,admitted"):
    """Download the termbase as `tbx` (ISO 30042:2019), `tbx2` (ISO 30042:2008, most CAT tools),
    `xlsx` or `csv`. By default approved and admitted entries; add `candidate` to status to include candidates.
    Every source term of a concept comes with every translation of the concept."""
    if format not in _EXPORTS:
        raise HTTPException(400, f"format must be one of {', '.join(_EXPORTS)}")
    try:
        with db.session() as conn:
            rows = termbase.list_terms(conn, project, limit=-1)          # all: a pair may come from two rows
    except termbase.TermError as exc:
        raise _term_error(exc) from exc
    wanted = {x for x in status.split(",") if x}
    rows = [r for r in termbase.concept_rows(rows) if not wanted or r["status"] in wanted]
    if format == "csv":
        body = termexport.to_csv(rows).encode("utf-8")
    elif format == "xlsx":
        body = termexport.to_xlsx(rows)
    else:
        body = termexport.to_tbx(rows, 2 if format == "tbx2" else 3)
    media, ext = _EXPORTS[format]
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="termbase.{ext}"'})


async def _import_input(file: UploadFile, project_id: int):
    data = await file.read(termimport.MAX_BYTES + 1)
    with db.session() as conn:
        _project(conn, project_id)
    return data, file.filename or ""


@router.post("/api/terms/import/preview")
async def import_preview(file: UploadFile = File(...), project_id: int = Form(...)):
    """The first rows of a spreadsheet and a guessed column mapping (or just `kind: tbx`)."""
    data, name = await _import_input(file, project_id)
    try:
        return termimport.preview(data, name)
    except termimport.ImportFailure as exc:
        raise _term_error(exc) from exc


@router.post("/api/terms/import")
async def import_terms(file: UploadFile = File(...), project_id: int = Form(...), dry_run: bool = Form(True),
                       mapping: str = Form("{}"), header: bool = Form(True), default_status: str = Form("candidate")):
    """Import a glossary (.xlsx, .csv, .tsv, .tbx) into the project, in its language pair. `dry_run` (the default)
    only reports what would be added, skipped as duplicates and rejected; send the same request with dry_run=false
    to store the new rows. `mapping` is JSON {field: column index (0-based)} for a spreadsheet, whose columns are
    read the project's way; a TBX file needs none, is swapped when written the other way round (`swapped`), and
    its terms in other languages are rejected."""
    data, name = await _import_input(file, project_id)
    try:
        columns = json.loads(mapping or "{}")
        if not isinstance(columns, dict):
            raise ValueError
    except ValueError as exc:
        raise HTTPException(400, "mapping must be a JSON object {field: column index}") from exc
    try:
        with db.session() as conn:
            return termimport.run(conn, data, name, project_id=project_id, mapping=columns, header=header,
                                  default_status=default_status, dry_run=dry_run)
    except termimport.ImportFailure as exc:
        raise _term_error(exc) from exc


class CheckTextIn(BaseModel):
    text: str = Field(max_length=termhits.MAX_CHECK_CHARS)
    lang: str = ""            # the project's source language (a source segment) or target one (a draft translation)


@router.post("/api/corpora/{corpus_id}/check-text")
def check_text(corpus_id: int, body: CheckTextIn):
    """Mark the termbase hits of the corpus's project in a pasted source segment or draft translation, and flag
    forbidden translations. `lang` is the project's source or target language (default: the corpus's). Returns the
    text per line with character offsets."""
    with db.session() as conn:
        corpus = _corpus(conn, corpus_id)
        if corpus["project_id"] is None:
            raise HTTPException(400, "A base corpus has no termbase: check the text in a project")
        project = _project(conn, corpus["project_id"])
        lang = body.lang or corpus["lang"]
        if lang not in (project["src_lang"], project["tgt_lang"]):
            raise HTTPException(400, f"lang must be {project['src_lang']} or {project['tgt_lang']}")
        if not body.text.strip():
            raise HTTPException(400, "Paste the text to check")
        return termhits.check(conn, corpus["project_id"], lang, body.text)
