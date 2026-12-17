"""T14: Trash (soft delete, restore, retention), project/database export and import. Synthetic fixtures only."""
import io
import json
import uuid
import zipfile

import pytest

from corpora import backup, db, trash
from corpora.language import languages

from .helpers import ES_TEXT, add, make_corpus, make_project, wait_for_jobs
from .test_migrations import stop_at
from .test_parallel import build_pairs, import_tmx, tmx
from .test_projects import project

IT_TEXT = ("Il contratto stabilisce gli obblighi del locatore per tutta la durata dell'affitto. "
           "Il conduttore deve pagare il canone ogni mese e conservare l'immobile con cura.")


@pytest.fixture(autouse=True)
def _clean(client):
    with db.session() as conn:
        conn.execute("DELETE FROM terms")
        conn.execute("DELETE FROM settings")
        conn.execute("DELETE FROM corpora WHERE deleted_at IS NOT NULL")
        conn.execute("DELETE FROM documents WHERE deleted_at IS NOT NULL")
        conn.execute("DELETE FROM corpora WHERE project_id IN (SELECT id FROM projects WHERE deleted_at IS NOT NULL)")
        conn.execute("DELETE FROM projects WHERE deleted_at IS NOT NULL")


def term(client, pid, **fields):
    body = {"src_lang": "es", "src_term": "contrato", "tgt_term": "contratto", "status": "approved",
            "project_id": pid, **fields}
    r = client.post("/api/terms", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def ids(client, kind):
    return {x["id"] for x in client.get("/api/trash").json()[kind]}


def base_corpus(client, lang="es"):
    """The base corpus of `lang` (created when missing: the database lives for the whole run)."""
    r = client.post("/api/references", json={"lang": lang})
    if r.status_code == 201:
        return r.json()["id"]
    return next(c["id"] for c in client.get("/api/references").json() if c["lang"] == lang)


# --------------------------------------------------------------------------- soft delete
def test_deleted_document_leaves_every_query_and_comes_back_whole(client):
    cid = make_corpus(client, "es")
    keep = add(client, cid, ES_TEXT, "keep").json()
    gone = add(client, cid, ES_TEXT + " Otra frase distinta sobre el arrendamiento de la vivienda habitual.",
               "gone").json()
    client.patch(f"/api/documents/{gone['id']}", json={"tags": ["x"], "author": "Ana", "doc_date": "2024-05"})
    before = client.get(f"/api/corpora/{cid}/frequency").json()
    assert client.delete(f"/api/documents/{gone['id']}").status_code == 204
    assert [d["id"] for d in client.get(f"/api/corpora/{cid}/documents").json()] == [keep["id"]]
    assert client.get(f"/api/documents/{gone['id']}").status_code == 404
    assert client.get(f"/api/corpora/{cid}/scope").json()["total_docs"] == 1
    assert client.get(f"/api/corpora/{cid}/facets").json()["tags"] == []
    assert next(c for c in client.get("/api/corpora").json() if c["id"] == cid)["docs"] == 1
    assert ids(client, "documents") == {gone["id"]}
    assert client.get(f"/api/corpora/{cid}/frequency").json() != before
    assert client.post("/api/trash/restore", json={"kind": "document", "ids": [gone["id"]]}).json()["restored"] == 1
    doc = client.get(f"/api/documents/{gone['id']}").json()
    assert (doc["author"], doc["doc_date"], doc["tags"]) == ("Ana", "2024-05", ["x"])
    assert client.get(f"/api/corpora/{cid}/frequency").json() == before


def test_restored_document_gets_its_aligned_partner_back(client):
    es, it = make_corpus(client, "es", "ES"), make_corpus(client, "it", "IT")
    import_tmx(client, es, tmx(build_pairs()), partner_corpus_id=it)
    assert wait_for_jobs(client, es)[0]["status"] == "done"
    [d_es] = client.get(f"/api/corpora/{es}/documents").json()
    q = {"q": "contratto"}
    total = client.get(f"/api/corpora/{it}/bilingual", params=q).json()["total"]
    assert total > 0
    client.delete(f"/api/documents/{d_es['id']}")
    [d_it] = client.get(f"/api/corpora/{it}/documents").json()
    assert d_it["pair_doc_id"] is None
    assert client.get(f"/api/corpora/{it}/bilingual", params=q).json()["total"] == 0
    assert client.get(f"/api/corpora/{it}/parallel").json()["documents"] == 0
    assert client.get(f"/api/corpora/{it}/equivalents", params={"q": "contratto", "min_freq": 1}).json()["rows"] == []
    client.post("/api/trash/restore", json={"kind": "document", "ids": [d_es["id"]]})
    [d_it] = client.get(f"/api/corpora/{it}/documents").json()
    assert d_it["pair_doc_id"] == d_es["id"]
    assert client.get(f"/api/corpora/{it}/bilingual", params=q).json()["total"] == total


def test_deleted_corpus_is_hidden_with_its_documents_and_restorable(client):
    cid = base_corpus(client)
    d = add(client, cid, ES_TEXT + " Una frase propia de esta prueba sobre la papelera.").json()
    assert client.delete(f"/api/corpora/{cid}").status_code == 204
    assert cid not in {c["id"] for c in client.get("/api/references").json()}
    assert client.get(f"/api/corpora/{cid}/documents").status_code == 404
    assert client.get(f"/api/corpora/{cid}/frequency").status_code == 404
    assert client.get(f"/api/documents/{d['id']}").status_code == 404
    listed = client.get("/api/trash").json()
    assert [c["id"] for c in listed["corpora"]] == [cid] and listed["corpora"][0]["docs"] >= 1
    assert listed["documents"] == []                      # its documents come back with it
    assert client.post("/api/trash/restore", json={"kind": "document", "ids": [d["id"]]}).status_code in (200, 409)
    client.post("/api/trash/restore", json={"kind": "corpus", "ids": [cid]})
    assert d["id"] in {x["id"] for x in client.get(f"/api/corpora/{cid}/documents").json()}
    client.delete(f"/api/documents/{d['id']}")              # leave the shared base corpus as it was


def test_restoring_a_document_of_a_trashed_corpus_is_refused(client):
    cid = base_corpus(client)
    d = add(client, cid, ES_TEXT + " Otra frase propia de esta prueba sobre restaurar.").json()
    client.delete(f"/api/documents/{d['id']}")
    client.delete(f"/api/corpora/{cid}")
    r = client.post("/api/trash/restore", json={"kind": "document", "ids": [d["id"]]})
    assert r.status_code == 409
    client.post("/api/trash/restore", json={"kind": "corpus", "ids": [cid]})


def test_deleted_term_is_ignored_and_a_new_identical_one_can_be_added(client):
    pid = project(client)
    tid = term(client, pid)
    assert client.post("/api/terms/delete", json={"ids": [tid]}).json() == {"deleted": 1}
    assert client.get("/api/terms", params={"project": pid}).json() == []
    assert ids(client, "terms") == {tid}
    new = term(client, pid)                                    # same key: the trashed twin makes way
    assert ids(client, "terms") == set()                       # (SQLite may reuse the id)
    client.delete(f"/api/terms/{new}")
    assert client.post("/api/trash/restore", json={"kind": "term", "ids": [new]}).json()["restored"] == 1
    assert [t["id"] for t in client.get("/api/terms", params={"project": pid}).json()] == [new]


def test_trashed_documents_text_is_still_a_duplicate_until_restored(client):
    cid = make_corpus(client, "es")
    d = add(client, cid, ES_TEXT).json()
    client.delete(f"/api/documents/{d['id']}")
    r = add(client, cid, ES_TEXT)
    assert r.status_code == 409 and "Trash" in json.dumps(r.json())


def test_base_corpus_in_trash_gives_up_its_slot(client):
    ref = client.post("/api/references", json={"lang": "es"}).json()["id"]
    client.delete(f"/api/corpora/{ref}")
    new = client.post("/api/references", json={"lang": "es"}).json()["id"]
    client.post("/api/trash/restore", json={"kind": "corpus", "ids": [ref]})
    refs = {c["id"] for c in client.get("/api/references").json()}
    assert refs == {new}                                       # the slot is taken: the old one is an ordinary corpus
    assert ref in {c["id"] for c in client.get("/api/corpora").json()}


def test_project_goes_to_the_trash_as_one_row_and_comes_back(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], ES_TEXT).status_code == 201
    tid = term(client, p["id"])
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert all(x["id"] != p["id"] for x in client.get("/api/projects").json())
    assert all(c["id"] not in (p["source_corpus_id"], p["target_corpus_id"]) for c in client.get("/api/corpora").json())
    assert client.get(f"/api/corpora/{p['source_corpus_id']}/documents").status_code == 404
    assert client.get("/api/terms", params={"project": p["id"]}).json() == []
    assert tid not in {t["id"] for t in client.get("/api/terms").json()}
    listing = client.get("/api/trash").json()
    assert [x["id"] for x in listing["projects"]].count(p["id"]) == 1
    row = next(x for x in listing["projects"] if x["id"] == p["id"])
    assert (row["src_lang"], row["tgt_lang"], row["docs"], row["terms"]) == ("es", "it", 1, 1)
    assert all(c["id"] != p["source_corpus_id"] for c in listing["corpora"])
    assert listing["documents"] == [] and listing["terms"] == []
    assert client.delete(f"/api/projects/{p['id']}").status_code == 404           # already in the Trash
    assert client.post("/api/trash/restore", json={"kind": "project", "ids": [p["id"]]}).json() == {"restored": 1}
    assert client.get(f"/api/corpora/{p['source_corpus_id']}/documents").status_code == 200
    assert [t["id"] for t in client.get("/api/terms", params={"project": p["id"]}).json()] == [tid]
    assert ids(client, "projects") == set()


