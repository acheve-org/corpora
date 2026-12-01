"""Saved validation reports: save, list, reopen after a restart, one workbook, delete; never the text."""
import io
import json

import pytest
from openpyxl import load_workbook

from corpora import db, importer

from .test_api import make_project
from .test_projects import doc
from .test_validation import SOURCE, TRANSLATION, climbing_terms, term, validated


@pytest.fixture(autouse=True)
def _clean(client):
    with db.session() as conn:
        conn.execute("DELETE FROM terms")
        conn.execute("DELETE FROM job_reports")


def save(client, jid, **body):
    return client.post(f"/api/jobs/{jid}/save", json=body)


@pytest.fixture()
def checked(client):
    """A project with a finished validation job: (project, job id)."""
    project = make_project(client)
    climbing_terms(client, project)
    did = doc(client, project["source_corpus_id"], SOURCE, title="Manual de escalada")
    return project, validated(client, project, source_doc_id=str(did), text=TRANSLATION)["job_id"]


def listing(client, corpus, **params):
    return client.get(f"/api/corpora/{corpus}/reports", params=params).json()


def test_save_list_reopen_delete(client, checked):
    project, jid = checked
    corpus = project["source_corpus_id"]
    live = client.get(f"/api/jobs/{jid}/result").json()
    r = save(client, jid, title="Manual, primera entrega")
    assert r.status_code == 200 and r.json()["saved_before"] is False
    rid = r.json()["id"]

    listed = listing(client, corpus)
    assert [x["id"] for x in listed] == [rid] and listed[0]["title"] == "Manual, primera entrega"
    assert listed[0]["has_text"] is False

    back = client.get(f"/api/reports/{rid}/result").json()
    assert back["rows"] == live["rows"] and back["summary"] == live["summary"]
    assert back["title"] == "Manual, primera entrega" and back["report_id"] == rid and back["created"]

    assert client.delete(f"/api/reports/{rid}").status_code == 204
    assert client.get(f"/api/reports/{rid}/result").status_code == 404
    assert listing(client, corpus) == []
    assert client.delete(f"/api/reports/{rid}").status_code == 404


def test_a_saved_report_survives_a_restart(client, checked):
    project, jid = checked
    rid = save(client, jid).json()["id"]
    importer._jobs.clear()                    # the server restarts: the in-memory job is gone
    assert client.get(f"/api/jobs/{jid}/result").status_code == 404
    again = client.get(f"/api/reports/{rid}/result")
    assert again.status_code == 200 and again.json()["rows"]
    assert [x["id"] for x in listing(client, project["source_corpus_id"])] == [rid]


def test_saving_twice_returns_the_same_report(client, checked):
    project, jid = checked
    first = save(client, jid).json()
    second = save(client, jid, title="other").json()
    assert second == {"id": first["id"], "saved_before": True}
    assert len(listing(client, project["source_corpus_id"])) == 1


def test_default_title_names_the_source(client, checked):
    project, jid = checked
    save(client, jid)
    listed = listing(client, project["source_corpus_id"])
    assert listed[0]["title"].startswith(f"{listed[0]['source']} ·") and listed[0]["source"]


def test_deleting_the_corpus_for_good_deletes_its_reports(client, checked):
    project, jid = checked
    save(client, jid)
    with db.session() as conn:
        conn.execute("DELETE FROM corpora WHERE id=?", (project["source_corpus_id"],))
        assert conn.execute("SELECT COUNT(*) FROM job_reports").fetchone()[0] == 0


def test_a_report_of_a_trashed_project_is_hidden(client, checked):
    project, jid = checked
    rid = save(client, jid).json()["id"]
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get(f"/api/reports/{rid}/result").status_code == 404


def test_a_report_cannot_be_saved_into_a_trashed_project(client, checked):
    project, jid = checked
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert save(client, jid).status_code == 404
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_reports").fetchone()[0] == 0


def test_save_needs_a_finished_job(client):
    assert save(client, 987654).status_code == 404


def test_payload_is_stored_as_json(client, checked):
    _, jid = checked
    rid = save(client, jid).json()["id"]
    with db.session() as conn:
        raw = conn.execute("SELECT payload FROM job_reports WHERE id=?", (rid,)).fetchone()[0]
    assert set(json.loads(raw)) >= {"kind", "rows", "summary"}


