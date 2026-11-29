"""The Translations bench: the worklist of a project's concepts."""
from tests.test_api import add, make_project, wait_for_jobs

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


def test_source_hits_count_a_term_saved_in_an_inflected_form(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    term(client, p["id"], "hamacas")

    [item] = worklist(client, p["id"])["items"]

    assert item["source_hits"] == 3


def test_source_hits_read_a_star_as_a_letter_not_a_wildcard(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    term(client, p["id"], "hamac*")

    [item] = worklist(client, p["id"])["items"]

    assert item["source_hits"] == 0


# --------------------------------------------------------------------------- comparing candidates
# Test words lemmatise as expected with it_core_news_sm in context and alone (lower-cased): "moschettoni" ->
# "moschettone". (The plan's "portaledges" stays "portaledges" and "amaca" alone becomes "amaco" with sm.)
TARGET_DOCS = [
    "Il moschettone è chiuso. Ho comprato un moschettone nuovo.\n"
    "Il moschettone tiene la corda. Porto due moschettoni in montagna.",
    "Porto una sedia al campo.",
]
IT_BASE_SENTENCES = [
    "La sedia è comoda.",
    "Una sedia in cucina e una sedia in giardino.",
    "Il bambino cerca la sua sedia.",
    "La riunione è finita tardi.",
    "Abbiamo comprato una sedia nuova per lo studio.",
    "Il treno parte domani mattina.",
]


def compare(client, project_id, candidates) -> list[dict]:
    r = client.post(f"/api/projects/{project_id}/compare", json={"candidates": candidates})
    assert r.status_code == 200, r.text
    return r.json()["rows"]


def target_project(client) -> dict:
    p = make_project(client)
    for i, text in enumerate(TARGET_DOCS):
        assert add(client, p["target_corpus_id"], text, title=f"doc {i}").status_code == 201
    return p


def it_base_corpus(client, sentences=IT_BASE_SENTENCES) -> int:
    ref = client.post("/api/references", json={"lang": "it"})
    assert ref.status_code == 201, ref.text
    text = "\n".join(f"{i}\t{s}" for i, s in enumerate(sentences, 1)).encode()
    files = [("files", ("ita_news-sentences.txt", text, "text/plain"))]
    res = client.post(f"/api/corpora/{ref.json()['id']}/upload", params={"sentences": True}, files=files)
    assert res.status_code == 202 and res.json()[0]["ok"]
    assert all(j["status"] == "done" for j in wait_for_jobs(client, ref.json()["id"]))
    return ref.json()["id"]


def test_compare_counts_inflected_forms_and_shares(client):
    p = target_project(client)
    size = next(c["tokens"] for c in client.get("/api/corpora").json() if c["id"] == p["target_corpus_id"])

    rows = compare(client, p["id"], ["Moschettoni", "sedia", "tenda pensile"])

    assert [r["candidate"] for r in rows] == ["Moschettoni", "sedia", "tenda pensile"]
    assert rows[0]["base_form"] == "moschettone" and rows[0]["hits"] == 4 and rows[0]["docs"] == 1
    assert rows[1]["hits"] == 1 and rows[2]["hits"] == 0 and rows[2]["domain"] == "not found"
    assert rows[0]["share"] == 0.8 and rows[1]["share"] == 0.2 and rows[2]["share"] == 0
    assert all(r["total_docs"] == 2 for r in rows)
    assert rows[0]["per_million"] == round(4e6 / size, 1)


def test_compare_without_base_corpus_says_so(client):
    p = target_project(client)

    rows = compare(client, p["id"], ["moschettone", "tenda"])

    assert rows[0]["domain"] == "no base corpus" and rows[1]["domain"] == "not found"


def test_compare_with_an_empty_base_corpus_says_there_is_none(client):
    p = target_project(client)
    assert client.post("/api/references", json={"lang": "it"}).status_code == 201

    [row] = compare(client, p["id"], ["moschettone"])

    assert row["domain"] == "no base corpus"


def test_compare_domain_vs_general(client):
    p = target_project(client)
    it_base_corpus(client)

    rows = compare(client, p["id"], ["moschettone", "sedia"])

    assert [r["domain"] for r in rows] == ["domain", "general"]


def test_compare_reads_a_star_as_a_letter_not_a_wildcard(client):
    p = target_project(client)

    [row] = compare(client, p["id"], ["moschett*"])

    assert row["hits"] == 0 and row["domain"] == "not found"


def test_compare_validates_input(client):
    p = target_project(client)
    post = lambda c: client.post(f"/api/projects/{p['id']}/compare", json={"candidates": c})  # noqa: E731
    assert post([]).status_code == 422
    assert post([f"w{i}" for i in range(11)]).status_code == 422
    assert post(["  "]).status_code == 422
    assert post(["x" * 201]).status_code == 422
    assert post(["x" * 200]).status_code == 200


def test_compare_of_a_trashed_project_is_404(client):
    p = make_project(client)
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.post(f"/api/projects/{p['id']}/compare", json={"candidates": ["x"]}).status_code == 404


def test_compare_searches_the_candidate_as_written_before_its_base_form(client):
    p = make_project(client)
    assert add(client, p["target_corpus_id"], "Apri la porta. Porto la sedia e portiamo la corda.").status_code == 201

    [row] = compare(client, p["id"], ["porta"])      # alone, sm lemmatises "porta" as the verb "portare"

    assert row["hits"] == 1 and row["base_form"] == "porta"