def test_purging_a_project_deletes_its_corpora(client):
    p = make_project(client)
    add(client, p["source_corpus_id"], ES_TEXT)
    term(client, p["id"])
    client.delete(f"/api/projects/{p['id']}")
    assert client.post("/api/trash/delete", json={"kind": "project", "ids": [p["id"]]}).json() == {"deleted": 1}
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE id IN (?,?)",
                            (p["source_corpus_id"], p["target_corpus_id"])).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM projects WHERE id=?", (p["id"],)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM terms WHERE project_id=?", (p["id"],)).fetchone()[0] == 0


def test_emptying_and_retention_purge_projects_with_their_corpora(client):
    a, b = make_project(client), make_project(client)
    client.delete(f"/api/projects/{a['id']}")
    with db.session() as conn:
        conn.execute("UPDATE projects SET deleted_at=datetime('now','-31 days') WHERE id=?", (a["id"],))
        assert trash.purge_expired(conn)["project"] == 1
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE project_id IS NULL AND id IN (?,?)",
                            (a["source_corpus_id"], a["target_corpus_id"])).fetchone()[0] == 0
    client.delete(f"/api/projects/{b['id']}")
    assert client.delete("/api/trash", params={"confirm": True}).json()["deleted"]["project"] == 1
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE id IN (?,?)",
                            (b["source_corpus_id"], b["target_corpus_id"])).fetchone()[0] == 0


