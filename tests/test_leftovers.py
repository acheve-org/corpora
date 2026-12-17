"""Small fixes left over from the translator-flow work: terms of a trashed project, backup stop lists and names, the
language of a pasted source passage, words of multi-word translations, long punctuated terms and reversed TBX files."""
import uuid

from corpora import backup, db
from corpora.language import languages
from corpora.terms import termimport

from .test_api import add, make_project, wait_for_jobs
from .test_backup import post_payload, v2
from .test_validation import evidence, items, term, validate

ITALIAN = ("La corda è lunga e la sosta è sicura. Nella sosta si usa un nodo barcaiolo, e il compagno sale con "
           "la corda tesa perché la via non è facile.")


def test_the_terms_of_a_trashed_project_cannot_be_changed_or_deleted(client):
    p = make_project(client)
    made = term(client, p, "cuerda", "corda")
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204

    assert client.patch(f"/api/terms/{made['id']}", json={"notes": "x"}).status_code == 404
    assert client.delete(f"/api/terms/{made['id']}").status_code == 404
    bulk = client.patch("/api/terms", json={"ids": [made["id"]], "domain": "escalada"})
    assert bulk.status_code == 400, bulk.text
    assert client.post("/api/terms/delete", json={"ids": [made["id"]]}).json() == {"deleted": 0}
    with db.session() as conn:
        row = conn.execute("SELECT notes, domain, deleted_at FROM terms WHERE id=?", (made["id"],)).fetchone()
    assert tuple(row) == ("", "", None)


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


def test_dropped_words_of_a_base_corpus_cannot_be_restored(client):
    made = client.post("/api/references", json={"lang": "es"})
    assert made.status_code == 201, made.text
    base = made.json()["id"]
    r = client.post(f"/api/corpora/{base}/rejections/restore", json={"terms": ["plazo"]})
    assert r.status_code == 400 and "base corpus" in r.json()["detail"]


def test_a_pasted_passage_in_another_language_is_refused_unless_forced(client):
    p = make_project(client)
    r = validate(client, p, source_text=ITALIAN, text=ITALIAN)
    assert r.status_code == 202, r.text
    job = next(j for j in wait_for_jobs(client, p["source_corpus_id"]) if j["id"] == r.json()["job_id"])
    assert job["status"] == "error" and job["code"] == "language_mismatch" and "passage" in job["error"], job
    forced = validate(client, p, source_text=ITALIAN, text=ITALIAN, force_language="true")
    job = next(j for j in wait_for_jobs(client, p["source_corpus_id"]) if j["id"] == forced.json()["job_id"])
    assert job["status"] == "done", job


def test_the_words_of_a_multiword_translation_are_not_evidence_where_it_is_used(client):
    p = make_project(client)
    term(client, p, "nudo ballestrinque", "nodo barcaiolo")
    text = "La corda è lunga. La sosta è sicura e la via è bella."
    assert add(client, p["target_corpus_id"], text).status_code == 201

    found = items(evidence(p, "Fai un nodo barcaiolo alla sosta."))
    assert "nodo" not in found and "barcaiolo" not in found
    # used on its own, the word is still looked up
    assert "barcaiolo" in items(evidence(p, "Il barcaiolo aspetta alla sosta."))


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


def test_a_reversed_tbx_without_a_language_of_the_pair_at_its_root_follows_the_entries():
    def sec(lang, word):
        return f'<langSec xml:lang="{lang}"><termSec><term>{word}</term></termSec></langSec>'
    body = f'<conceptEntry id="a">{sec("it", "corda")}{sec("es", "cuerda")}</conceptEntry>'
    data = ('<?xml version="1.0"?><tbx xmlns="urn:iso:std:iso:30042:ed-2" xml:lang="en"><text><body>'
            f"{body}</body></text></tbx>").encode()
    records, swapped = termimport.tbx_records(data, "es", "it")
    assert swapped is True
    assert (records[0]["src_term"], records[0]["tgt_term"]) == ("cuerda", "corda")
