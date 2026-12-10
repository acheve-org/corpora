"""Synonyms: joining concepts into one, separating a term again and undoing a join."""
import csv
import io

from corpora import db
from tests.test_api import make_project
from tests.test_translations import rows_of, term


def post(client, project_id, path, **body):
    return client.post(f"/api/projects/{project_id}/translations/{path}", json=body)


def concepts(client, project_id) -> dict[str, int]:
    return {r["src_term"]: r["concept_id"] for r in rows_of(client, project_id)}


def test_join_pools_rows_and_keeps_the_strongest_status(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="alloggio", status="approved")["concept_id"]
    b = term(client, p["id"], "domicilio", tgt_term="Alloggio", status="forbidden")["concept_id"]
    r = post(client, p["id"], f"{a}/join", concept_ids=[b])
    assert r.status_code == 200, r.text
    assert concepts(client, p["id"]) == {"vivienda": a, "domicilio": a}
    assert {x["status"] for x in rows_of(client, p["id"])} == {"approved"}
    assert [c["status"] for c in r.json()["clashes"]] == ["approved"]

    assert post(client, p["id"], "restore", rows=r.json()["undo"]).status_code == 204
    assert concepts(client, p["id"]) == {"vivienda": a, "domicilio": b}
    assert {x["src_term"]: x["status"] for x in rows_of(client, p["id"])}["domicilio"] == "forbidden"