def test_a_side_cannot_be_trashed_alone(client):
    p = make_project(client)
    assert client.delete(f"/api/corpora/{p['source_corpus_id']}").status_code == 409
    assert p["source_corpus_id"] in {c["id"] for c in client.get("/api/corpora").json()}


def test_documents_trashed_before_the_project_stay_in_the_trash(client):
    p = make_project(client)
    d = add(client, p["source_corpus_id"], ES_TEXT).json()
    tid = term(client, p["id"])
    client.delete(f"/api/documents/{d['id']}")
    client.delete(f"/api/terms/{tid}")
    assert ids(client, "documents") == {d["id"]} and ids(client, "terms") == {tid}   # listed while the project lives
    client.delete(f"/api/projects/{p['id']}")
    assert ids(client, "documents") == set() and ids(client, "terms") == set()       # hidden with the project
    assert client.post("/api/trash/restore", json={"kind": "document", "ids": [d["id"]]}).status_code == 409
    client.post("/api/trash/restore", json={"kind": "project", "ids": [p["id"]]})
    assert ids(client, "documents") == {d["id"]} and ids(client, "terms") == {tid}   # still in the Trash on their own
    assert [x["id"] for x in client.get(f"/api/corpora/{p['source_corpus_id']}/documents").json()] == []
    client.delete(f"/api/projects/{p['id']}")
    client.post("/api/trash/delete", json={"kind": "project", "ids": [p["id"]]})
    with db.session() as conn:                                                          # purged with the project
        assert conn.execute("SELECT COUNT(*) FROM documents WHERE id=?", (d["id"],)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM terms WHERE id=?", (tid,)).fetchone()[0] == 0


# --------------------------------------------------------------------------- permanent delete and retention
def test_permanent_delete_is_explicit(client):
    p = make_project(client)
    cid = p["source_corpus_id"]
    d = add(client, cid, ES_TEXT).json()
    assert client.post("/api/trash/delete", json={"kind": "document", "ids": [d["id"]]}).json() == {"deleted": 0}
    client.delete(f"/api/documents/{d['id']}")
    assert client.delete("/api/trash").status_code == 400            # needs confirm=true
    assert ids(client, "documents") == {d["id"]}
    assert client.post("/api/trash/delete", json={"kind": "document", "ids": [d["id"]]}).json() == {"deleted": 1}
    assert ids(client, "documents") == set()
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tokens WHERE doc_id=?", (d["id"],)).fetchone()[0] == 0
    client.delete(f"/api/projects/{p['id']}")
    assert client.delete("/api/trash", params={"confirm": True}).json()["deleted"]["project"] >= 1
    assert client.get("/api/trash").json()["projects"] == []


def test_retention_purges_old_items_only(client):
    old, new = make_project(client)["id"], make_project(client)["id"]
    client.delete(f"/api/projects/{old}")
    client.delete(f"/api/projects/{new}")
    with db.session() as conn:
        conn.execute("UPDATE projects SET deleted_at=datetime('now','-31 days') WHERE id=?", (old,))
    assert client.get("/api/trash").json()["retention_days"] == trash.DEFAULT_DAYS
    assert ids(client, "projects") == {new}                                  # listing purges what expired
    client.put("/api/trash/settings", json={"retention_days": 0})            # 0 = keep until emptied
    with db.session() as conn:
        conn.execute("UPDATE projects SET deleted_at=datetime('now','-400 days') WHERE id=?", (new,))
    assert ids(client, "projects") == {new}
    assert client.put("/api/trash/settings", json={"retention_days": -1}).status_code == 422


# --------------------------------------------------------------------------- export and import
def build_project(client, name):
    p = make_project(client, name=name)
    pid, es, it = p["id"], p["source_corpus_id"], p["target_corpus_id"]
    d1 = add(client, es, ES_TEXT, "contrato").json()
    add(client, it, IT_TEXT, "contratto")
    client.patch(f"/api/documents/{d1['id']}", json={"tags": ["alquiler"], "text_type": "contract",
                                                     "doc_date": "2024-01", "author": "Ana"})
    import_tmx(client, es, tmx(build_pairs()), partner_corpus_id=it)
    assert wait_for_jobs(client, es)[-1]["status"] == "done"
    term(client, pid)
    term(client, pid, src_term="plazo", tgt_term="termine", status="forbidden", notes="n")
    return pid


def snapshot(client, pid):
    corpora = [c for c in client.get("/api/corpora").json() if c["project_id"] == pid]
    out = {}
    for c in corpora:
        docs = client.get(f"/api/corpora/{c['id']}/documents").json()
        partner_titles = {d["id"]: d["title"] for d in docs}
        out[c["name"]] = {"lang": c["lang"], "docs": c["docs"], "tokens": c["tokens"],
                          "documents": sorted((d["title"], d["text_type"], d["doc_date"], d["author"],
                                               tuple(d["tags"]), d["segmented"], d["pair_doc_id"] is not None,
                                               d["n_tokens"]) for d in docs),
                          "titles": sorted(partner_titles.values())}
    terms = sorted((t["src_term"], t["tgt_term"], t["status"], t["notes"])
                   for t in client.get("/api/terms", params={"project": pid}).json())
    return out, terms


def export_zip(client, pid):
    r = client.get(f"/api/projects/{pid}/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    return r.content


def wipe_project(client, pid):
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    client.delete("/api/trash", params={"confirm": True})


def test_project_round_trip_restores_an_identical_project(client):
    pid = build_project(client, "RoundTrip Cliente")
    before = snapshot(client, pid)
    data = export_zip(client, pid)
    names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
    assert names == {"manifest.json", "data.json"}               # no tokens, no database copy
    wipe_project(client, pid)
    dry = client.post("/api/import", files={"file": ("p.zip", data)}).json()
    assert dry["dry_run"] and dry["created"]["documents"] == 4 and dry["existing"]["documents"] == 0
    assert client.get("/api/projects").json() == [p for p in client.get("/api/projects").json()
                                                  if p["name"] != "RoundTrip Cliente"]      # nothing written yet
    done = client.post("/api/import", data={"dry_run": "false"}, files={"file": ("p.zip", data)}).json()
    assert done["created"]["projects"] == 1 and done["created"]["corpora"] == 2 and done["created"]["terms"] == 2
    assert done["created"]["links"] == 1
    for j in done["jobs"]:
        wait_for_jobs(client, j["corpus_id"])
    new = next(p for p in client.get("/api/projects").json() if p["name"] == "RoundTrip Cliente")
    assert (new["src_lang"], new["tgt_lang"]) == ("es", "it")
    with db.session() as conn:
        assert dict(conn.execute("SELECT role, lang FROM corpora WHERE project_id=?", (new["id"],)).fetchall()) \
            == {"source": "es", "target": "it"}
    new = new["id"]
    assert snapshot(client, new) == before
    # a second import changes nothing and reports why
    again = client.post("/api/import", data={"dry_run": "false", "annotate": "false"},
                        files={"file": ("p.zip", data)}).json()
    assert again["created"]["documents"] == 0 and again["created"]["terms"] == 0
    assert again["existing"]["documents"] == 4 and again["existing"]["terms"] == 2
    assert any(c["kind"] == "project" for c in again["conflicts"])
    assert snapshot(client, new) == before


def test_round_trip_keeps_target_context_and_evidence(client):
    pid = project(client, "Evidencia")
    tid = term(client, pid, tgt_context="Il contratto è firmato.")
    evidence = '{"hits": 12, "docs": 3, "total_docs": 5, "per_million": 40.0, "domain": 0.6, "measured": "2026-11-29"}'
    with db.session() as conn:
        conn.execute("UPDATE terms SET evidence=? WHERE id=?", (evidence, tid))
    data = export_zip(client, pid)
    wipe_project(client, pid)
    done = client.post("/api/import", data={"dry_run": "false", "annotate": "false"},
                       files={"file": ("p.zip", data)}).json()
    assert done["created"]["terms"] == 1
    new = next(p["id"] for p in client.get("/api/projects").json() if p["name"] == "Evidencia")
    [row] = client.get("/api/terms", params={"project": new}).json()
    assert (row["tgt_context"], row["evidence"]) == ("Il contratto è firmato.", evidence)


def test_import_reports_a_term_that_differs_and_keeps_the_existing_one(client):
    pid = project(client, "Conflicto")
    term(client, pid, status="approved")
    data = export_zip(client, pid)
    tid = client.get("/api/terms", params={"project": pid}).json()[0]["id"]
    client.patch(f"/api/terms/{tid}", json={"status": "admitted"})
    rep = client.post("/api/import", data={"dry_run": "false", "annotate": "false"},
                      files={"file": ("p.zip", data)}).json()
    assert rep["existing"]["terms"] == 1
    assert any(c["kind"] == "term" and "admitted" in c["message"] for c in rep["conflicts"])
    assert client.get("/api/terms", params={"project": pid}).json()[0]["status"] == "admitted"


def post_payload(client, payload, dry_run=False):
    r = client.post("/api/import", data={"dry_run": str(dry_run).lower(), "annotate": "false"},
                    files={"file": ("p.json", json.dumps(payload).encode())})
    assert r.status_code == 200, r.text
    return r.json()


def v2(projects=(), corpora=(), documents=(), terms=(), rejections=()):
    return {"format": "corpora-export", "format_version": 2, "projects": list(projects), "corpora": list(corpora),
            "documents": list(documents), "terms": list(terms), "rejections": list(rejections)}


def pair_payload(name, src="es", tgt="it", text=ES_TEXT):
    """A one-project payload: `name` src -> tgt with both sides and one document in the source side."""
    return v2(projects=[{"ref": 1, "name": name, "src_lang": src, "tgt_lang": tgt}],
              corpora=[{"ref": 1, "name": f"{name} · source", "lang": src, "role": "source", "project_ref": 1},
                       {"ref": 2, "name": f"{name} · target", "lang": tgt, "role": "target", "project_ref": 1}],
              documents=[{"ref": 1, "corpus_ref": 1, "title": "d", "text": text}])


def projects_named(client, prefix):
    return {p["name"]: p for p in client.get("/api/projects").json() if p["name"].startswith(prefix)}


def test_export_carries_the_pair_and_the_roles(client):
    p = make_project(client, "it", "es")
    payload = json.loads(zipfile.ZipFile(io.BytesIO(export_zip(client, p["id"]))).read("data.json"))
    assert payload["format_version"] == backup.FORMAT_VERSION == 2
    assert [(x["src_lang"], x["tgt_lang"]) for x in payload["projects"]] == [("it", "es")]
    assert {c["role"]: c["lang"] for c in payload["corpora"]} == {"source": "it", "target": "es"}


def test_same_name_and_pair_merges_into_the_sides(client):
    p = make_project(client, name="Fusión")
    rep = post_payload(client, pair_payload("Fusión"))
    assert rep["created"]["projects"] == 0 and rep["created"]["corpora"] == 0
    assert rep["existing"]["projects"] == 1 and rep["existing"]["corpora"] == 2
    assert rep["created"]["documents"] == 1
    assert len(client.get(f"/api/corpora/{p['source_corpus_id']}/documents").json()) == 1
    assert list(projects_named(client, "Fusión")) == ["Fusión"]


def test_same_name_other_pair_gets_a_numbered_project(client):
    make_project(client, name="Par")
    rep = post_payload(client, pair_payload("Par", "it", "es", IT_TEXT))
    assert rep["created"]["projects"] == 1 and rep["created"]["corpora"] == 2
    made = projects_named(client, "Par")
    assert (made["Par (2)"]["src_lang"], made["Par (2)"]["tgt_lang"]) == ("it", "es")
    assert made["Par (2)"]["source_docs"] == 1
    again = post_payload(client, pair_payload("Par", "it", "es", IT_TEXT))       # the same file merges into (2)
    assert again["created"]["projects"] == 0 and again["existing"]["documents"] == 1
    assert set(projects_named(client, "Par")) == {"Par", "Par (2)"}


def test_a_trashed_project_never_receives_imported_data(client):
    p = make_project(client, name="Papelera")
    client.delete(f"/api/projects/{p['id']}")
    rep = post_payload(client, pair_payload("Papelera"))
    assert rep["created"]["projects"] == 1
    assert list(projects_named(client, "Papelera")) == ["Papelera (2)"]
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents WHERE corpus_id=?",
                            (p["source_corpus_id"],)).fetchone()[0] == 0


def test_a_project_without_a_valid_pair_is_rejected_with_its_corpora(client):
    for src, tgt in (("", ""), ("es", "es"), ("es", "xx")):
        payload = pair_payload(f"Sin par {src}{tgt}", src, tgt)
        rep = post_payload(client, payload, dry_run=True)
        assert rep["created"]["projects"] == 0 and rep["created"]["documents"] == 0
        assert any(c["kind"] == "project" and "pair" in c["message"] for c in rep["conflicts"])


def test_a_corpus_needs_a_role_and_the_language_of_its_side(client):
    payload = pair_payload("Roles")
    payload["corpora"] += [{"ref": 3, "name": "no role", "lang": "es", "project_ref": 1},
                           {"ref": 4, "name": "wrong lang", "lang": "it", "role": "source", "project_ref": 1},
                           {"ref": 5, "name": "no project", "lang": "es", "role": "source"}]
    payload["documents"] += [{"ref": n, "corpus_ref": n, "title": f"d{n}", "text": IT_TEXT} for n in (3, 4, 5)]
    rep = post_payload(client, payload)
    assert rep["created"]["corpora"] == 2 and rep["created"]["documents"] == 1
    assert sum(c["kind"] == "corpus" for c in rep["conflicts"]) == 3
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE name IN ('no role','wrong lang','no project')"
                            ).fetchone()[0] == 0


