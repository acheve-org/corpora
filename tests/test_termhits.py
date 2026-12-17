import pytest

from corpora import db
from corpora.language import languages
from corpora.terms import termhits

from .test_api import add, make_corpus, make_project, wait_for_jobs
from .test_parallel import build_pairs, import_tmx, tmx


def term(client, cid=None, **fields):
    """A term in the project of corpus `cid` (or in the `project_id` given)."""
    if cid is not None:
        corpus = next(c for c in client.get("/api/corpora").json() if c["id"] == cid)
        fields.setdefault("project_id", corpus["project_id"])
    body = {"src_term": "contrato", "tgt_term": "contratto", "status": "approved", **fields}
    r = client.post("/api/terms", json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture(autouse=True)
def _clean_terms(client):
    with db.session() as conn:
        conn.execute("DELETE FROM terms")


@pytest.fixture()
def pair(client):
    p = make_project(client)
    es, it = p["source_corpus_id"], p["target_corpus_id"]
    import_tmx(client, es, tmx(build_pairs()), partner_corpus_id=it)
    assert wait_for_jobs(client, es)[0]["status"] == "done"
    return es, it


def spans(text, marks):
    return [(text[m["start"]:m["end"]], m["kind"]) for m in marks]


def check(client, cid, text, lang=""):
    r = client.post(f"/api/corpora/{cid}/check-text", json={"text": text, "lang": lang})
    assert r.status_code == 200, r.text
    return r.json()


def test_check_source_text_inflected_and_multiword(client):
    cid = make_corpus(client, "es", "chk")
    term(client, cid)
    term(client, cid, src_term="plazo de entrega", tgt_term="termine di consegna")
    term(client, cid, src_term="contrato", tgt_term="accordo", status="forbidden")
    res = check(client, cid, "Los contratos fijan los plazos de entrega del cliente.")
    [line] = res["lines"]
    assert spans(line["text"], line["marks"]) == [("contratos", "term"), ("plazos de entrega", "term")]
    m = line["marks"][0]
    assert m["translations"] == ["contratto"] and m["forbidden"] == ["accordo"] and m["term"] == "contrato"
    assert res["summary"] == {"hits": 2, "forbidden": 0}


def test_check_draft_translation_flags_forbidden_and_approved(client):
    cid = make_corpus(client, "es", "chk2")
    term(client, cid)
    term(client, cid, tgt_term="accordo", status="forbidden")
    term(client, cid, src_term="plazo de entrega", tgt_term="termine di consegna")
    res = check(client, cid, "Il contratto e l'accordo fissano i termini di consegna.\n\nUn altro accordo.", lang="it")
    assert len(res["lines"]) == 2
    first = res["lines"][0]
    assert spans(first["text"], first["marks"]) == [("contratto", "term"), ("accordo", "forbidden"),
                                                          ("termini di consegna", "term")]
    bad = first["marks"][1]
    assert bad["translations"] == ["contratto"] and bad["of"] == "contrato"
    assert res["summary"] == {"hits": 2, "forbidden": 2}


def test_the_termbase_is_per_project_and_cached_fresh(client):
    p = make_project(client)
    pid, cid = p["id"], p["source_corpus_id"]
    other = make_corpus(client, "es", "another project")
    t = term(client, project_id=pid)
    assert check(client, cid, "El contrato.")["summary"]["hits"] == 1
    assert check(client, other, "El contrato.")["summary"]["hits"] == 0       # another project's entry
    client.delete(f"/api/terms/{t['id']}")
    assert check(client, cid, "El contrato.")["summary"]["hits"] == 0         # the cache follows edits


def test_check_text_validation(client):
    cid = make_corpus(client, "es", "chk3")
    assert client.post(f"/api/corpora/{cid}/check-text", json={"text": "  "}).status_code == 400
    assert client.post(f"/api/corpora/{cid}/check-text", json={"text": "x", "lang": "xx"}).status_code == 400
    assert client.post("/api/corpora/99999/check-text", json={"text": "x"}).status_code == 404


def test_check_text_refuses_a_language_outside_the_pair(client):
    cid = make_corpus(client, "es", "chk4")                                   # es -> it
    with languages._session() as conn:
        conn.execute("INSERT OR IGNORE INTO languages (code,name,model_size,tesseract) VALUES ('fr','French',NULL,'')")
    languages._invalidate()
    try:
        r = client.post(f"/api/corpora/{cid}/check-text", json={"text": "Le contrat.", "lang": "fr"})
        assert r.status_code == 400 and "es" in r.json()["detail"] and "it" in r.json()["detail"]
    finally:
        with languages._session() as conn:
            conn.execute("DELETE FROM languages WHERE code='fr'")
        languages._invalidate()


def test_bilingual_lines_carry_term_and_forbidden_offsets(client, pair):
    es, it = pair
    term(client, es)
    term(client, es, src_term="plazo de entrega", tgt_term="termine di consegna")
    term(client, es, tgt_term="accordo", status="forbidden")
    lines = client.get(f"/api/corpora/{es}/bilingual", params={"q": "contrato"}).json()["lines"]
    assert lines
    ln = lines[0]
    assert spans(ln["source"], ln["source_terms"]) == [("contrato", "term")]
    assert spans(ln["target"], ln["target_terms"]) == [("contratto", "term")]
    assert ln["source_marks"] and ln["target_marks"] is not None                    # old fields stay
    plazo = client.get(f"/api/corpora/{es}/bilingual", params={"q": "plazo"}).json()["lines"][0]
    assert spans(plazo["source"], plazo["source_terms"]) == [("plazo de entrega", "term")]
    assert spans(plazo["target"], plazo["target_terms"]) == [("termine di consegna", "term")]


def test_forbidden_translation_in_an_aligned_target_is_flagged(client, pair):
    es, it = pair
    term(client, es, tgt_term="contratto", status="forbidden")
    term(client, es, tgt_term="accordo")
    ln = client.get(f"/api/corpora/{es}/bilingual", params={"q": "contrato"}).json()["lines"][0]
    assert spans(ln["target"], ln["target_terms"]) == [("contratto", "forbidden")]
    assert ln["target_terms"][0]["translations"] == ["accordo"]
    # searching from the target side marks the same thing in the target-language segment
    ln = client.get(f"/api/corpora/{it}/bilingual", params={"q": "contratto"}).json()["lines"][0]
    assert spans(ln["source"], ln["source_terms"]) == [("contratto", "forbidden")]


def test_csv_exports_are_unchanged(client, pair):
    es, _ = pair
    term(client, es)
    for path, q in ((f"/api/corpora/{es}/bilingual", "contrato"), (f"/api/corpora/{es}/concordance", "contrato")):
        head = client.get(path, params={"q": q, "format": "csv"}).text.splitlines()[0]
        assert "terms" not in head and "span" not in head and "marks" not in head


def test_kwic_lines_carry_term_offsets(client):
    cid = make_corpus(client, "es", "kwic")
    add(client, cid, "El cliente firma los contratos de arrendamiento hoy mismo. Otro texto sin nada.")
    term(client, cid)
    term(client, cid, src_term="contrato de arrendamiento", tgt_term="contratto di locazione")
    [ln] = client.get(f"/api/corpora/{cid}/concordance", params={"q": "contrato", "width": 6}).json()["lines"]
    assert spans(ln["node"], ln["node_terms"]) == [("contratos", "term")]
    # the longer term crosses into the right context: the node part and the context part are both marked
    assert spans(ln["right"], ln["right_terms"]) == [("de arrendamiento", "term")]
    assert ln["left_terms"] == []


VARIANT_TEXT = "Il contratto e l'accordo fissano i termini di consegna.\n\nUn patto, una intesa e un vecchio negozio."


def variant_termbase(client):
    """An es -> it termbase with an approved, a forbidden, an admitted, a candidate and a superseded translation of
    one concept, plus an approved multi-word term: the created rows by target term."""
    cid = make_corpus(client, "es", "variants")
    entries = [{}, {"tgt_term": "accordo", "status": "forbidden"}, {"tgt_term": "patto", "status": "admitted"},
               {"tgt_term": "intesa", "status": "candidate"}, {"tgt_term": "negozio", "status": "superseded"},
               {"src_term": "plazo de entrega", "tgt_term": "termine di consegna"}]
    project_id = next(c for c in client.get("/api/corpora").json() if c["id"] == cid)["project_id"]
    return cid, project_id, {e.get("tgt_term", "contratto"): term(client, cid, **e)["id"] for e in entries}


def find_in(project_id, text, **kw):
    with db.session() as conn:
        return [(p["text"], termhits.find(conn, project_id, "it", p["tokens"], **kw))
                for p in termhits.annotate_text(text, "it")]


def test_variant_mode_marks_admitted_and_candidate_translations(client):
    _, pid, ids = variant_termbase(client)
    first, second = find_in(pid, VARIANT_TEXT, variants=True)
    assert [(s, k, m["statuses"]) for (s, k), m in zip(spans(*first), first[1], strict=True)] == [
        ("contratto", "term", ["approved"]), ("accordo", "forbidden", ["forbidden"]),
        ("termini di consegna", "term", ["approved"])]
    assert [(s, k, m["statuses"]) for (s, k), m in zip(spans(*second), second[1], strict=True)] == [
        ("patto", "variant", ["admitted"]), ("intesa", "variant", ["candidate"]),
        ("negozio", "variant", ["superseded"])]
    assert [m["ids"] for m in second[1]] == [[ids[t]] for t in ("patto", "intesa", "negozio")]
    assert second[1][0]["of"] == "contrato" and second[1][0]["translations"] == ["contratto"]


def test_default_mode_is_unchanged(client):
    _, pid, ids = variant_termbase(client)
    default = find_in(pid, VARIANT_TEXT)
    assert default == find_in(pid, VARIANT_TEXT, variants=False)
    (_, first), (_, second) = default
    assert second == []                                               # no variant marks
    assert first == [
        {"start": 3, "end": 12, "kind": "term", "term": "contratto", "of": "contrato", "translations": [],
         "forbidden": [], "ids": [ids["contratto"]]},
        {"start": 17, "end": 24, "kind": "forbidden", "term": "accordo", "of": "contrato",
         "translations": ["contratto"], "forbidden": [], "ids": [ids["accordo"]]},
        {"start": 35, "end": 54, "kind": "term", "term": "termine di consegna", "of": "plazo de entrega",
         "translations": [], "forbidden": [], "ids": [ids["termine di consegna"]]}]
    # the variant index is cached apart: asking for it does not leak into the default mode
    find_in(pid, VARIANT_TEXT, variants=True)
    assert find_in(pid, VARIANT_TEXT) == default


def test_check_text_output_unchanged(client):
    cid, _, ids = variant_termbase(client)
    assert check(client, cid, VARIANT_TEXT, lang="it") == {"lang": "it", "lines": [
        {"text": "Il contratto e l'accordo fissano i termini di consegna.", "marks": [
            {"start": 3, "end": 12, "kind": "term", "term": "contratto", "of": "contrato", "translations": [],
             "forbidden": [], "ids": [ids["contratto"]]},
            {"start": 17, "end": 24, "kind": "forbidden", "term": "accordo", "of": "contrato",
             "translations": ["contratto"], "forbidden": [], "ids": [ids["accordo"]]},
            {"start": 35, "end": 54, "kind": "term", "term": "termine di consegna", "of": "plazo de entrega",
             "translations": [], "forbidden": [], "ids": [ids["termine di consegna"]]}]},
        {"text": "Un patto, una intesa e un vecchio negozio.", "marks": []}],
        "summary": {"hits": 2, "forbidden": 1}}


def test_annotate_text_has_no_character_limit():
    text = "\n\n".join(["Il contratto è firmato."] * 1500)
    assert len(text) > termhits.MAX_CHECK_CHARS
    paragraphs = termhits.annotate_text(text, "it")
    assert len(paragraphs) == 1500
    assert paragraphs[0]["text"] == "Il contratto è firmato."
    assert [t["form"] for t in paragraphs[0]["tokens"]][:2] == ["Il", "contratto"]


def test_a_synonym_shows_the_translations_of_its_concept(client):
    cid = make_corpus(client, "es", "syn")
    concept = term(client, cid, src_term="vivienda", tgt_term="abitazione")["concept_id"]
    term(client, cid, src_term="domicilio", tgt_term="", status="candidate", concept_id=concept)
    [mark] = check(client, cid, "El domicilio está cerrado.")["lines"][0]["marks"]
    assert mark["translations"] == ["abitazione"]


def test_approved_beats_forbidden_for_one_translation_of_a_concept(client):
    cid = make_corpus(client, "es", "clash")
    concept = term(client, cid, src_term="vivienda", tgt_term="alloggio")["concept_id"]
    other = term(client, cid, src_term="domicilio", tgt_term="Alloggio", concept_id=concept)["id"]
    with db.session() as conn:     # the API gives synonyms one status; older and imported rows may disagree
        conn.execute("UPDATE terms SET status='forbidden' WHERE id=?", (other,))
    [mark] = check(client, cid, "El domicilio está cerrado.")["lines"][0]["marks"]
    assert mark["translations"] == ["alloggio"] and mark["forbidden"] == []
    [mark] = check(client, cid, "L'alloggio è chiuso.", lang="it")["lines"][0]["marks"]
    assert mark["kind"] == "term"