def test_saved_validation_report_keeps_no_text(client, checked):
    project, jid = checked
    assert client.get(f"/api/jobs/{jid}/result").json()["highlights"]          # the live result has the text
    rid = save(client, jid).json()["id"]
    with db.session() as conn:
        row = dict(conn.execute("SELECT * FROM job_reports WHERE id=?", (rid,)).fetchone())
    assert row["text"] is None and row["corpus_id"] == project["source_corpus_id"]
    payload = json.loads(row["payload"])
    assert "highlights" not in payload and json.loads(row["params"])["kind"] == "validation"
    stored = json.dumps(row, ensure_ascii=False)
    for sentence in ("Portiamo i ramponi", "I ramponi stringono", "Llevamos pies de gato", "aprietan"):
        assert sentence not in stored
    back = client.get(f"/api/reports/{rid}/result").json()
    assert back["highlights"] == [] and back["text_kept"] is False and back["kind"] == "validation"
    assert back["rows"] == client.get(f"/api/jobs/{jid}/result").json()["rows"]
    assert back["source_label"] == "Manual de escalada" and back["translation_label"] == "pasted text"
    assert back["source_words"] is None and back["translation_pasted"] is True


def test_report_listing_returns_validations(client, checked):
    project, vjid = checked
    corpus = project["source_corpus_id"]
    val_rid = save(client, vjid).json()["id"]
    for params in ({}, {"kind": "validation"}):
        listed = listing(client, corpus, **params)
        assert [x["id"] for x in listed] == [val_rid]
        assert listed[0]["summary"]["forbidden used"] == 1 and listed[0]["source_label"] == "Manual de escalada"
        assert listed[0]["source_words"] is None and listed[0]["translation_pasted"] is True


def test_job_only_routes_are_gone(client, checked):
    project, jid = checked
    rid = save(client, jid).json()["id"]
    corpus = project["source_corpus_id"]
    assert client.post(f"/api/corpora/{corpus}/analyse-job", data={"text": "hola"}).status_code in (404, 405)
    assert client.get(f"/api/reports/{rid}/text").status_code != 200        # falls through to the UI
    assert client.get(f"/api/jobs/{jid}/result", params={"section": "gaps"}).status_code == 400
    assert client.get(f"/api/reports/{rid}/result", params={"section": "gaps"}).status_code == 400


def test_validation_report_xlsx_sheets(client, checked):
    _, jid = checked
    live = client.get(f"/api/jobs/{jid}/result").json()
    r = client.get(f"/api/jobs/{jid}/result", params={"format": "xlsx"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    assert 'filename="validation-report.xlsx"' in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Termbase check", "Corpus evidence"]
    rows = {row[0].value: row for row in wb["Termbase check"].iter_rows(min_row=2)}
    shoes = rows["pies de gato"]
    assert shoes[4].value == "forbidden used" and "ramponi [forbidden] (2)" in shoes[3].value
    assert wb["Corpus evidence"].max_row == 1 + len(live["evidence"]["items"])
    summary = {row[0].value: row[1].value for row in wb["Summary"].iter_rows()}
    assert summary["Source"] == "Manual de escalada" and summary["Forbidden used"] == 1
    rid = save(client, jid).json()["id"]
    again = client.get(f"/api/reports/{rid}/result", params={"format": "xlsx"})
    assert load_workbook(io.BytesIO(again.content)).sheetnames == wb.sheetnames


def test_workbook_cells_are_text_never_formulas(client):
    project = make_project(client)
    term(client, project, "pies de gato", "=1+1")
    did = doc(client, project["source_corpus_id"], SOURCE, title="Manual")
    jid = validated(client, project, source_doc_id=str(did), text="Portiamo =1+1. Va bene.")["job_id"]
    wb = load_workbook(io.BytesIO(client.get(f"/api/jobs/{jid}/result", params={"format": "xlsx"}).content))
    cells = [c for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert any("=1+1" in c.value for c in cells)
    assert all(c.data_type == "s" for c in cells)