def test_terms_take_the_pair_of_their_project(client):
    payload = pair_payload("Términos")
    payload["terms"] = [{"project_ref": 1, "src_term": "plazo", "tgt_term": "termine", "status": "approved"},
                        {"project_ref": 1, "src_lang": "it", "tgt_lang": "es", "src_term": "x", "tgt_term": "y"},
                        {"project_ref": 1, "src_lang": "es", "tgt_lang": "it", "src_term": "a", "tgt_term": "b"}]
    rep = post_payload(client, payload)
    assert rep["created"]["terms"] == 2 and rep["rejected"] == 1
    assert any(c["kind"] == "term" and "pair" in c["message"] for c in rep["conflicts"])
    pid = projects_named(client, "Términos")["Términos"]["id"]
    assert {(t["src_lang"], t["tgt_lang"]) for t in client.get("/api/terms", params={"project": pid}).json()} \
        == {("es", "it")}


def test_an_export_from_an_older_version_is_refused(client):
    old = {**pair_payload("Antiguo"), "format_version": 1}
    r = client.post("/api/import", files={"file": ("p.json", json.dumps(old).encode())})
    assert r.status_code == 400 and "older version of Corpora" in r.json()["detail"]
    with db.session() as conn, pytest.raises(backup.BackupError, match="older version of Corpora"):
        backup.import_payload(conn, old)


