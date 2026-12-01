from corpora import db, lemmafix, nlp

from .test_api import add, make_corpus

TEXT = "Los petates estaban en el suelo. Dormían sobre dos petates viejos."


def _cleanup():
    with db.session() as conn:
        conn.execute("DELETE FROM lemma_fixes")
    lemmafix.forget("es")
    lemmafix.forget("it")


def _stored() -> int:
    """Spanish tokens of *petates* in the whole database (it lives for the whole test run)."""
    with db.session() as conn:
        return conn.execute("""SELECT COUNT(*) FROM tokens t JOIN documents d ON d.id=t.doc_id
                               JOIN corpora c ON c.id=d.corpus_id
                               WHERE c.lang='es' AND t.norm='petates'""").fetchone()[0]


def _lemmas(client, cid):
    rows = client.get(f"/api/corpora/{cid}/frequency", params={"min_freq": 1}).json()
    return {r["item"]: r["freq"] for r in rows}


def _corpus_with_text(client):
    cid = make_corpus(client)
    assert add(client, cid, TEXT).status_code == 201
    return cid


def test_spacy_gets_petates_wrong():
    # the reason the feature exists (es_core_news_sm, the test model)
    assert [t[4] for t in nlp.annotate("petates", "es")] == ["petat"]


def test_saving_a_fix_rewrites_stored_tokens_and_new_annotations(client):
    try:
        cid = _corpus_with_text(client)
        assert _lemmas(client, cid).get("petat") == 2
        r = client.put("/api/languages/es/lemma-fixes", json={"form": "Petates", "lemma": "Petate"})
        assert r.status_code == 200 and r.json() == {"changed": _stored()}
        freq = _lemmas(client, cid)
        assert freq.get("petate") == 2 and "petat" not in freq
        assert [t[4] for t in nlp.annotate("petates", "es")] == ["petate"]
        fixes = client.get("/api/languages/es/lemma-fixes").json()
        got = [(f["form"], f["upos"], f["lemma"], f["tokens"]) for f in fixes]
        assert got == [("petates", "", "petate", _stored())]
        # saving the same rule again changes nothing
        assert client.put("/api/languages/es/lemma-fixes", json={"form": "petates", "lemma": "petate"}).json() == {
            "changed": 0}
    finally:
        _cleanup()


def test_removing_a_fix_gives_back_spacys_lemma(client):
    try:
        cid = _corpus_with_text(client)
        client.put("/api/languages/es/lemma-fixes", json={"form": "petates", "lemma": "petate"})
        r = client.delete("/api/languages/es/lemma-fixes", params={"form": "petates"})
        assert r.status_code == 200 and r.json() == {"changed": _stored()}
        assert _lemmas(client, cid).get("petat") == 2
        assert client.delete("/api/languages/es/lemma-fixes", params={"form": "petates"}).status_code == 404
    finally:
        _cleanup()


def test_part_of_speech_rule_wins_and_only_matches_its_pos(client):
    try:
        cid = _corpus_with_text(client)
        assert client.put("/api/languages/es/lemma-fixes",
                          json={"form": "petates", "upos": "verb", "lemma": "x"}).json() == {"changed": 0}
        assert client.put("/api/languages/es/lemma-fixes",
                          json={"form": "petates", "lemma": "a"}).json()["changed"] == _stored()
        assert client.put("/api/languages/es/lemma-fixes",
                          json={"form": "petates", "upos": "NOUN", "lemma": "petate"}).json()["changed"] == _stored()
        assert _lemmas(client, cid).get("petate") == 2
        # dropping the NOUN rule falls back on the any-POS rule, not on spaCy
        client.delete("/api/languages/es/lemma-fixes", params={"form": "petates", "upos": "NOUN"})
        assert _lemmas(client, cid).get("a") == 2
    finally:
        _cleanup()


def test_fix_is_per_language(client):
    try:
        cid = _corpus_with_text(client)
        client.put("/api/languages/it/lemma-fixes", json={"form": "petates", "lemma": "petate"})
        assert _lemmas(client, cid).get("petat") == 2
    finally:
        _cleanup()


def test_invalid_fixes_are_refused(client):
    put = lambda body: client.put("/api/languages/es/lemma-fixes", json=body).status_code  # noqa: E731
    assert put({"form": "dos palabras", "lemma": "x"}) == 400
    assert put({"form": "x", "lemma": "y", "upos": "FOO"}) == 400
    assert put({"form": "x", "lemma": ""}) == 422
    assert client.put("/api/languages/fr/lemma-fixes", json={"form": "x", "lemma": "y"}).status_code == 404
    assert client.get("/api/languages/es/lemma-fixes").json() == []


def test_lemma_forms_lists_forms_and_their_rule(client):
    try:
        cid = _corpus_with_text(client)
        got = client.get(f"/api/corpora/{cid}/lemma-forms", params={"lemma": "petat"}).json()
        assert got["lang"] == "es"
        assert [(f["form"], f["upos"], f["freq"], f["rule"]) for f in got["forms"]] == [("petates", "NOUN", 2, None)]
        client.put("/api/languages/es/lemma-fixes", json={"form": "petates", "lemma": "petate"})
        got = client.get(f"/api/corpora/{cid}/lemma-forms", params={"form": "Petates"}).json()["forms"]
        assert got[0]["lemma"] == "petate" and got[0]["rule"] == {"form": "petates", "upos": "", "lemma": "petate"}
        both = client.get(f"/api/corpora/{cid}/lemma-forms?form=petates&form=viejos").json()["forms"]
        assert {f["form"] for f in both} == {"petates", "viejos"}
        assert client.get(f"/api/corpora/{cid}/lemma-forms").status_code == 400
    finally:
        _cleanup()


def test_removing_the_language_removes_its_fixes(client):
    with db.session() as conn:
        conn.execute("INSERT INTO languages (code, name, tesseract) VALUES ('fr', 'French', '')")
        conn.execute("INSERT INTO lemma_fixes (lang, form, lemma) VALUES ('fr', 'a', 'b')")
        conn.execute("DELETE FROM languages WHERE code='fr'")
        assert conn.execute("SELECT COUNT(*) FROM lemma_fixes WHERE lang='fr'").fetchone()[0] == 0
