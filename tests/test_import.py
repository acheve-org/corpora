"""Importing documents over the API: uploads and their limits, the language check, duplicates, background jobs,
re-annotation and line hashes."""
import io
import time

import pytest
from docx import Document

from .helpers import ES_TEXT, IT_TEXT, add, make_corpus, wait_for_jobs


def test_duplicate_rejected(client):
    cid = make_corpus(client)
    assert add(client, cid, ES_TEXT).status_code == 201
    assert add(client, cid, "  " + ES_TEXT.upper()).status_code == 409


def test_upload_docx_txt_and_errors(client):
    cid = make_corpus(client)
    d = Document()
    d.add_paragraph("El cliente solicita una traducción jurídica de los contratos.")
    t = d.add_table(rows=1, cols=1)
    t.rows[0].cells[0].text = "La cláusula de confidencialidad es obligatoria para ambas partes."
    buf = io.BytesIO()
    d.save(buf)
    files = [
        ("files", ("contrato.docx", buf.getvalue(), "application/octet-stream")),
        ("files", ("nota.txt", ES_TEXT.encode("utf-8"), "text/plain")),
        ("files", ("foto.png", b"\x89PNG", "image/png")),
    ]
    res = client.post(f"/api/corpora/{cid}/upload", files=files).json()
    assert [r["ok"] for r in res] == [True, True, True]   # accepted; the bad file fails in its job
    jobs = {j["label"]: j for j in wait_for_jobs(client, cid)}
    assert jobs["foto.png"]["status"] == "error" and "Unsupported" in jobs["foto.png"]["error"]
    assert jobs["nota.txt"]["status"] == "done"
    docs = client.get(f"/api/corpora/{cid}/documents").json()
    assert {d["title"] for d in docs} == {"contrato", "nota"}
    text = client.get(f"/api/documents/{docs[0]['id']}").json()["text"]
    assert "confidencialidad" in text
    assert client.delete(f"/api/documents/{docs[0]['id']}").status_code == 204


def test_language_mismatch_rejected_unless_forced(client):
    cid = make_corpus(client, "es")
    r = add(client, cid, IT_TEXT)
    assert r.status_code == 422 and "Italian" in r.json()["detail"]
    assert client.get(f"/api/corpora/{cid}/documents").json() == []

    r = client.post(f"/api/corpora/{cid}/documents", params={"force_language": True},
                    json={"title": "forced", "text": IT_TEXT})
    assert r.status_code == 201 and r.json()["lang_check"] == "mismatch" and r.json()["warnings"]
    assert client.get(f"/api/corpora/{cid}/documents").json()[0]["lang_check"] == "mismatch"


def test_matching_language_is_recorded_as_ok(client):
    cid = make_corpus(client, "es")
    assert add(client, cid, ES_TEXT).json()["lang_check"] == "ok"


def test_background_mismatch_reports_error_in_job(client):
    cid = make_corpus(client, "es")
    r = client.post(f"/api/corpora/{cid}/documents", params={"background": True},
                    json={"title": "x", "text": IT_TEXT})
    assert r.status_code == 202
    job = wait_for_jobs(client, cid)[0]
    assert job["status"] == "error" and job["code"] == "language_mismatch"


def test_upload_file_too_large(client, monkeypatch):
    monkeypatch.setattr("corpora.ingest.MAX_UPLOAD_BYTES", 100)
    cid = make_corpus(client)
    res = client.post(f"/api/corpora/{cid}/upload",
                      files=[("files", ("big.txt", b"x" * 101, "text/plain"))]).json()
    assert res[0]["ok"] is False and "larger than" in res[0]["error"]
    assert client.get(f"/api/corpora/{cid}/jobs").json() == []          # nothing was queued


def test_upload_too_many_files(client, monkeypatch):
    monkeypatch.setattr("corpora.ingest.MAX_UPLOAD_FILES", 1)
    cid = make_corpus(client)
    files = [("files", (f"{i}.txt", b"hola", "text/plain")) for i in range(2)]
    assert client.post(f"/api/corpora/{cid}/upload", files=files).status_code == 413


