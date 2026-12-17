"""The translations of the termbase: the worklist of a project's concepts, comparing candidates and saving them."""
import datetime

from tests.helpers import add, make_project, wait_for_jobs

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


def test_progress_counts_like_the_worklist_without_searching(client, monkeypatch):
    from corpora import translations
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    term(client, p["id"], "hamaca")
    term(client, p["id"], "reunión", tgt_term="sosta", status="approved")
    full = worklist(client, p["id"])

    def no_search(*_args, **_kwargs):
        raise AssertionError("progress searched the Source corpus")
    monkeypatch.setattr(translations, "concept_source_hits", no_search)
    monkeypatch.setattr(translations, "_source_search", no_search)
    r = client.get(f"/api/projects/{p['id']}/translations/progress")

    assert r.status_code == 200, r.text
    assert (r.json()["settled"], r.json()["total"]) == (full["settled"], full["total"])
    assert r.json() == {"settled": 1, "total": 2, "used": ["sosta"]}


def test_entries_names_every_concept_without_searching(client, monkeypatch):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "hamaca")["concept_id"]
    term(client, p["id"], "coy", concept_id=concept)
    term(client, p["id"], "reunión", tgt_term="sosta", status="approved")

    def no_search(*args, **kwargs):
        raise AssertionError("entries searched a corpus")
    monkeypatch.setattr("corpora.analysis.search", no_search)

    r = client.get(f"/api/projects/{p['id']}/translations/entries")

    assert r.status_code == 200, r.text
    hamaca, reunion = r.json()["items"]
    assert hamaca["concept_id"] == concept and hamaca["src_term"] == "hamaca"
    assert hamaca["synonyms"] == ["coy"] and hamaca["settled"] is False
    assert reunion["src_term"] == "reunión" and reunion["settled"] is True
    assert "source_hits" not in hamaca


def test_progress_lists_each_translation_in_use_once_in_lower_case(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="Branda")["concept_id"]
    term(client, p["id"], "chinchorro", tgt_term="branda", concept_id=concept)
    term(client, p["id"], "vela", tgt_term="Èlica")
    term(client, p["id"], "ancla")
    gone = term(client, p["id"], "cuerda", tgt_term="corda")
    assert client.delete(f"/api/terms/{gone['id']}").status_code == 204

    assert client.get(f"/api/projects/{p['id']}/translations/progress").json()["used"] == ["branda", "èlica"]


def test_progress_of_a_trashed_project_is_404(client):
    p = make_project(client)
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.get(f"/api/projects/{p['id']}/translations/progress").status_code == 404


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
    assert rows[0]["base_per_million"] is None and rows[1]["base_per_million"] is None


def test_compare_with_an_empty_base_corpus_says_there_is_none(client):
    p = target_project(client)
    assert client.post("/api/references", json={"lang": "it"}).status_code == 201

    [row] = compare(client, p["id"], ["moschettone"])

    assert row["domain"] == "no base corpus"


def test_compare_domain_vs_general(client):
    p = target_project(client)
    base_id = it_base_corpus(client)

    rows = compare(client, p["id"], ["moschettone", "sedia"])

    assert [r["domain"] for r in rows] == ["domain", "general"]
    size = next(c["tokens"] for c in client.get("/api/references").json() if c["id"] == base_id)
    # IT_BASE_SENTENCES has no "moschettone" and five "sedia".
    assert rows[0]["base_per_million"] == 0
    assert rows[1]["base_per_million"] == round(5e6 / size, 2)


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


# Punctuation inside a term is part of the phrase: with it_core_news_sm "punto d'ancoraggio" tokenises as
# punto | d' | ancoraggio (lemma of d' is "di"), "big-wall" as big | - | wall, and "7c" is one non-alphabetic token.
CLIMB_TEXT = ("Ogni punto d'ancoraggio va controllato. Il big-wall richiede giorni. "
              "Una via di 7c è difficile. Un altro punto d'ancoraggio cede.")


def test_compare_finds_elided_hyphenated_and_alphanumeric_terms(client):
    p = make_project(client)
    assert add(client, p["target_corpus_id"], CLIMB_TEXT).status_code == 201

    rows = compare(client, p["id"], ["punto d'ancoraggio", "big-wall", "7c", "(big-wall)."])

    assert [r["hits"] for r in rows] == [2, 1, 1, 1]
    assert rows[0]["base_form"] == "punto di ancoraggio"   # the written "d'" is no lemma: the base form matches
    assert rows[1]["base_form"] == "big - wall" and rows[2]["base_form"] == "7c"
    assert rows[3]["base_form"] == "big - wall"            # outer punctuation is not part of the term