def test_undo_does_not_swallow_a_term_added_after_the_join(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    b = term(client, p["id"], "domicilio")["concept_id"]
    undo = post(client, p["id"], f"{a}/join", concept_ids=[b]).json()["undo"]
    assert term(client, p["id"], "ancla")["concept_id"] == b          # the freed id is reused
    assert post(client, p["id"], "restore", rows=undo).status_code == 204
    after = concepts(client, p["id"])
    assert len(set(after.values())) == 3


def test_undo_keeps_a_row_whose_status_alone_changed_with_its_concept(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="alloggio", status="admitted")["concept_id"]
    term(client, p["id"], "morada", tgt_term="dimora", concept_id=a)      # not changed by the join
    b = term(client, p["id"], "domicilio", tgt_term="alloggio", status="forbidden")["concept_id"]
    undo = post(client, p["id"], f"{a}/join", concept_ids=[b]).json()["undo"]

    assert post(client, p["id"], "restore", rows=undo).status_code == 204

    assert concepts(client, p["id"]) == {"vivienda": a, "morada": a, "domicilio": b}
    assert {x["src_term"]: x["status"] for x in rows_of(client, p["id"])}["vivienda"] == "admitted"


def test_join_takes_trashed_rows_along_and_undo_returns_them(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    b = term(client, p["id"], "domicilio", tgt_term="domicilio")["concept_id"]
    gone = term(client, p["id"], "domicilio", tgt_term="recapito")["id"]
    assert client.delete(f"/api/terms/{gone}").status_code == 204

    undo = post(client, p["id"], f"{a}/join", concept_ids=[b]).json()["undo"]
    assert gone in [r["id"] for r in undo]
    assert post(client, p["id"], "restore", rows=undo).status_code == 204

    assert concepts(client, p["id"]) == {"vivienda": a, "domicilio": b}


def test_unknown_concepts_and_rows_of_another_project_are_refused(client):
    p = make_project(client)
    other = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    foreign = term(client, other["id"], "domicilio")

    assert post(client, p["id"], f"{a}/join", concept_ids=[foreign["concept_id"]]).status_code == 404
    assert post(client, p["id"], f"{foreign['concept_id']}/join", concept_ids=[a]).status_code == 404
    assert post(client, p["id"], f"{foreign['concept_id']}/synonyms", src_term="morada").status_code == 404
    assert post(client, p["id"], f"{foreign['concept_id']}/separate", src_term="domicilio").status_code == 404
    row = {"id": foreign["id"], "concept_id": a, "status": "candidate", "joined_status": "candidate"}
    assert post(client, p["id"], "restore", rows=[row]).status_code == 400
    assert concepts(client, other["id"]) == {"domicilio": foreign["concept_id"]}


def test_add_synonym_joins_an_existing_term_or_creates_it(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    term(client, p["id"], "domicilio", tgt_term="domicilio")
    assert post(client, p["id"], f"{a}/synonyms", src_term="domicilios").json()["added_id"] is None
    assert post(client, p["id"], f"{a}/synonyms", src_term="morada").json()["added_id"] is not None
    assert set(concepts(client, p["id"]).values()) == {a}
    again = post(client, p["id"], f"{a}/synonyms", src_term="morada")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "synonym_exists"
    assert post(client, p["id"], f"{a}/synonyms", src_term="  ").status_code == 400


def test_separate_takes_the_terms_own_translations(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="abitazione")["concept_id"]
    term(client, p["id"], "domicilio", tgt_term="domicilio", concept_id=a)
    new = post(client, p["id"], f"{a}/separate", src_term="domicilio").json()["concept_id"]
    assert new != a and concepts(client, p["id"]) == {"vivienda": a, "domicilio": new}
    last = post(client, p["id"], f"{a}/separate", src_term="vivienda")
    assert last.status_code == 409 and last.json()["detail"]["code"] == "one_term"
    assert post(client, p["id"], f"{a}/separate", src_term="ancla").status_code == 404


def test_undo_keeps_a_status_set_after_the_join(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="alloggio", status="approved")["concept_id"]
    changed = term(client, p["id"], "domicilio", tgt_term="alloggio", status="forbidden")
    untouched = term(client, p["id"], "morada", tgt_term="dimora")
    undo = post(client, p["id"], f"{a}/join",
                concept_ids=[changed["concept_id"], untouched["concept_id"]]).json()["undo"]
    for row in (changed, untouched):
        r = client.patch(f"/api/projects/{p['id']}/translations/{a}/candidates/{row['id']}",
                         json={"status": "superseded"})
        assert r.status_code == 200, r.text

    assert post(client, p["id"], "restore", rows=undo).status_code == 204

    assert concepts(client, p["id"]) == {"vivienda": a, "domicilio": changed["concept_id"],
                                         "morada": untouched["concept_id"]}
    assert {x["src_term"]: x["status"] for x in rows_of(client, p["id"])} == {
        "vivienda": "superseded", "domicilio": "superseded", "morada": "superseded"}


def test_undo_skips_a_row_that_is_gone(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda")["concept_id"]
    gone = term(client, p["id"], "domicilio")
    kept = term(client, p["id"], "morada")
    undo = post(client, p["id"], f"{a}/join",
                concept_ids=[gone["concept_id"], kept["concept_id"]]).json()["undo"]
    with db.session() as conn:
        conn.execute("DELETE FROM terms WHERE id=?", (gone["id"],))

    assert post(client, p["id"], "restore", rows=undo).status_code == 204

    assert concepts(client, p["id"]) == {"vivienda": a, "morada": kept["concept_id"]}


def sources(client, project_id) -> dict[str, int]:
    """Translation -> concept, of the rows that have one."""
    return {r["tgt_term"]: r["concept_id"] for r in rows_of(client, project_id) if r["tgt_term"]}


def test_undo_takes_back_translations_added_to_a_returning_term(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="abitazione")["concept_id"]
    b = term(client, p["id"], "domicilio", tgt_term="domicilio")["concept_id"]
    undo = post(client, p["id"], f"{a}/join", concept_ids=[b]).json()["undo"]
    term(client, p["id"], "domicilios", tgt_term="recapito", concept_id=a)
    trashed = term(client, p["id"], "domicilio", tgt_term="residenza", concept_id=a)["id"]
    assert client.delete(f"/api/terms/{trashed}").status_code == 204
    term(client, p["id"], "vivienda", tgt_term="alloggio", concept_id=a)

    assert post(client, p["id"], "restore", rows=undo).status_code == 204

    assert sources(client, p["id"]) == {"abitazione": a, "alloggio": a, "domicilio": b, "recapito": b}
    with db.session() as conn:
        assert conn.execute("SELECT concept_id FROM terms WHERE id=?", (trashed,)).fetchone()[0] == b


def test_undo_leaves_a_term_the_joined_concept_already_had(client):
    p = make_project(client)
    a = term(client, p["id"], "vivienda", tgt_term="abitazione")["concept_id"]
    b = term(client, p["id"], "domicilio", tgt_term="domicilio")["concept_id"]
    term(client, p["id"], "domicilio", tgt_term="dimora", concept_id=a)
    undo = post(client, p["id"], f"{a}/join", concept_ids=[b]).json()["undo"]
    term(client, p["id"], "domicilio", tgt_term="recapito", concept_id=a)

    assert post(client, p["id"], "restore", rows=undo).status_code == 204

    assert sources(client, p["id"]) == {"abitazione": a, "dimora": a, "recapito": a, "domicilio": b}


def test_export_gives_every_pair_the_strongest_status_of_its_translation(client):
    p = make_project(client)
    concept = term(client, p["id"], "vivienda", tgt_term="alloggio", status="approved")["concept_id"]
    other = term(client, p["id"], "domicilio", tgt_term="Alloggio", concept_id=concept)["id"]
    with db.session() as conn:          # as stored pairs can disagree: an import, an older termbase
        conn.execute("UPDATE terms SET status='candidate' WHERE id=?", (other,))

    body = client.get("/api/terms/export", params={"format": "csv", "project": str(p["id"])}).text

    got = {r["Source term"]: r["Status"] for r in csv.DictReader(io.StringIO(body.lstrip("\ufeff")))}
    assert got == {"vivienda": "approved", "domicilio": "approved"}