def test_database_backup_has_a_consistent_sqlite_copy_and_excludes_the_trash(client, tmp_path):
    cid = make_corpus(client, "es", "in-backup")
    add(client, cid, ES_TEXT)
    gone = make_project(client)
    trashed = gone["source_corpus_id"]
    add(client, trashed, ES_TEXT)
    term(client, gone["id"])
    name = {c["id"]: c["name"] for c in client.get("/api/corpora").json()}
    client.delete(f"/api/projects/{gone['id']}")
    r = client.get("/api/backup")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert set(z.namelist()) == {"manifest.json", "data.json", "corpus.db"}
    z.extract("corpus.db", tmp_path)
    copy = db.connect(str(tmp_path / "corpus.db"))
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert copy.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert copy.execute("SELECT COUNT(*) FROM tokens").fetchone()[0] > 0
    copy.close()
    payload = json.loads(z.read("data.json"))
    assert name[cid] in {c["name"] for c in payload["corpora"]}
    assert name[trashed] not in {c["name"] for c in payload["corpora"]}
    assert gone["id"] not in {p["ref"] for p in payload["projects"]}
    assert payload["terms"] == []
    assert json.loads(z.read("manifest.json"))["counts"]["corpora"] == len(payload["corpora"])
    assert client.get("/api/backup", params={"include_sqlite": False}).content[:2] == b"PK"


