"""Analyses restricted to some documents of a corpus (tags, type, dates, ids): the scope parameters."""
import sqlite3

import pytest

from corpora import analysis, db

from .helpers import CONTRACT, ES_TEXT, MANUAL, doc, make_corpus


def freq(client, cid, **params):
    return {r["item"]: r for r in client.get(f"/api/corpora/{cid}/frequency", params={"min_freq": 1, **params}).json()}


@pytest.fixture()
def filtered(client):
    cid = make_corpus(client)
    ids = {
        "contract": doc(client, cid, CONTRACT, title="contract", tags="legal,2023", text_type="contract",
                        doc_date="2023-04-10"),
        "manual": doc(client, cid, MANUAL, title="manual", tags="technical", text_type="manual", doc_date="2021"),
        "other": doc(client, cid, ES_TEXT, title="other", tags="legal"),
    }
    return cid, ids


def test_filter_by_tag_restricts_counts_and_sizes(client, filtered):
    cid, _ = filtered
    whole = freq(client, cid)
    legal = freq(client, cid, tags="legal")
    assert "contrato" in legal and "motor" not in legal and "motor" in whole
    legal_only = client.get(f"/api/corpora/{cid}/scope", params={"tags": "legal"}).json()
    all_scope = client.get(f"/api/corpora/{cid}/scope").json()
    assert legal_only["filtered"] and legal_only["docs"] == 2 and not all_scope["filtered"] and all_scope["docs"] == 3
    assert legal_only["words"] < all_scope["words"] == legal_only["total_words"]
    # per-million figures use the size of the selected documents
    assert legal["contrato"]["per_million"] == round(legal["contrato"]["freq"] * 1e6 / legal_only["words"], 1)
    assert legal["contrato"]["docs_pct"] == 50.0                                   # 1 of the 2 selected documents


def test_tags_are_all_of_not_any_of(client, filtered):
    cid, _ = filtered
    assert client.get(f"/api/corpora/{cid}/scope", params={"tags": "legal,2023"}).json()["docs"] == 1
    assert client.get(f"/api/corpora/{cid}/scope", params={"tags": "legal,technical"}).json()["docs"] == 0
    assert client.get(f"/api/corpora/{cid}/scope", params={"tags": " LEGAL "}).json()["docs"] == 2   # normalised


def test_filter_by_type_dates_and_ids(client, filtered):
    cid, ids = filtered
    n = lambda **p: client.get(f"/api/corpora/{cid}/scope", params=p).json()["docs"]  # noqa: E731
    assert n(text_type="Contract") == 1 and n(text_type="memo") == 0
    assert n(date_from="2022") == 1                                                # contract only; undated never match
    assert n(date_to="2021-12") == 1 and n(date_to="2020") == 0
    assert n(date_from="2021", date_to="2023-04-10") == 2
    assert n(date_from="2023-04-11") == 0
    assert n(docs=f"{ids['manual']},{ids['other']}") == 2
    assert n(tags="legal", docs=str(ids["manual"])) == 0                           # filters combine with AND
    assert client.get(f"/api/corpora/{cid}/scope", params={"docs": "x"}).status_code == 400
    assert client.get(f"/api/corpora/{cid}/scope", params={"date_from": "soon"}).status_code == 400


def test_every_analysis_respects_the_filter(client, filtered):
    cid, _ = filtered
    p = {"tags": "technical"}
    conc = client.get(f"/api/corpora/{cid}/concordance", params={"q": "el", "unit": "form", **p}).json()
    assert conc["total"] == 2 and {ln["doc"] for ln in conc["lines"]} == {"manual"}
    assert client.get(f"/api/corpora/{cid}/concordance", params={"q": "contrato", **p}).json()["total"] == 0

    col = client.get(f"/api/corpora/{cid}/collocations", params={"q": "motor", "min_freq": 1, **p}).json()
    words = client.get(f"/api/corpora/{cid}/scope", params=p).json()["words"]
    assert col["node_freq"] == 1 and col["corpus_size"] == words
    assert client.get(f"/api/corpora/{cid}/collocations", params={"q": "motor", "min_freq": 1,
                                                                   "tags": "legal"}).json()["node_freq"] == 0

    ng = client.get(f"/api/corpora/{cid}/ngrams", params={"n": 2, "min_freq": 1, "edge_stop": True, **p}).json()
    assert not any("contrato" in r["item"] for r in ng) and any("motor" in r["item"] for r in ng)


def test_keyness_filters_the_studied_corpus_only(client, filtered):
    cid, _ = filtered
    ref = make_corpus(client, "es", "ref")
    doc(client, ref, "La casa es grande y el perro corre por el parque cada mañana con su dueño feliz.")
    rows = client.get(f"/api/corpora/{cid}/keyness", params={"ref": ref, "min_freq": 1, "tags": "technical"}).json()
    items = {r["item"] for r in rows}
    assert "motor" in items and "contrato" not in items
    assert client.get(f"/api/corpora/{ref}/keyness", params={"ref": cid, "min_freq": 1}).status_code == 200


def test_filter_does_not_leak_across_corpora(client, filtered):
    cid, _ = filtered
    other = make_corpus(client, "es", "other")
    doc(client, other, MANUAL, tags="technical")
    assert client.get(f"/api/corpora/{cid}/scope", params={"tags": "technical"}).json()["docs"] == 1


def test_filtered_csv_export(client, filtered):
    cid, _ = filtered
    r = client.get(f"/api/corpora/{cid}/frequency", params={"format": "csv", "tags": "technical", "min_freq": 1})
    assert "motor" in r.text and "contrato" not in r.text


def test_scope_matches_plain_corpus_id_when_unfiltered(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.migrate(conn)
    cid = conn.execute("INSERT INTO corpora (name, lang) VALUES ('c','es')").lastrowid
    did = conn.execute("INSERT INTO documents (corpus_id,title,text,text_hash,n_tokens) VALUES (?,?,?,?,?)",
                       (cid, "d", "x", "h", 3)).lastrowid
    conn.executemany("INSERT INTO tokens VALUES (?,?,?,?,?,?,?,?,?,?)",
                     [(did, i, 0, w, w, w, "NOUN", 1, 0, 1) for i, w in enumerate(["a", "b", "a"])])
    assert analysis.frequency(conn, cid) == analysis.frequency(conn, analysis.Scope(cid))
    assert analysis.corpus_size(conn, cid) == analysis.corpus_size(conn, analysis.Scope(cid)) == 3
