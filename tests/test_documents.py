"""Documents over the API: metadata (tags, type, date, author), facets, and the bulk edits and deletes."""

import pytest

from corpora import metadata

from .helpers import CONTRACT, ES_TEXT, MANUAL, doc, make_corpus, wait_for_jobs


def test_metadata_normalisation():
    assert metadata.normalize_tags(" Contrato, cliente  X ,,CONTRATO") == ["contrato", "cliente x"]
    assert metadata.normalize_tags(["A", "a ", "b"]) == ["a", "b"]
    with pytest.raises(metadata.MetadataError):
        metadata.normalize_tags("x" * 41)
    with pytest.raises(metadata.MetadataError):
        metadata.normalize_tags([str(i) for i in range(21)])
    good = ["", "2024", "2024-05", "2024-02-29"]
    assert [metadata.normalize_date(d) for d in good] == good
    for bad in ("24", "2024-13", "2023-02-29", "2024/05/01", "yesterday"):
        with pytest.raises(metadata.MetadataError):
            metadata.normalize_date(bad)


def test_document_metadata_roundtrip_and_validation(client):
    cid = make_corpus(client)
    did = doc(client, cid, ES_TEXT, tags="Contrato, Cliente X", text_type="Contract", doc_date="2023-05",
              author="  Ana  García ")
    d = client.get(f"/api/documents/{did}").json()
    assert d["tags"] == ["cliente x", "contrato"] and d["text_type"] == "contract"
    assert d["doc_date"] == "2023-05" and d["author"] == "Ana García"
    listed = client.get(f"/api/corpora/{cid}/documents").json()[0]
    assert listed["tags"] == ["cliente x", "contrato"] and listed["text_type"] == "contract"
    r = client.post(f"/api/corpora/{cid}/documents", json={"text": MANUAL, "doc_date": "2023-13"})
    assert r.status_code == 400 and "Month" in r.json()["detail"]


def test_patch_document_changes_only_what_is_sent(client):
    cid = make_corpus(client)
    did = doc(client, cid, ES_TEXT, tags="a,b", text_type="manual", doc_date="2022", author="X")
    assert client.patch(f"/api/documents/{did}", json={"tags": ["b", "c"]}).status_code == 200
    d = client.get(f"/api/documents/{did}").json()
    assert d["tags"] == ["b", "c"] and d["text_type"] == "manual" and d["doc_date"] == "2022"
    client.patch(f"/api/documents/{did}", json={"doc_date": "", "title": "Renamed", "tags": ""})
    d = client.get(f"/api/documents/{did}").json()
    assert d["doc_date"] == "" and d["title"] == "Renamed" and d["tags"] == [] and d["author"] == "X"
    assert client.patch(f"/api/documents/{did}", json={"doc_date": "soon"}).status_code == 400
    assert client.patch("/api/documents/999999", json={"tags": "x"}).status_code == 404


def test_upload_applies_metadata_to_every_file(client):
    cid = make_corpus(client)
    files = [("files", ("a.txt", ES_TEXT.encode(), "text/plain")), ("files", ("b.txt", MANUAL.encode(), "text/plain"))]
    client.post(f"/api/corpora/{cid}/upload", files=files,
                params={"tags": "pack1", "text_type": "report", "doc_date": "2024"})
    wait_for_jobs(client, cid)
    docs = client.get(f"/api/corpora/{cid}/documents").json()
    assert len(docs) == 2 and all(d["tags"] == ["pack1"] and d["doc_date"] == "2024" for d in docs)
    bad = client.post(f"/api/corpora/{cid}/upload", files=files, params={"doc_date": "nope"})
    assert bad.status_code == 400


def test_facets(client):
    cid = make_corpus(client)
    doc(client, cid, ES_TEXT, tags="a,b", text_type="contract", doc_date="2021-03")
    doc(client, cid, CONTRACT, tags="a", text_type="contract", doc_date="2023")
    doc(client, cid, MANUAL)
    f = client.get(f"/api/corpora/{cid}/facets").json()
    assert f["tags"] == [{"tag": "a", "docs": 2}, {"tag": "b", "docs": 1}]
    assert f["text_types"] == [{"text_type": "contract", "docs": 2}]
    assert (f["date_min"], f["date_max"]) == ("2021-03", "2023")


def test_bulk_patch_documents_adds_and_removes_tags_and_sets_fields(client):
    cid = make_corpus(client)
    a = doc(client, cid, ES_TEXT, tags="old,keep", text_type="manual", doc_date="2022", author="X")
    b = doc(client, cid, MANUAL, tags="keep", text_type="report", author="Y")
    c = doc(client, cid, CONTRACT, tags="old", text_type="manual")
    r = client.patch("/api/documents", json={"ids": [a, b], "add_tags": "Nuevo, keep", "remove_tags": ["old"],
                                             "text_type": "Contract", "doc_date": "2024-05"})
    assert r.status_code == 200 and r.json() == {"updated": 2}
    da, db_, dc = (client.get(f"/api/documents/{i}").json() for i in (a, b, c))
    assert da["tags"] == ["keep", "nuevo"] and db_["tags"] == ["keep", "nuevo"]
    assert da["text_type"] == db_["text_type"] == "contract" and da["doc_date"] == db_["doc_date"] == "2024-05"
    assert da["author"] == "X" and db_["author"] == "Y"           # not sent: unchanged
    assert dc["tags"] == ["old"] and dc["text_type"] == "manual"  # not selected: unchanged
    client.patch("/api/documents", json={"ids": [a, b], "author": ""})
    assert client.get(f"/api/documents/{a}").json()["author"] == ""


def test_bulk_patch_documents_is_all_or_nothing(client):
    cid = make_corpus(client)
    a = doc(client, cid, ES_TEXT, text_type="manual")
    b = doc(client, cid, MANUAL)
    assert client.patch("/api/documents", json={"ids": [a, 999999], "text_type": "x"}).status_code == 404
    assert client.patch("/api/documents", json={"ids": [a, b], "doc_date": "soon"}).status_code == 400
    assert client.patch("/api/documents", json={"ids": [], "text_type": "x"}).status_code == 422
    many = ",".join(f"t{i}" for i in range(25))
    assert client.patch("/api/documents", json={"ids": [a], "add_tags": many}).status_code == 400
    assert client.get(f"/api/documents/{a}").json()["text_type"] == "manual"
    client.delete(f"/api/documents/{b}")
    assert client.patch("/api/documents", json={"ids": [a, b], "text_type": "x"}).status_code == 404


def test_bulk_delete_documents_moves_them_to_the_trash(client):
    cid = make_corpus(client)
    a = doc(client, cid, ES_TEXT)
    b = doc(client, cid, MANUAL)
    c = doc(client, cid, CONTRACT)
    r = client.post("/api/documents/delete", json={"ids": [a, b]})
    assert r.status_code == 200 and r.json() == {"deleted": 2}
    assert [d["id"] for d in client.get(f"/api/corpora/{cid}/documents").json()] == [c]
    trashed = {d["id"] for d in client.get("/api/trash").json()["documents"]}
    assert {a, b} <= trashed
    assert client.post("/api/documents/delete", json={"ids": [a]}).json() == {"deleted": 0}