def test_source_hits_find_elided_hyphenated_and_alphanumeric_terms(client):
    p = make_project(client, src="it", tgt="es")
    assert add(client, p["source_corpus_id"], CLIMB_TEXT).status_code == 201
    for t in ("punto d'ancoraggio", "big-wall", "7c"):
        term(client, p["id"], t)

    hits = {i["src_term"]: i["source_hits"] for i in worklist(client, p["id"])["items"]}

    assert hits == {"punto d'ancoraggio": 2, "big-wall": 1, "7c": 1}


# --------------------------------------------------------------------------- candidates
def bench(client, project_id, concept_id) -> dict:
    r = client.get(f"/api/projects/{project_id}/translations/{concept_id}")
    assert r.status_code == 200, r.text
    return r.json()


def add_candidate(client, project_id, concept_id, text):
    return client.post(f"/api/projects/{project_id}/translations/{concept_id}/candidates", json={"candidate": text})


def set_status(client, project_id, concept_id, term_id, status):
    return client.patch(f"/api/projects/{project_id}/translations/{concept_id}/candidates/{term_id}",
                        json={"status": status})


def rows_of(client, project_id) -> list[dict]:
    return client.get("/api/terms", params={"project": project_id}).json()


def test_entry_header_uses_stored_context_else_a_source_example(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    hamaca = term(client, p["id"], "hamaca", pos="noun", src_gender="feminine")["concept_id"]
    term(client, p["id"], "chinchorro", concept_id=hamaca)
    stored = term(client, p["id"], "reunión", context="Una reunión breve.")["concept_id"]
    nothing = term(client, p["id"], "ancla")["concept_id"]

    head = bench(client, p["id"], hamaca)["entry"]

    assert head == {"concept_id": hamaca, "src_term": "hamaca", "synonyms": ["chinchorro"], "pos": "noun",
                    "src_gender": "feminine", "source_hits": 3, "source_docs": 1, "example": head["example"]}
    assert "hamaca" in head["example"].lower()
    assert bench(client, p["id"], stored)["entry"]["example"] == "Una reunión breve."
    assert bench(client, p["id"], nothing)["entry"]["example"] == ""
    assert bench(client, p["id"], nothing)["candidates"] == []
    assert client.get(f"/api/projects/{p['id']}/translations/999999").status_code == 404


def test_first_candidate_fills_the_empty_row(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]

    r = add_candidate(client, p["id"], concept, "  amaca ")

    assert r.status_code == 201, r.text
    assert r.json()["tgt_term"] == "amaca" and r.json()["status"] == "candidate"
    assert r.json()["evidence"]["hits"] == 0 and r.json()["evidence"]["domain"] == "not found"
    [row] = rows_of(client, p["id"])
    assert row["tgt_term"] == "amaca" and row["id"] == r.json()["id"]
    assert bench(client, p["id"], concept)["candidates"] == [r.json()]


def test_more_candidates_add_rows_and_limit_is_10(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]
    for i in range(10):
        assert add_candidate(client, p["id"], concept, f"amaca {i}").status_code == 201

    r = add_candidate(client, p["id"], concept, "amaca 10")

    assert r.status_code == 409
    assert r.json()["detail"] == {"message": "At most 10 candidates per entry", "code": "too_many_candidates"}
    rows = rows_of(client, p["id"])
    assert len(rows) == 10 and {x["src_term"] for x in rows} == {"hamaca"}
    assert {x["concept_id"] for x in rows} == {concept}
    assert [c["tgt_term"] for c in bench(client, p["id"], concept)["candidates"]] == [f"amaca {i}" for i in range(10)]
    assert add_candidate(client, p["id"], concept, "  ").status_code == 400


def test_duplicate_candidate_is_409(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="amaca")["concept_id"]

    r = add_candidate(client, p["id"], concept, "Amaca")

    assert r.status_code == 409
    assert r.json()["detail"] == {"message": "That candidate is already there", "code": "candidate_exists"}
    assert len(rows_of(client, p["id"])) == 1


def test_removing_the_last_candidate_keeps_the_entry(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]
    first = add_candidate(client, p["id"], concept, "amaca").json()
    second = add_candidate(client, p["id"], concept, "branda").json()
    url = f"/api/projects/{p['id']}/translations/{concept}/candidates"

    assert client.delete(f"{url}/{second['id']}").status_code == 204
    assert [r["id"] for r in rows_of(client, p["id"])] == [first["id"]]     # the other one went to the Trash
    assert client.delete(f"{url}/{first['id']}").status_code == 204

    [row] = rows_of(client, p["id"])
    assert row["id"] == first["id"] and row["tgt_term"] == "" and row["status"] == "candidate"
    assert row["evidence"] == "" and row["tgt_context"] == ""
    [item] = worklist(client, p["id"])["items"]
    assert item["concept_id"] == concept and item["candidates"] == 0
    assert client.delete(f"{url}/{first['id']}").status_code == 404


def test_source_synonym_rows_are_untouched(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]
    synonym = term(client, p["id"], "chinchorro", concept_id=concept)

    added = add_candidate(client, p["id"], concept, "amaca").json()
    assert client.delete(f"/api/projects/{p['id']}/translations/{concept}/candidates/{synonym['id']}").status_code \
        == 404

    rows = {r["id"]: r for r in rows_of(client, p["id"])}
    assert rows[synonym["id"]]["tgt_term"] == "" and rows[synonym["id"]]["src_term"] == "chinchorro"
    assert rows[added["id"]]["src_term"] == "hamaca" and len(rows) == 2
    assert [c["id"] for c in bench(client, p["id"], concept)["candidates"]] == [added["id"]]


def test_set_status_writes_status_evidence_and_target_example(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón")["concept_id"]
    found = add_candidate(client, p["id"], concept, "moschettone").json()
    missing = add_candidate(client, p["id"], concept, "tenda pensile").json()

    for row, status in ((found, "approved"), (missing, "candidate")):
        r = set_status(client, p["id"], concept, row["id"], status)
        assert r.status_code == 200, r.text

    found, missing = bench(client, p["id"], concept)["candidates"]
    assert found["status"] == "approved" and missing["status"] == "candidate"
    assert set(found["evidence"]) == {"hits", "docs", "total_docs", "per_million", "domain", "measured"}
    assert found["evidence"]["hits"] == 4 and found["evidence"]["docs"] == 1 and found["evidence"]["total_docs"] == 2
    assert found["evidence"]["domain"] == "no base corpus"
    assert found["evidence"]["measured"] == datetime.date.today().isoformat()
    assert "moschettone" in found["tgt_context"].lower()
    assert missing["evidence"]["domain"] == "not found" and missing["tgt_context"] == ""


def test_set_status_keeps_the_target_example_when_not_found(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="amaca", tgt_context="Una amaca tra due alberi.")["concept_id"]

    [row] = rows_of(client, p["id"])

    assert set_status(client, p["id"], concept, row["id"], "candidate").status_code == 200

    [c] = bench(client, p["id"], concept)["candidates"]
    assert c["tgt_context"] == "Una amaca tra due alberi." and c["evidence"]["hits"] == 0


def test_approved_translation_is_in_the_termbase_on_the_target_side(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón")["concept_id"]
    found = add_candidate(client, p["id"], concept, "moschettone").json()
    status = lambda: client.post(f"/api/corpora/{p['target_corpus_id']}/term-status",  # noqa: E731
                                 json={"terms": ["moschettone"]}).json()[0]["in_termbase"]
    assert status() == "candidate"

    assert set_status(client, p["id"], concept, found["id"], "approved").status_code == 200

    assert status() == "approved"


def test_set_status_refuses_a_foreign_term_id(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="amaca")["concept_id"]
    synonym = term(client, p["id"], "chinchorro", concept_id=concept)
    other = make_project(client)
    foreign = term(client, other["id"], "vela", tgt_term="vela")

    for bad in (foreign["id"], synonym["id"]):
        r = set_status(client, p["id"], concept, bad, "approved")
        assert r.status_code == 404, r.text

    assert {r["status"] for r in rows_of(client, p["id"])} == {"candidate"}
    assert all(r["evidence"] == "" for r in rows_of(client, p["id"]))
    assert rows_of(client, other["id"])[0]["status"] == "candidate"


def test_set_status_on_trashed_project_is_404(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="amaca")["concept_id"]
    [row] = rows_of(client, p["id"])
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204

    assert set_status(client, p["id"], concept, row["id"], "approved").status_code == 404
    assert client.get(f"/api/projects/{p['id']}/translations/{concept}").status_code == 404
    assert add_candidate(client, p["id"], concept, "branda").status_code == 404


def test_stored_evidence_that_cannot_be_read_is_none(client):
    from corpora import db

    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="amaca")["concept_id"]
    for bad in ("not json", "[1, 2]", '{"hits": ' + "1" * 3000 + "}"):
        with db.session() as conn:
            conn.execute("UPDATE terms SET evidence=? WHERE concept_id=?", (bad, concept))
        assert bench(client, p["id"], concept)["candidates"][0]["evidence"] is None


def test_removing_the_only_row_of_a_source_term_keeps_that_term(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="amaca")["concept_id"]
    synonym = term(client, p["id"], "chinchorro", tgt_term="branda", concept_id=concept)
    [amaca] = [r for r in rows_of(client, p["id"]) if r["tgt_term"] == "amaca"]
    url = f"/api/projects/{p['id']}/translations/{concept}/candidates"

    assert client.delete(f"{url}/{amaca['id']}").status_code == 204

    rows = {r["id"]: r for r in rows_of(client, p["id"])}
    assert rows[amaca["id"]]["src_term"] == "hamaca" and rows[amaca["id"]]["tgt_term"] == ""
    assert rows[synonym["id"]]["tgt_term"] == "branda"
    assert bench(client, p["id"], concept)["entry"]["src_term"] == "hamaca"
    assert [c["id"] for c in bench(client, p["id"], concept)["candidates"]] == [synonym["id"]]


def test_removing_a_candidate_whose_term_has_other_rows_trashes_it(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]
    empty = rows_of(client, p["id"])[0]["id"]
    other = term(client, p["id"], "Hamaca", tgt_term="amaca", concept_id=concept)

    r = client.delete(f"/api/projects/{p['id']}/translations/{concept}/candidates/{other['id']}")

    assert r.status_code == 204
    assert [(x["id"], x["tgt_term"]) for x in rows_of(client, p["id"])] == [(empty, "")]


def test_removing_trashes_when_an_empty_row_of_that_term_is_in_another_concept(client):
    p = make_project(client)
    concept = term(client, p["id"], "vela")["concept_id"]
    elsewhere = term(client, p["id"], "ancla")["concept_id"]
    term(client, p["id"], "hamaca", concept_id=elsewhere)                          # empty "hamaca", other concept
    candidate = term(client, p["id"], "hamaca", tgt_term="amaca", concept_id=concept)

    r = client.delete(f"/api/projects/{p['id']}/translations/{concept}/candidates/{candidate['id']}")

    assert r.status_code == 204
    assert all(x["id"] != candidate["id"] for x in rows_of(client, p["id"]))


def test_adding_a_candidate_taken_in_another_concept_is_409(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]
    elsewhere = term(client, p["id"], "ancla")["concept_id"]
    term(client, p["id"], "hamaca", tgt_term="amaca", concept_id=elsewhere)

    r = add_candidate(client, p["id"], concept, "amaca")

    assert r.status_code == 409
    assert r.json()["detail"] == {"message": "This term and translation are already in the termbase",
                                  "code": "term_exists"}
    assert [x["tgt_term"] for x in rows_of(client, p["id"]) if x["concept_id"] == concept] == [""]


def test_a_second_status_within_the_second_shows_in_the_target_termbase(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón")["concept_id"]
    found = add_candidate(client, p["id"], concept, "moschettone").json()
    status = lambda: client.post(f"/api/corpora/{p['target_corpus_id']}/term-status",  # noqa: E731
                                 json={"terms": ["moschettone"]}).json()[0]["in_termbase"]

    assert set_status(client, p["id"], concept, found["id"], "approved").status_code == 200
    assert status() == "approved"
    assert set_status(client, p["id"], concept, found["id"], "admitted").status_code == 200
    assert status() == "admitted"


def measured(client, p) -> tuple[int, dict]:
    """A concept whose one translation, *moschettone*, was stored with its evidence and target example."""
    concept = term(client, p["id"], "mosquetón")["concept_id"]
    row = add_candidate(client, p["id"], concept, "moschettone").json()
    assert set_status(client, p["id"], concept, row["id"], "candidate").status_code == 200
    [c] = bench(client, p["id"], concept)["candidates"]
    assert c["evidence"]["hits"] == 4 and c["tgt_context"]
    return concept, row


def test_renaming_the_translation_drops_its_evidence_and_target_example(client):
    p = target_project(client)
    concept, row = measured(client, p)

    assert client.patch(f"/api/terms/{row['id']}", json={"tgt_term": "sedia"}).status_code == 200

    [c] = bench(client, p["id"], concept)["candidates"]
    assert c["tgt_term"] == "sedia" and c["evidence"] is None and c["tgt_context"] == ""


def test_renaming_the_translation_keeps_a_target_example_sent_with_it(client):
    p = target_project(client)
    concept, row = measured(client, p)

    r = client.patch(f"/api/terms/{row['id']}", json={"tgt_term": "sedia", "tgt_context": "Una sedia comoda."})

    assert r.status_code == 200
    [c] = bench(client, p["id"], concept)["candidates"]
    assert c["evidence"] is None and c["tgt_context"] == "Una sedia comoda."


def test_changing_only_the_case_of_the_translation_keeps_its_evidence(client):
    p = target_project(client)
    concept, row = measured(client, p)

    assert client.patch(f"/api/terms/{row['id']}", json={"tgt_term": "Moschettone"}).status_code == 200

    [c] = bench(client, p["id"], concept)["candidates"]
    assert c["evidence"]["hits"] == 4 and c["tgt_context"]


# --------------------------------------------------------------------------- every action saves at once
def test_adding_a_candidate_stores_its_evidence(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón")["concept_id"]
    added = add_candidate(client, p["id"], concept, "moschettone").json()
    assert added["evidence"]["hits"] == 4 and "moschettone" in added["tgt_context"].lower()


def test_set_status_never_replaces_an_existing_target_example(client):
    p = target_project(client)
    concept, row = measured(client, p)
    mine = "Il mio moschettone preferito."
    assert client.patch(f"/api/terms/{row['id']}", json={"tgt_context": mine}).status_code == 200

    assert set_status(client, p["id"], concept, row["id"], "approved").status_code == 200

    [c] = bench(client, p["id"], concept)["candidates"]
    assert c["tgt_context"] == mine and c["evidence"]["hits"] == 4


def test_adding_a_candidate_keeps_the_example_of_the_row_it_fills(client):
    p = target_project(client)
    mine = "Il mio moschettone preferito."
    concept = term(client, p["id"], "mosquetón", tgt_context=mine)["concept_id"]

    assert add_candidate(client, p["id"], concept, "moschettone").json()["tgt_context"] == mine


def test_set_status_applies_to_every_synonym_row_of_that_translation(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón", tgt_term="moschettone")["concept_id"]
    term(client, p["id"], "mosqueta", tgt_term="Moschettone", concept_id=concept)
    first = bench(client, p["id"], concept)["candidates"][0]["id"]

    r = set_status(client, p["id"], concept, first, "approved")

    assert r.status_code == 200, r.text
    assert [c["status"] for c in r.json()["candidates"]] == ["approved", "approved"]
    assert r.json()["candidates"][1]["evidence"]["hits"] == 4
    assert set_status(client, p["id"], concept, first, "nope").status_code == 400
    assert set_status(client, p["id"], concept, 999999, "approved").status_code == 404


def test_set_status_leaves_the_other_translations_alone(client):
    p = target_project(client)
    concept = term(client, p["id"], "mosquetón", tgt_term="moschettone")["concept_id"]
    other = term(client, p["id"], "mosquetón", tgt_term="sedia", concept_id=concept)
    empty = term(client, p["id"], "mosqueta", concept_id=concept)
    first = bench(client, p["id"], concept)["candidates"][0]["id"]

    assert set_status(client, p["id"], concept, first, "approved").status_code == 200
    assert set_status(client, p["id"], concept, empty["id"], "approved").status_code == 404

    rows = {r["id"]: r for r in rows_of(client, p["id"])}
    assert rows[other["id"]]["status"] == "candidate" and rows[other["id"]]["evidence"] == ""
    assert rows[empty["id"]]["status"] == "candidate"


def test_patching_a_status_applies_it_to_the_synonym_rows_with_that_translation(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca", tgt_term="èlica")["concept_id"]
    synonym = term(client, p["id"], "chinchorro", tgt_term="Èlica", concept_id=concept)
    other = term(client, p["id"], "hamaca", tgt_term="branda", concept_id=concept)
    elsewhere = term(client, p["id"], "vela", tgt_term="èlica")
    first = rows_of(client, p["id"])
    [own] = [r["id"] for r in first if r["concept_id"] == concept and r["tgt_term"] == "èlica"]

    assert client.patch(f"/api/terms/{own}", json={"status": "forbidden"}).status_code == 200

    status = {r["id"]: r["status"] for r in rows_of(client, p["id"])}
    assert status[own] == status[synonym["id"]] == "forbidden"
    assert status[other["id"]] == status[elsewhere["id"]] == "candidate"


def statuses_of(client, project_id) -> dict[int, str]:
    return {r["id"]: r["status"] for r in rows_of(client, project_id)}


def synonym_pair(client, project_id, first="candidate", second="candidate", tgt=("amaca", "amaca")) -> list[int]:
    """The ids of two synonym rows, *hamaca* and *chinchorro*, of one concept; their statuses set one by one in
    the database, so a test may start from rows that disagree."""
    from corpora import db

    one = term(client, project_id, "hamaca", tgt_term=tgt[0])
    two = term(client, project_id, "chinchorro", tgt_term=tgt[1], concept_id=one["concept_id"])
    with db.session() as conn:
        conn.executemany("UPDATE terms SET status=? WHERE id=?", [(first, one["id"]), (second, two["id"])])
    return [one["id"], two["id"]]


def test_patching_other_fields_with_the_unchanged_status_leaves_a_synonym_alone(client):
    p = make_project(client)
    one, two = synonym_pair(client, p["id"], second="approved")

    r = client.patch(f"/api/terms/{one}", json={"notes": "regional", "status": "candidate"})

    assert r.status_code == 200, r.text
    assert statuses_of(client, p["id"]) == {one: "candidate", two: "approved"}


def test_renaming_onto_a_synonyms_translation_takes_the_stronger_status_both_ways(client):
    p = make_project(client)
    one, two = synonym_pair(client, p["id"], second="approved", tgt=("branda", "Amaca"))
    assert client.patch(f"/api/terms/{one}", json={"tgt_term": "amaca", "status": "candidate"}).status_code == 200
    assert statuses_of(client, p["id"]) == {one: "approved", two: "approved"}

    other = make_project(client)
    one, two = synonym_pair(client, other["id"], first="forbidden", tgt=("branda", "amaca"))
    assert client.patch(f"/api/terms/{one}", json={"tgt_term": "amaca"}).status_code == 200
    assert statuses_of(client, other["id"]) == {one: "forbidden", two: "forbidden"}


def test_renaming_with_a_new_status_gives_that_status_to_the_synonym(client):
    p = make_project(client)
    one, two = synonym_pair(client, p["id"], second="approved", tgt=("branda", "amaca"))

    assert client.patch(f"/api/terms/{one}", json={"tgt_term": "amaca", "status": "admitted"}).status_code == 200

    assert statuses_of(client, p["id"]) == {one: "admitted", two: "admitted"}


def test_bulk_status_applies_to_the_synonym_rows_with_the_same_translations(client):
    p = make_project(client)
    one, two = synonym_pair(client, p["id"], tgt=("èlica", "Èlica"))
    concept = rows_of(client, p["id"])[0]["concept_id"]
    other = term(client, p["id"], "hamaca", tgt_term="branda", concept_id=concept)["id"]
    elsewhere = term(client, p["id"], "vela", tgt_term="èlica")["id"]

    assert client.patch("/api/terms", json={"ids": [one], "status": "approved"}).status_code == 200

    assert statuses_of(client, p["id"]) == {one: "approved", two: "approved", other: "candidate",
                                            elsewhere: "candidate"}
    assert client.patch("/api/terms", json={"ids": [two], "domain": "camping"}).status_code == 200
    assert {r["id"]: r["domain"] for r in rows_of(client, p["id"])}[one] == ""


def test_a_new_row_with_a_status_gives_it_to_the_synonym_rows_with_that_translation(client):
    p = make_project(client)
    first = term(client, p["id"], "hamaca", tgt_term="amaca")

    new = term(client, p["id"], "chinchorro", tgt_term="Amaca", status="approved", concept_id=first["concept_id"])

    assert statuses_of(client, p["id"]) == {first["id"]: "approved", new["id"]: "approved"}


def test_a_new_candidate_row_takes_the_strongest_status_of_its_translation(client):
    p = make_project(client)
    one, two = synonym_pair(client, p["id"], first="admitted", second="forbidden")
    concept = rows_of(client, p["id"])[0]["concept_id"]

    new = term(client, p["id"], "coy", tgt_term="amaca", concept_id=concept)["id"]

    assert statuses_of(client, p["id"]) == {one: "admitted", two: "forbidden", new: "forbidden"}


def test_an_empty_translation_never_spreads_a_status(client):
    p = make_project(client)
    concept = term(client, p["id"], "hamaca")["concept_id"]
    empty = rows_of(client, p["id"])[0]["id"]
    done = term(client, p["id"], "hamaca", tgt_term="amaca", status="approved", concept_id=concept)["id"]

    new = term(client, p["id"], "chinchorro", concept_id=concept)["id"]
    assert client.patch("/api/terms", json={"ids": [empty], "status": "candidate"}).status_code == 200

    assert statuses_of(client, p["id"]) == {empty: "candidate", done: "approved", new: "candidate"}


def test_source_hits_add_up_the_synonyms(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "hamaca")["concept_id"]
    term(client, p["id"], "reunión", concept_id=concept)
    assert worklist(client, p["id"])["items"][0]["source_hits"] == 4
    assert bench(client, p["id"], concept)["entry"]["source_hits"] == 4


def test_source_hits_count_a_position_found_by_two_synonyms_once(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "hamaca")["concept_id"]
    term(client, p["id"], "hamaca nueva", concept_id=concept)

    [item] = worklist(client, p["id"])["items"]

    assert item["source_hits"] == 3 and item["source_docs"] == 1


def test_entry_example_comes_from_a_synonym_when_the_first_term_is_not_found(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "chinchorro")["concept_id"]
    term(client, p["id"], "reunión", concept_id=concept)

    assert "reunión" in bench(client, p["id"], concept)["entry"]["example"].lower()


def source_queries(client, project_id, concept_id):
    r = client.get(f"/api/projects/{project_id}/translations/{concept_id}/source-queries")
    assert r.status_code == 200, r.text
    return r.json()["queries"]


def test_source_queries_are_those_that_count_each_term_found(client):
    p = make_project(client)
    assert add(client, p["source_corpus_id"], SOURCE_TEXT).status_code == 201
    concept = term(client, p["id"], "hamacas")["concept_id"]      # found under its base form
    term(client, p["id"], "hamaca", tgt_term="amaca", concept_id=concept)   # same query: one group
    term(client, p["id"], "candil", concept_id=concept)           # not in the texts

    assert source_queries(client, p["id"], concept) == [{"term": "hamacas", "query": "hamaca", "hits": 3}]


def test_source_queries_of_a_missing_entry(client):
    p = make_project(client)
    r = client.get(f"/api/projects/{p['id']}/translations/999/source-queries")
    assert r.status_code == 404 and r.json()["detail"] == "Entry not found"


def test_punctuation_does_not_count_toward_the_six_word_query_limit(client):
    p = make_project(client)
    text = "Prima a-b-c-d poi si scende con calma lungo la via."
    assert add(client, p["target_corpus_id"], text).status_code == 201
    r = client.post(f"/api/projects/{p['id']}/compare", json={"candidates": ["a-b-c-d"]})
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["hits"] == 1


def test_a_search_that_cannot_run_is_not_reported_as_not_found(client):
    p = make_project(client)
    assert add(client, p["target_corpus_id"], "La corda è lunga e la sosta è sicura.").status_code == 201
    r = client.post(f"/api/projects/{p['id']}/compare",
                    json={"candidates": ["uno due tre quattro cinque sei sette", "portaledge"]})
    assert [(x["domain"], x["hits"]) for x in r.json()["rows"]] == [("not counted", 0), ("not found", 0)]
    assert [x["base_per_million"] for x in r.json()["rows"]] == [None, None]
