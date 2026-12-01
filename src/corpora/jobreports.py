"""Saved validation reports: keep the findings of a validation, reopen them later, download them as one workbook.

The table is `job_reports` (it once held Job analyses too). A report keeps its findings only: never a text, never
the highlighted translation. Rows are marked `params.kind = 'validation'`."""
import io
import json
import sqlite3

from openpyxl import Workbook
from openpyxl.styles import Font

from . import trash


def _cell(value):
    """A value for a workbook cell: text stays text (a scraped term like =1+1 must never become a formula)."""
    return value if value is not None else ""


# The tables of a validation report: sheet name, (column title, row key) pairs.
_VALIDATION_SHEETS = (
    ("Termbase check", (("Source term", "src_term"), ("In source", "source_count"),
                                ("Approved", "_approved"), ("Other variants found", "_variants"), ("Flag", "flag"))),
    ("Corpus evidence", (("Word or phrase", "item"), ("Words", "words"), ("Target hits", "target_hits"),
                                  ("Target documents", "target_docs"), ("Note", "note"))),
)


def _texts(ws) -> None:
    """Every text cell of the sheet stays text (a scraped term like =1+1 must never become a formula)."""
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str):
                c.data_type = "s"


def _table(wb: Workbook, name: str, columns: tuple, rows: list[dict]) -> None:
    sheet = wb.create_sheet(name)
    sheet.append([label for label, _ in columns])
    for c in sheet[1]:
        c.font = Font(bold=True)
    for row in rows:
        sheet.append([_cell(row.get(k)) for _, k in columns])
    _texts(sheet)
    sheet.freeze_panes = "A2"
    for letter, width in zip("ABCDEFGH", (30, 12, 12, 12, 18, 12, 10, 24), strict=False):
        sheet.column_dimensions[letter].width = width


def _validation_xlsx(report: dict, title: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    evidence = report.get("evidence", {})
    ws.append(["Report", title or "Validation report"])
    ws.append(["Source", report.get("source_label", "")])
    ws.append(["Translation", report.get("translation_label", "")])
    ws.append([])
    for flag, count in report.get("summary", {}).items():
        ws.append([flag[:1].upper() + flag[1:], count])
    ws.append(["Target corpus empty", "yes" if evidence.get("empty_target") else "no"])
    _texts(ws)
    for c in ws["A"]:
        c.font = Font(bold=True)
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 40
    rows = [{**r, "_approved": "; ".join(f"{a['term']} ({a['count']})" for a in r.get("approved", [])),
             "_variants": "; ".join(f"{v['term']} [{v['status']}] ({v['count']})" for v in r.get("variants", []))}
            for r in report.get("rows", [])]
    for (name, columns), table in zip(_VALIDATION_SHEETS, (rows, evidence.get("items", [])), strict=True):
        _table(wb, name, columns, table)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_xlsx(report: dict, title: str = "") -> bytes:
    """The whole report in one workbook: a Summary sheet and one sheet per table."""
    return _validation_xlsx(report, title)


def save(conn: sqlite3.Connection, corpus_id: int, report: dict, title: str, source: str, params: dict) -> int:
    """Store a validation report, without any text: no translation, no highlights."""
    report = {k: v for k, v in report.items() if k != "highlights"}
    return conn.execute(
        "INSERT INTO job_reports (corpus_id, title, source, params, payload, text) VALUES (?,?,?,?,?,NULL)",
        (corpus_id, title.strip()[:200] or "Validation report", source[:300],
         json.dumps({**params, "kind": "validation"}), json.dumps(report))).lastrowid or 0


def listing(conn: sqlite3.Connection, corpus_id: int) -> list[dict]:
    """The saved validation reports of a corpus, newest first."""
    rows = conn.execute("""SELECT id, title, source, created, params, payload FROM job_reports
                           WHERE corpus_id=? AND json_extract(params, '$.kind')='validation'
                           ORDER BY created DESC, id DESC""", (corpus_id,))
    out = []
    for r in rows:
        payload = json.loads(r["payload"])
        out.append({"id": r["id"], "title": r["title"], "source": r["source"], "created": r["created"],
                    "has_text": False, "params": json.loads(r["params"]), "summary": payload.get("summary", {}),
                    "source_label": payload.get("source_label", ""),
                    "translation_label": payload.get("translation_label", ""),
                    "source_words": payload.get("source_words"),
                    "translation_pasted": payload.get("translation_pasted", False)})
    return out


def get(conn: sqlite3.Connection, report_id: int):
    """The stored row (corpus_id, title, source, created, params, payload and text), or None."""
    row = conn.execute(f"""SELECT r.* FROM job_reports r JOIN corpora c ON c.id=r.corpus_id
                           WHERE r.id=? AND {trash.live_corpus('c')}""", (report_id,)).fetchone()
    return row


def delete(conn: sqlite3.Connection, report_id: int) -> bool:
    return conn.execute("DELETE FROM job_reports WHERE id=?", (report_id,)).rowcount > 0