# --------------------------------------------------------------------------- hostile files
def zipped(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in members.items():
            z.writestr(name, content)
    return buf.getvalue()


@pytest.mark.parametrize("name", ["../evil.txt", "/etc/passwd", "a/../../b", "..\\x", "C:\\x"])
def test_unsafe_member_names_reject_the_file(client, name):
    data = zipped({"data.json": b"{}", name: b"x"})
    r = client.post("/api/import", files={"file": ("p.zip", data)})
    assert r.status_code == 400 and "Unsafe" in r.text


def test_oversized_and_malformed_files_are_rejected(client, monkeypatch):
    assert client.post("/api/import", files={"file": ("p.zip", b"PKnot a zip")}).status_code == 400
    assert client.post("/api/import", files={"file": ("p.json", b"[1,2")}).status_code == 400
    assert client.post("/api/import", files={"file": ("p.json", b'{"format":"other"}')}).status_code == 400
    assert client.post("/api/import", files={"file": ("p.zip", zipped({"x.txt": b"a"}))}).status_code == 400
    assert client.post("/api/import", files={"file": ("p.json", json.dumps(
        {"format": "corpora-export", "format_version": 99}).encode())}).status_code == 400
    monkeypatch.setattr(backup, "MAX_JSON_BYTES", 1000)               # a zip bomb: tiny file, huge member
    bomb = zipped({"data.json": b" " * 100_000})
    assert len(bomb) < 1000
    assert client.post("/api/import", files={"file": ("p.zip", bomb)}).status_code == 413
    monkeypatch.setattr(backup, "MAX_BACKUP_BYTES", 10)
    assert client.post("/api/import", files={"file": ("p.json", b"x" * 50)}).status_code == 413


def test_invalid_records_are_reported_not_stored(client):
    payload = v2(projects=[{"ref": 1, "name": "", "src_lang": "es", "tgt_lang": "it"},
                           {"ref": 2, "name": "Hostil", "src_lang": "es", "tgt_lang": "it"}],
                 corpora=[{"ref": 1, "name": "bad lang", "lang": "fr", "role": "target", "project_ref": 2},
                          {"ref": 2, "name": "ok", "lang": "es", "role": "source", "project_ref": 2}],
                 documents=[{"ref": 1, "corpus_ref": 2, "title": "t", "text": ES_TEXT, "doc_date": "31/12/2024"},
                            {"ref": 2, "corpus_ref": 1, "title": "orphan", "text": ES_TEXT},
                            {"ref": 3, "corpus_ref": 2, "title": "fine", "text": ES_TEXT, "tags": ["a"]}],
                 terms=[{"src_lang": "es", "tgt_lang": "es", "src_term": "a", "tgt_term": "b", "project_ref": 2},
                        {"src_lang": "es", "src_term": "x" * 500, "project_ref": 2},
                        {"src_lang": "es", "tgt_lang": "it", "src_term": "ok", "project_ref": 2}])
    rep = post_payload(client, payload)
    assert rep["created"]["documents"] == 1 and rep["created"]["corpora"] == 2
    assert rep["created"]["terms"] == 1 and rep["rejected"] == 6
    assert {c["kind"] for c in rep["conflicts"]} >= {"project", "corpus", "document", "term"}


def test_a_restored_url_document_gets_its_host(client):
    payload = v2(projects=[{"ref": 1, "name": "Hosts", "src_lang": "es", "tgt_lang": "it"}],
                 corpora=[{"ref": 1, "name": "hosts es", "lang": "es", "role": "source", "project_ref": 1}],
                 documents=[{"ref": 1, "corpus_ref": 1, "title": "page", "text": ES_TEXT, "kind": "url",
                             "source": "https://News.Example.com:8443/a/b"},
                            {"ref": 2, "corpus_ref": 1, "title": "file", "text": IT_TEXT, "kind": "file",
                             "source": "https://example.com/x.pdf"}])
    rep = client.post("/api/import", data={"dry_run": "false", "annotate": "false"},
                      files={"file": ("p.json", json.dumps(payload).encode())}).json()
    assert rep["created"]["documents"] == 2
    with db.session() as conn:
        rows = dict(conn.execute("SELECT d.title, d.host FROM documents d JOIN corpora c ON c.id = d.corpus_id "
                                 "WHERE c.name = 'Hosts · source'").fetchall())
    assert rows == {"page": "news.example.com", "file": ""}


def test_v9_database_upgrades_to_v10_keeping_everything_visible(tmp_path, monkeypatch):
    stop_at(monkeypatch, 16)                                   # v17 clears working data
    conn = db.connect(str(tmp_path / "v9.db"))
    conn.executescript("".join(sql for v, sql in db.MIGRATIONS if v <= 9) + "PRAGMA user_version = 9;")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('c', 'es')")
    conn.execute("INSERT INTO documents (corpus_id,title,text,text_hash) VALUES (1,'d','t','h')")
    conn.execute("INSERT INTO terms (src_lang,tgt_lang,src_term) VALUES ('es','it','x')")
    conn.commit()
    assert db.migrate(conn, backup_path=str(tmp_path / "v9.bak")) == db.SCHEMA_VERSION
    for table in ("corpora", "documents", "terms"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE deleted_at IS NULL").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0
    assert (tmp_path / "v9.bak").exists()                       # the pre-migration backup is still made
    assert trash.retention_days(conn) == trash.DEFAULT_DAYS


def test_import_rejects_only_the_corpus_in_an_unregistered_language(client):
    payload = pair_payload("Klingon")
    payload["corpora"].append({"ref": 3, "name": "klingon", "lang": "xx", "is_reference": True})
    rep = client.post("/api/import", data={"dry_run": "true", "annotate": "false"},
                      files={"file": ("p.json", json.dumps(payload).encode())}).json()
    assert rep["created"]["corpora"] == 2 and rep["created"]["documents"] == 1 and rep["rejected"] == 1
    msg = next(c["message"] for c in rep["conflicts"] if c["kind"] == "corpus")
    assert "“xx”" in msg and "Languages screen" in msg


def test_restoring_terms_builds_the_concept_index_once(client, monkeypatch):
    pid = project(client)
    for n in range(5):
        term(client, pid, src_term=f"término{n}", tgt_term=f"termine{n}")
    term(client, pid, src_term="paredes", tgt_term="parete")
    term(client, pid, src_term="pared", tgt_term="muro")
    data = export_zip(client, pid)
    wipe_project(client, pid)
    from corpora.terms import termbase
    calls = []
    real = termbase.concept_index
    monkeypatch.setattr(termbase, "concept_index", lambda *a, **k: calls.append(a[1:]) or real(*a, **k))
    done = client.post("/api/import", data={"dry_run": "false", "annotate": "false"},
                       files={"file": ("p.zip", data)}).json()
    assert done["created"]["terms"] == 7
    assert len(calls) == 1
    with db.session() as conn:
        rows = conn.execute("SELECT src_term, concept_id FROM terms WHERE src_term IN ('pared', 'paredes') "
                            "AND deleted_at IS NULL").fetchall()
    assert len({r["concept_id"] for r in rows}) == 1


def test_a_backup_cannot_add_dropped_words_outside_the_project_pair(client):
    with languages._session() as conn:           # a third language set up, but not one of this project's
        conn.execute("INSERT OR IGNORE INTO languages (code,name,model_size,tesseract,added) VALUES "
                     "('en','English',NULL,'eng','2000-01-01 00:00:02')")
    languages._invalidate()
    name = f"Stop {uuid.uuid4().hex[:8]}"
    payload = v2(projects=[{"ref": 1, "name": name, "src_lang": "es", "tgt_lang": "it"}],
                 rejections=[{"project_ref": 1, "lang": x, "term": f"palabra {x}"} for x in ("es", "it", "en")])
    rep = post_payload(client, payload)
    with languages._session() as conn:
        conn.execute("DELETE FROM languages WHERE code='en'")
    languages._invalidate()
    assert rep["created"]["rejections"] == 2 and rep["rejected"] == 1


def test_a_numbered_project_name_stays_within_the_limit(client):
    name = f"{uuid.uuid4().hex} " + "n" * 87                 # 120 characters
    assert len(name) == 120
    make_project(client, name=name)
    with db.session() as conn:
        made = backup._place_project(conn, backup._Report(), name, "", "es", "en")     # same name, another pair
        stored = conn.execute("SELECT name FROM projects WHERE id=?", (made["id"],)).fetchone()[0]
    assert stored.endswith(" (2)") and len(stored) == 120
