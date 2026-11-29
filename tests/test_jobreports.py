"""Saved job reports (T11): save, reopen after a restart, one workbook, text kept only on request."""
import io
import json

import pytest
from openpyxl import load_workbook

from corpora import db, importer

from .test_api import make_corpus, make_project
from .test_jobanalysis import CLIENT, JOB, analyse, default_source, term
from .test_projects import doc
from .test_validation import SOURCE, TRANSLATION, climbing_terms, validated


@pytest.fixture(autouse=True)
def _clean(client):
    with db.session() as conn:
        conn.execute("DELETE FROM terms")
        conn.execute("DELETE FROM job_reports")


@pytest.fixture()
def corpus(client):
    cid = default_source(client)                # the project whose termbase term() fills
    doc(client, cid, CLIENT, title="informe")
    return cid


def save(client, jid, **body):
    return client.post(f"/api/jobs/{jid}/save", json=body)


def test_save_list_reopen_delete(client, corpus):
    jid, _ = analyse(client, corpus, min_corpus_freq=2)
    live = client.get(f"/api/jobs/{jid}/result").json()
    r = save(client, jid, title="Contrato Acme")
    assert r.status_code == 200 and r.json()["saved_before"] is False
    rid = r.json()["id"]

    listed = client.get(f"/api/corpora/{corpus}/reports").json()
    assert [x["id"] for x in listed] == [rid] and listed[0]["title"] == "Contrato Acme"
    assert listed[0]["words"] == live["summary"]["words"] and listed[0]["has_text"] is False
    assert listed[0]["params"]["min_corpus_freq"] == 2

    back = client.get(f"/api/reports/{rid}/result").json()
    assert back["summary"] == live["summary"]
    assert [g["item"] for g in back["gaps"]] == [g["item"] for g in live["gaps"]]
    assert back["title"] == "Contrato Acme" and back["report_id"] == rid and back["has_text"] is False

    assert client.delete(f"/api/reports/{rid}").status_code == 204
    assert client.get(f"/api/reports/{rid}/result").status_code == 404
    assert client.get(f"/api/corpora/{corpus}/reports").json() == []
    assert client.delete(f"/api/reports/{rid}").status_code == 404


def test_a_saved_report_survives_a_restart(client, corpus):
    jid, _ = analyse(client, corpus)
    rid = save(client, jid).json()["id"]
    importer._jobs.clear()                    # the server restarts: the in-memory job is gone
    assert client.get(f"/api/jobs/{jid}/result").status_code == 404
    again = client.get(f"/api/reports/{rid}/result")
    assert again.status_code == 200 and again.json()["summary"]["words"] > 0
    assert client.get(f"/api/corpora/{corpus}/reports").json()[0]["source"] == ""    # pasted text


def test_saving_twice_returns_the_same_report(client, corpus):
    jid, _ = analyse(client, corpus)
    first = save(client, jid).json()
    second = save(client, jid, title="other").json()
    assert second == {"id": first["id"], "saved_before": True}
    assert len(client.get(f"/api/corpora/{corpus}/reports").json()) == 1


def test_default_title_names_the_source(client, corpus):
    jid, _ = analyse(client, corpus)
    rid = save(client, jid).json()["id"]
    assert client.get(f"/api/corpora/{corpus}/reports").json()[0]["title"].startswith("Pasted text ·")
    assert rid


def test_the_text_is_not_stored_unless_asked(client, corpus):
    jid, _ = analyse(client, corpus)
    rid = save(client, jid).json()["id"]
    assert client.get(f"/api/reports/{rid}/text").status_code == 404
    with db.session() as conn:
        assert conn.execute("SELECT text FROM job_reports WHERE id=?", (rid,)).fetchone()[0] is None
        assert JOB[:30] not in conn.execute("SELECT payload FROM job_reports WHERE id=?", (rid,)).fetchone()[0]


def test_keeping_the_text_and_deleting_it_with_the_report(client, corpus):
    jid, _ = analyse(client, corpus, keep_text="true")
    rid = save(client, jid).json()["id"]
    assert client.get(f"/api/corpora/{corpus}/reports").json()[0]["has_text"] is True
    got = client.get(f"/api/reports/{rid}/text").json()
    assert got["lang"] == "es" and got["text"].startswith("El contrato fija el plazo")
    assert client.delete(f"/api/reports/{rid}").status_code == 204
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_reports").fetchone()[0] == 0     # the text went with it
    assert client.get(f"/api/reports/{rid}/text").status_code == 404


@pytest.fixture()
def own_corpus(client):
    """A corpus of its own, for the tests that delete it (`corpus` is shared by the run)."""
    cid = make_corpus(client, "es", "informes")
    doc(client, cid, CLIENT, title="informe")
    return cid


def test_deleting_the_corpus_for_good_deletes_its_reports(client, own_corpus):
    corpus = own_corpus
    jid, _ = analyse(client, corpus, keep_text="true")
    save(client, jid)
    with db.session() as conn:
        conn.execute("DELETE FROM corpora WHERE id=?", (corpus,))
        assert conn.execute("SELECT COUNT(*) FROM job_reports").fetchone()[0] == 0


def test_a_report_of_a_trashed_project_is_hidden(client, own_corpus):
    corpus = own_corpus
    jid, _ = analyse(client, corpus)
    rid = save(client, jid).json()["id"]
    with db.session() as conn:
        pid = conn.execute("SELECT project_id FROM corpora WHERE id=?", (corpus,)).fetchone()[0]
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert client.get(f"/api/reports/{rid}/result").status_code == 404


