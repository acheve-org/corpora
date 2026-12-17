"""Corpus analyses over the API: frequency, concordance, collocations, n-grams and keyness, and their CSV."""


from .helpers import ES_TEXT, IT_TEXT, add, make_corpus


def test_add_and_frequency(client):
    cid = make_corpus(client)
    assert add(client, cid, ES_TEXT).status_code == 201
    rows = client.get(f"/api/corpora/{cid}/frequency").json()
    top = {r["item"]: r for r in rows}
    assert top["terminología"]["freq"] >= 3
    assert top["traductor"]["docs"] == 1
    assert "el" not in top  # stopwords excluded by default
    with_stop = {r["item"] for r in client.get(
        f"/api/corpora/{cid}/frequency", params={"exclude_stop": False}).json()}
    assert "el" in with_stop


def test_concordance_and_phrase(client):
    cid = make_corpus(client)
    add(client, cid, ES_TEXT)
    res = client.get(f"/api/corpora/{cid}/concordance", params={"q": "terminología"}).json()
    assert res["total"] == 3
    assert all("erminolog" in ln["node"] for ln in res["lines"])
    res = client.get(f"/api/corpora/{cid}/concordance",
                     params={"q": "la terminología", "unit": "form"}).json()
    assert res["total"] >= 2
    assert res["lines"][0]["node"].lower() == "la terminología"


def test_collocations(client):
    cid = make_corpus(client)
    add(client, cid, ES_TEXT)
    res = client.get(f"/api/corpora/{cid}/collocations",
                     params={"q": "terminología", "min_freq": 1}).json()
    assert res["node_freq"] == 3
    items = {r["item"] for r in res["rows"]}
    assert "técnico" in items or "técnica" in items or "cliente" in items
    assert all(set(r) >= {"logdice", "mi", "tscore", "ll"} for r in res["rows"])


def test_ngrams_and_csv(client):
    cid = make_corpus(client)
    add(client, cid, ES_TEXT)
    rows = client.get(f"/api/corpora/{cid}/ngrams",
                      params={"n": 2, "min_freq": 2, "edge_stop": True}).json()
    assert "la terminología" in {r["item"] for r in rows}
    strict = client.get(f"/api/corpora/{cid}/ngrams", params={"n": 2, "min_freq": 2}).json()
    assert "la terminología" not in {r["item"] for r in strict}  # stopword edges trimmed
    r = client.get(f"/api/corpora/{cid}/frequency", params={"format": "csv"})
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.lstrip("﻿").startswith("item,pos,freq")


def test_keyness(client):
    target = make_corpus(client, name="target")
    ref = make_corpus(client, name="ref")
    add(client, target, ES_TEXT)
    add(client, ref, "La casa es grande y el perro corre por el parque cada mañana con su dueño.")
    rows = client.get(f"/api/corpora/{target}/keyness", params={"ref": ref, "min_freq": 2}).json()
    assert rows and rows[0]["ll"] > 0
    assert "terminología" in {r["item"] for r in rows}


def test_keyness_language_mismatch(client):
    es = make_corpus(client, "es", "a")
    it = make_corpus(client, "it", "b")
    assert client.get(f"/api/corpora/{es}/keyness", params={"ref": it}).status_code == 400


def test_italian_lemmas(client):
    cid = make_corpus(client, "it")
    add(client, cid, IT_TEXT)
    items = {r["item"] for r in client.get(f"/api/corpora/{cid}/frequency").json()}
    assert "terminologia" in items


def test_paragraph_boundary_has_space_in_concordance(client):
    cid = make_corpus(client)
    add(client, cid, "El viento sopla fuerte en la costa.\nLa energía crece cada año en la región.")
    lines = client.get(f"/api/corpora/{cid}/concordance",
                       params={"q": "energía", "width": 12}).json()["lines"]
    assert "costa. La" in lines[0]["left"] or lines[0]["left"].endswith("costa.")
    assert ".La" not in lines[0]["left"]


def test_csv_neutralises_formulas():
    from corpora.api.deps import _reply
    rows = [{"item": "=HYPERLINK(\"http://x\")", "a": "+1", "b": "-2", "c": "@x", "d": "ok", "n": -3}]
    text = _reply(rows, "csv", "t").body.decode("utf-8-sig")
    data = text.splitlines()[1]
    assert "'=HYPERLINK" in data and "'+1" in data and "'-2" in data and "'@x" in data
    assert ",ok," in data and data.endswith(",-3")                    # plain text and real numbers untouched
