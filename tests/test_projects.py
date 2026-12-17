"""Projects: a client with a source and a target corpus."""

import pytest
from fastapi import HTTPException

from corpora import db
from corpora.api import deps

from .helpers import CONTRACT, ES_TEXT, MANUAL, add, default_project, make_corpus, make_project, project


def test_project_crud(client):
    pid = project(client, "Client X")
    r = client.post("/api/projects", json={"name": "client x", "src_lang": "es", "tgt_lang": "it"})
    assert r.status_code == 409                                                          # case-insensitive
    assert client.patch(f"/api/projects/{pid}", json={"name": "Client Y", "notes": "NDA"}).status_code == 200
    p = next(p for p in client.get("/api/projects").json() if p["id"] == pid)
    assert (p["name"], p["notes"]) == ("Client Y", "NDA")


def test_renaming_a_project_renames_its_sides(client):
    p = make_project(client, name="Bianchi lease")
    assert client.patch(f"/api/projects/{p['id']}", json={"name": "Bianchi rental"}).status_code == 200
    corpora = {c["id"]: c["name"] for c in client.get("/api/corpora").json()}
    assert corpora[p["source_corpus_id"]] == "Bianchi rental · source"
    assert corpora[p["target_corpus_id"]] == "Bianchi rental · target"
    # notes alone leave the names as they are
    assert client.patch(f"/api/projects/{p['id']}", json={"notes": "n"}).status_code == 200
    assert {c["id"]: c["name"] for c in client.get("/api/corpora").json()}[p["source_corpus_id"]] == \
        "Bianchi rental · source"


def test_a_trashed_project_name_is_reported_as_in_the_trash(client):
    trashed = project(client, "Verdi appeal")
    assert client.delete(f"/api/projects/{trashed}").status_code == 204
    r = client.post("/api/projects", json={"name": "verdi appeal", "src_lang": "es", "tgt_lang": "it"})
    assert r.status_code == 409
    assert r.json()["detail"] == "A project called 'verdi appeal' is in the Trash. Restore it or delete it there first."
    other = project(client, "Verdi other")
    r = client.patch(f"/api/projects/{other}", json={"name": "Verdi appeal"})
    assert r.status_code == 409
    assert r.json()["detail"] == "A project called 'Verdi appeal' is in the Trash. Restore it or delete it there first."
    # a live clash keeps its message
    r = client.patch(f"/api/projects/{other}", json={"name": "Verdi other"})
    assert r.status_code == 200
    live = project(client, "Verdi live")
    r = client.patch(f"/api/projects/{live}", json={"name": "verdi other"})
    assert r.status_code == 409 and r.json()["detail"] == "A project called 'verdi other' already exists"


def test_project_creates_its_two_sides(client):
    r = client.post("/api/projects", json={"name": "Rossi lease", "src_lang": "es", "tgt_lang": "it"})
    assert r.status_code == 201
    body = r.json()
    corpora = {c["id"]: c for c in client.get("/api/corpora").json()}
    assert corpora[body["source_corpus_id"]]["role"] == "source"
    assert corpora[body["source_corpus_id"]]["lang"] == "es"
    assert corpora[body["target_corpus_id"]]["role"] == "target"
    assert corpora[body["target_corpus_id"]]["lang"] == "it"
    p = next(p for p in client.get("/api/projects").json() if p["id"] == body["id"])
    assert (p["src_lang"], p["tgt_lang"]) == ("es", "it")
    assert (p["source_docs"], p["target_docs"], p["terms"]) == (0, 0, 0)


@pytest.mark.parametrize("pair", [("es", "es"), ("es", "xx"), ("", "it")])
def test_project_pair_must_be_two_installed_languages(client, pair):
    before = len(client.get("/api/corpora").json())
    r = client.post("/api/projects", json={"name": f"bad {pair}", "src_lang": pair[0], "tgt_lang": pair[1]})
    assert r.status_code == 400
    assert len(client.get("/api/corpora").json()) == before


def test_working_corpora_cannot_be_created_or_moved(client):
    assert client.post("/api/corpora", json={"name": "x", "lang": "es", "project_id": 1}).status_code in (404, 405)
    cid = make_corpus(client)
    assert client.patch(f"/api/corpora/{cid}", json={"project_id": default_project(client)}).status_code == 422


def test_project_sides_helper(client):
    p = make_project(client, "it", "es")
    with db.session() as conn:
        assert deps._project_sides(conn, p["id"]) == (p["source_corpus_id"], p["target_corpus_id"])
        conn.execute("UPDATE corpora SET role=NULL WHERE id=?", (p["target_corpus_id"],))
        with pytest.raises(HTTPException) as err:
            deps._project_sides(conn, p["id"])
        conn.execute("UPDATE corpora SET role='target' WHERE id=?", (p["target_corpus_id"],))
    assert err.value.status_code == 409 and "missing its source or target corpus" in err.value.detail


def test_project_pair_cannot_be_changed(client):
    pid = make_project(client)["id"]
    assert client.patch(f"/api/projects/{pid}", json={"src_lang": "it"}).status_code == 422


def test_project_sides_are_renamed_but_keep_their_project(client):
    p = make_project(client)
    cid = p["source_corpus_id"]
    assert client.patch(f"/api/corpora/{cid}", json={"name": "new name", "description": "d"}).status_code == 200
    c = next(c for c in client.get("/api/corpora").json() if c["id"] == cid)
    assert (c["name"], c["description"], c["project_id"], c["role"]) == ("new name", "d", p["id"], "source")


def test_reference_corpus_refuses_a_project(client):
    ref = client.post("/api/references", json={"lang": "es"}).json()["id"]
    assert client.patch(f"/api/corpora/{ref}", json={"project_id": project(client)}).status_code == 422
    assert next(c for c in client.get("/api/references").json() if c["id"] == ref)["role"] is None


def test_projects_list_counts_each_side_and_the_live_termbase(client):
    p = make_project(client)
    add(client, p["source_corpus_id"], ES_TEXT)
    add(client, p["source_corpus_id"], CONTRACT)
    add(client, p["target_corpus_id"], "Il contratto stabilisce gli obblighi del locatore.")
    gone = client.post(f"/api/corpora/{p['source_corpus_id']}/documents", json={"title": "x", "text": MANUAL})
    client.delete(f"/api/documents/{gone.json()['id']}")                       # trashed: not counted
    mk = lambda t, **f: client.post("/api/terms", json={"src_term": t, "project_id": p["id"], **f}).json()["id"]  # noqa: E731
    mk("casa", tgt_term="x", status="approved")
    mk("plazo")
    trashed = mk("perro", tgt_term="y", status="approved")
    client.delete(f"/api/terms/{trashed}")
    row = next(r for r in client.get("/api/projects").json() if r["id"] == p["id"])
    assert (row["source_corpus_id"], row["target_corpus_id"]) == (p["source_corpus_id"], p["target_corpus_id"])
    assert (row["source_docs"], row["target_docs"]) == (2, 1)
    assert row["source_tokens"] > row["target_tokens"] > 0
    assert (row["terms"], row["terms_approved"], row["terms_candidate"]) == (2, 1, 1)


def test_unsupported_language(client):
    assert client.post("/api/projects", json={"name": "x", "src_lang": "fr", "tgt_lang": "es"}).status_code == 400


def test_deleting_the_project_hides_its_corpora(client):
    p = make_project(client)
    cid = p["source_corpus_id"]
    add(client, cid, ES_TEXT)
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.get(f"/api/corpora/{cid}/frequency").status_code == 404