def test_a_report_cannot_be_saved_into_a_trashed_project(client, own_corpus):
    jid, _ = analyse(client, own_corpus)
    with db.session() as conn:
        pid = conn.execute("SELECT project_id FROM corpora WHERE id=?", (own_corpus,)).fetchone()[0]
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert save(client, jid).status_code == 404
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_reports").fetchone()[0] == 0


def test_save_needs_a_finished_job(client, corpus):
    assert save(client, 987654).status_code == 404


def test_whole_report_as_one_workbook(client, corpus):
    term(client, src_term="contrato", tgt_term="contratto")
    term(client, src_term="contrato", tgt_term="accordo", status="forbidden")
    jid, _ = analyse(client, corpus, min_corpus_freq=2)
    r = client.get(f"/api/jobs/{jid}/result", params={"format": "xlsx"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Termbase terms", "Gaps", "Key terms", "Phrases"]
    live = client.get(f"/api/jobs/{jid}/result").json()
    summary = {row[0].value: row[1].value for row in wb["Summary"].iter_rows(min_row=4)}
    assert summary["Words in the text"] == live["summary"]["words"]
    assert wb["Gaps"].max_row == 1 + len(live["gaps"])
    known = {row[0].value: row for row in wb["Termbase terms"].iter_rows(min_row=2)}
    assert "contratto [approved]" in known["contrato"][3].value and "accordo [forbidden]" in known["contrato"][3].value

    rid = save(client, jid).json()["id"]
    again = client.get(f"/api/reports/{rid}/result", params={"format": "xlsx"})
    assert load_workbook(io.BytesIO(again.content)).sheetnames == wb.sheetnames


def test_workbook_cells_are_text_never_formulas(client, corpus):
    term(client, src_term="contrato", tgt_term="=1+1")
    jid, _ = analyse(client, corpus)
    wb = load_workbook(io.BytesIO(client.get(f"/api/jobs/{jid}/result", params={"format": "xlsx"}).content))
    cells = [c for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert any("=1+1" in c.value for c in cells)
    assert all(c.data_type == "s" for c in cells)


def test_sections_still_download_as_csv_from_a_saved_report(client, corpus):
    jid, _ = analyse(client, corpus, min_corpus_freq=2)
    rid = save(client, jid).json()["id"]
    live = client.get(f"/api/jobs/{jid}/result", params={"section": "gaps", "format": "csv"}).text
    kept = client.get(f"/api/reports/{rid}/result", params={"section": "gaps", "format": "csv"}).text
    assert kept == live and kept.startswith("﻿item")
    assert client.get(f"/api/reports/{rid}/result", params={"section": "nope"}).status_code == 400


def test_table_flags_are_as_of_now_not_as_saved(client, corpus):
    jid, _ = analyse(client, corpus, min_corpus_freq=2)
    rid = save(client, jid).json()["id"]
    gap = client.get(f"/api/reports/{rid}/result").json()["gaps"][0]["item"]
    assert not client.get(f"/api/reports/{rid}/result").json()["gaps"][0]["in_termbase"]
    term(client, src_term=gap, tgt_term="x")
    assert next(g for g in client.get(f"/api/reports/{rid}/result").json()["gaps"] if g["item"] == gap)["in_termbase"]


def test_payload_is_stored_as_json(client, corpus):
    jid, _ = analyse(client, corpus)
    rid = save(client, jid).json()["id"]
    with db.session() as conn:
        raw = conn.execute("SELECT payload FROM job_reports WHERE id=?", (rid,)).fetchone()[0]
    assert set(json.loads(raw)) >= {"summary", "gaps", "key_terms", "known_terms", "phrases"}


# --------------------------------------------------------------------------- validation reports
@pytest.fixture()
def checked(client):
    """A project with a finished validation job: (project, job id)."""
    project = make_project(client)
    climbing_terms(client, project)
    did = doc(client, project["source_corpus_id"], SOURCE, title="Manual de escalada")
    return project, validated(client, project, source_doc_id=str(did), text=TRANSLATION)["job_id"]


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
    assert client.get(f"/api/reports/{rid}/text").status_code == 404


def test_report_listing_filters_by_kind(client, checked):
    project, vjid = checked
    corpus = project["source_corpus_id"]
    doc(client, corpus, CLIENT, title="informe")
    jjid, _ = analyse(client, corpus)
    job_rid = save(client, jjid).json()["id"]
    val_rid = save(client, vjid).json()["id"]
    assert [x["id"] for x in client.get(f"/api/corpora/{corpus}/reports").json()] == [job_rid]
    assert [x["id"] for x in client.get(f"/api/corpora/{corpus}/reports", params={"kind": "job"}).json()] == [job_rid]
    listed = client.get(f"/api/corpora/{corpus}/reports", params={"kind": "validation"}).json()
    assert [x["id"] for x in listed] == [val_rid]
    assert listed[0]["summary"]["forbidden used"] == 1 and listed[0]["source_label"] == "Manual de escalada"
    assert listed[0]["source_words"] is None and listed[0]["translation_pasted"] is True
    assert client.get(f"/api/corpora/{corpus}/reports", params={"kind": "nope"}).status_code == 422


def test_validation_report_xlsx_sheets(client, checked):
    _, jid = checked
    live = client.get(f"/api/jobs/{jid}/result").json()
    r = client.get(f"/api/jobs/{jid}/result", params={"format": "xlsx"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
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
    assert client.get(f"/api/reports/{rid}/result", params={"section": "gaps"}).status_code == 400
