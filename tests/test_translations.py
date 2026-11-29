"""The Translations bench: the worklist of a project's concepts."""
from tests.test_api import add, make_project

SOURCE_TEXT = (
    "La hamaca cuelga del árbol. Compré una hamaca nueva para el jardín.\n"
    "La reunión fue larga. Dormimos en la hamaca toda la tarde."
)


def term(client, project_id, src_term, **fields) -> dict:
    r = client.post("/api/terms", json={"project_id": project_id, "src_term": src_term, **fields})
    assert r.status_code == 201, r.text
    return r.json()


def worklist(client, project_id, **params):
    r = client.get(f"/api/projects/{project_id}/translations", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_worklist_orders_by_source_frequency_and_counts_progress(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    term(client, p["id"], "hamaca")
    term(client, p["id"], "reunión", tgt_term="sosta", status="approved")

    open_ = worklist(client, p["id"])
    all_ = worklist(client, p["id"], filter="all")

    assert open_["settled"] == 1 and open_["total"] == 2
    assert [i["src_term"] for i in open_["items"]] == ["hamaca"]
    assert open_["items"][0]["source_hits"] == 3 and open_["items"][0]["candidates"] == 0
    assert open_["items"][0]["source_docs"] == 1 and open_["items"][0]["settled"] is False
    assert [i["src_term"] for i in all_["items"]] == ["hamaca", "reunión"]
    assert all_["settled"] == 1 and all_["total"] == 2
    reunion = all_["items"][1]
    assert reunion["source_hits"] == 1 and reunion["candidates"] == 1 and reunion["settled"] is True


def test_worklist_counts_distinct_candidates_and_ties_by_source_term(client):
    p = make_project(client)
    concept = term(client, p["id"], "Vela", tgt_term="vela")["concept_id"]
    term(client, p["id"], "candil", tgt_term="Vela", concept_id=concept)    # same candidate, other case
    term(client, p["id"], "Vela", tgt_term="candela", concept_id=concept)
    term(client, p["id"], "ancla")

    items = worklist(client, p["id"])["items"]

    assert [i["src_term"] for i in items] == ["ancla", "Vela"]      # no hits: by source term, any case
    assert items[1]["synonyms"] == ["candil"]
    assert items[1]["candidates"] == 2 and items[1]["source_hits"] == 0 and items[1]["source_docs"] == 0


def test_worklist_lists_synonyms_once(client):
    p = make_project(client)
    concept = term(client, p["id"], "vivienda", pos="noun", src_gender="feminine")["concept_id"]
    term(client, p["id"], "domicilio", concept_id=concept)
    term(client, p["id"], "domicilio", tgt_term="domicilio", concept_id=concept)

    data = worklist(client, p["id"])

    assert data["total"] == 1
    [item] = data["items"]
    assert item["concept_id"] == concept and item["src_term"] == "vivienda"
    assert item["synonyms"] == ["domicilio"]
    assert item["pos"] == "noun" and item["src_gender"] == "feminine"


def test_worklist_ignores_trashed_terms(client):
    p = make_project(client)
    term(client, p["id"], "ancla")
    gone = term(client, p["id"], "vela")
    assert client.delete(f"/api/terms/{gone['id']}").status_code in (200, 204)

    data = worklist(client, p["id"], filter="all")

    assert data["total"] == 1 and [i["src_term"] for i in data["items"]] == ["ancla"]


def test_worklist_of_a_trashed_project_is_404(client):
    p = make_project(client)
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.get(f"/api/projects/{p['id']}/translations").status_code == 404


def test_worklist_rejects_unknown_filter(client):
    p = make_project(client)
    assert client.get(f"/api/projects/{p['id']}/translations", params={"filter": "settled"}).status_code == 422


def test_source_hits_of_a_multi_word_term_are_phrase_matches_on_lemmas(client):
    p = make_project(client)
    text = "Alquilamos una casa rural. Las casas rurales son caras. Una casa grande y rural."
    assert add(client, p["source_corpus_id"], text).status_code == 201
    term(client, p["id"], "casa rural")

    [item] = worklist(client, p["id"])["items"]

    assert item["source_hits"] == 2 and item["source_docs"] == 1