def test_pdf_page_limit(monkeypatch):
    from pypdf import PdfWriter

    from corpora import ingest
    w = PdfWriter()
    for _ in range(3):
        w.add_blank_page(200, 200)
    buf = io.BytesIO()
    w.write(buf)
    monkeypatch.setattr(ingest, "MAX_PDF_PAGES", 2)
    with pytest.raises(ingest.IngestError, match="3 pages"):
        ingest.read_file("long.pdf", buf.getvalue())


def test_job_progress_and_result(client):
    cid = make_corpus(client)
    r = client.post(f"/api/corpora/{cid}/documents", params={"background": True},
                    json={"title": "bg", "text": ES_TEXT})
    job_id = r.json()["job_id"]
    job = wait_for_jobs(client, cid)[0]
    assert job["id"] == job_id and job["status"] == "done" and job["progress"] == 1.0
    assert job["result"]["tokens"] > 20
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "done"
    assert client.get("/api/jobs/999999").status_code == 404


def test_duplicate_in_background_is_a_job_error(client):
    cid = make_corpus(client)
    add(client, cid, ES_TEXT)
    client.post(f"/api/corpora/{cid}/documents", params={"background": True}, json={"text": ES_TEXT})
    job = wait_for_jobs(client, cid)[0]
    assert job["status"] == "error" and job["code"] == "duplicate"


def test_reannotate_outdated_documents(client):
    from corpora import db
    cid = make_corpus(client)
    add(client, cid, ES_TEXT)
    doc = client.get(f"/api/corpora/{cid}/documents").json()[0]
    assert doc["stale"] is False
    before = client.get(f"/api/corpora/{cid}/frequency").json()

    with db.session() as conn:                                        # pretend an older model annotated it
        conn.execute("UPDATE documents SET pipeline='es_core_news_sm 0.0.1', n_tokens=1 WHERE id=?", (doc["id"],))
        conn.execute("DELETE FROM tokens WHERE doc_id=? AND pos>5", (doc["id"],))
    assert client.get(f"/api/corpora/{cid}/documents").json()[0]["stale"] is True

    assert client.post(f"/api/corpora/{cid}/reannotate").status_code == 202
    job = wait_for_jobs(client, cid)[0]
    assert job["status"] == "done" and job["result"] == {"updated": 1}
    after = client.get(f"/api/corpora/{cid}/documents").json()[0]
    assert after["stale"] is False and after["n_tokens"] > 20
    assert client.get(f"/api/corpora/{cid}/frequency").json() == before   # tokens fully restored

    # nothing is outdated now: a second run touches nothing
    client.post(f"/api/corpora/{cid}/reannotate")
    deadline = time.time() + 30
    while time.time() < deadline:
        jobs = client.get(f"/api/corpora/{cid}/jobs").json()
        if len(jobs) == 2 and jobs[1]["status"] == "done":
            break
        time.sleep(0.05)
    assert jobs[1]["result"] == {"updated": 0}


def _stored(doc_id: int):
    from corpora import db
    with db.session() as conn:
        return conn.execute("SELECT line_hashes, host FROM documents WHERE id=?", (doc_id,)).fetchone()


@pytest.mark.parametrize("background", [False, True])
def test_add_document_with_line_hashes(client, background):
    cid = make_corpus(client)
    r = client.post(f"/api/corpora/{cid}/documents", params={"background": background},
                    json={"title": "a", "text": ES_TEXT, "kind": "url", "source": "https://ex.com/a",
                          "line_hashes": "01" * 8})
    assert r.status_code in (201, 202), r.text
    if background:
        wait_for_jobs(client, cid)
    doc_id = client.get(f"/api/corpora/{cid}/documents").json()[0]["id"]
    row = _stored(doc_id)
    assert row["line_hashes"] == bytes.fromhex("01" * 8) and row["host"] == "ex.com"


def test_add_document_bad_hex_is_422(client):
    cid = make_corpus(client)
    for bad in ("zz" * 8, "012", "01" * (16 * 20_000 // 2 + 1)):
        r = client.post(f"/api/corpora/{cid}/documents", json={"title": "a", "text": ES_TEXT, "line_hashes": bad})
        assert r.status_code == 422, bad[:20]
