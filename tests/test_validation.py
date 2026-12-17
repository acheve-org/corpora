"""Validate a translation: the termbase check (one row per concept of the source, flagged by what the translation
uses) and the highlighted translation."""
import pytest

from corpora import db, nlp, validation

from .helpers import add, make_project, wait_for_jobs
from .test_projects import doc

ITALIAN = ("La corda è lunga e la sosta è sicura. Nella sosta si usa un nodo barcaiolo, e il compagno sale con "
           "la corda tesa perché la via non è facile.")


@pytest.fixture()
def project(client):
    return make_project(client)


def term(client, project, src_term, tgt_term, status="approved", concept_id=None) -> dict:
    body = {"project_id": project["id"], "src_term": src_term, "tgt_term": tgt_term, "status": status}
    if concept_id is not None:
        body["concept_id"] = concept_id
    r = client.post("/api/terms", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def check(project, source: str, translation: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project["id"],)).fetchone()
        return validation.termbase_check(conn, row, source, translation)


def by_term(result: dict) -> dict:
    return {r["src_term"]: r for r in result["rows"]}


def test_forbidden_used_beats_missing(client, project):
    term(client, project, "pies de gato", "scarpette")
    term(client, project, "pies de gato", "ramponi", "forbidden")
    result = check(project, "Llevamos pies de gato. Los pies de gato aprietan.",
                   "Portiamo i ramponi. I ramponi stringono.")
    row = by_term(result)["pies de gato"]
    assert row["source_count"] == 2 and row["approved"] == [{"term": "scarpette", "count": 0}]
    assert row["variants"] == [{"term": "ramponi", "status": "forbidden", "count": 2, "other_concept": False}]
    assert row["flag"] == "forbidden used"
    assert result["summary"] == {"forbidden used": 1, "missing": 0, "mixed": 0, "as expected": 0, "not settled": 0}


def test_missing_when_no_approved_occurs(client, project):
    term(client, project, "arnés", "imbrago")
    term(client, project, "arnés", "imbracatura", "admitted")
    row = by_term(check(project, "El arnés.", "Con imbracatura."))["arnés"]
    assert row["approved"] == [{"term": "imbrago", "count": 0}]
    assert row["variants"] == [{"term": "imbracatura", "status": "admitted", "count": 1, "other_concept": False}]
    assert row["flag"] == "missing"


def test_mixed_needs_approved_and_another_variant(client, project):
    term(client, project, "arnés", "imbrago")
    term(client, project, "arnés", "imbracatura", "admitted")
    assert by_term(check(project, "El arnés. El arnés.", "Con imbrago.\nCon imbracatura."))["arnés"]["flag"] == "mixed"
    assert by_term(check(project, "El arnés. El arnés.", "Con imbrago. Con imbrago."))["arnés"]["flag"] == \
        "as expected"


def test_variant_of_another_concept_does_not_make_mixed(client, project):
    rope = term(client, project, "cuerda", "corda")                         # concept B: corda approved
    end = term(client, project, "cabo", "cima")                             # concept A: cima approved ...
    term(client, project, "cabo", "corda", "admitted", end["concept_id"])   # ... and corda admitted
    result = check(project, "La cuerda y el cabo.", "La corda e la cima.")
    rows = by_term(result)
    # the one "corda" is a merged mark (approved for B, admitted for A): it counts for both concepts
    assert rows["cuerda"]["approved"] == [{"term": "corda", "count": 1}] and rows["cuerda"]["variants"] == []
    assert rows["cuerda"]["concept_id"] == rope["concept_id"] and rows["cuerda"]["flag"] == "as expected"
    assert rows["cabo"]["approved"] == [{"term": "cima", "count": 1}]
    assert rows["cabo"]["variants"] == [{"term": "corda", "status": "admitted", "count": 1, "other_concept": True}]
    assert rows["cabo"]["flag"] == "as expected"
    # without its own concept in the source, corda is a plain variant of A again
    assert by_term(check(project, "El cabo.", "La corda e la cima."))["cabo"]["flag"] == "mixed"


def test_counts_alone_never_flag(client, project):
    term(client, project, "cuerda", "corda")
    row = by_term(check(project, "La cuerda. La cuerda. La cuerda. La cuerda. La cuerda.", "La corda."))["cuerda"]
    assert row["source_count"] == 5 and row["approved"] == [{"term": "corda", "count": 1}]
    assert row["flag"] == "as expected"


def test_unsettled_entry_is_not_flagged(client, project):
    term(client, project, "cuerda", "corda", "candidate")
    term(client, project, "cuerda", "fune", "candidate")
    result = check(project, "La cuerda.", "La corda.")
    row = by_term(result)["cuerda"]
    assert row["flag"] == "not settled" and row["approved"] == []
    assert row["variants"] == [{"term": "corda", "status": "candidate", "count": 1, "other_concept": False}]
    assert result["summary"] == {"forbidden used": 0, "missing": 0, "mixed": 0, "as expected": 0, "not settled": 1}


def test_concepts_absent_from_the_source_are_left_out(client, project):
    term(client, project, "cuerda", "corda")
    term(client, project, "arnés", "imbrago")
    result = check(project, "La cuerda.", "La corda e l'imbrago.")
    assert [r["src_term"] for r in result["rows"]] == ["cuerda"]


def test_inflected_forms_count_on_both_sides(client, project):
    term(client, project, "mosquetones", "moschettoni")
    row = by_term(check(project, "Un mosquetón y dos mosquetones.", "Un moschettone e due moschettoni."))["mosquetones"]
    assert row["source_count"] == 2 and row["approved"] == [{"term": "moschettoni", "count": 2}]
    assert row["flag"] == "as expected"


def test_synonyms_count_together_under_the_first_source_term(client, project):
    first = term(client, project, "cuerda", "corda")
    term(client, project, "soga", "corda", concept_id=first["concept_id"])
    row = by_term(check(project, "La cuerda y la soga.", "La corda e la corda."))["cuerda"]
    assert row["source_count"] == 2 and row["approved"] == [{"term": "corda", "count": 2}]


def test_rows_order_flagged_first_then_by_source_count(client, project):
    term(client, project, "cuerda", "corda")                       # as expected, 3x
    term(client, project, "arnés", "imbrago")                      # missing, 1x
    term(client, project, "cabo", "cima")                          # mixed, 1x
    term(client, project, "cabo", "estremità", "admitted")
    term(client, project, "pies de gato", "scarpette")             # forbidden used, 1x
    term(client, project, "pies de gato", "ramponi", "forbidden")
    term(client, project, "casco", "elmo", "candidate")            # not settled, 2x
    result = check(project, "La cuerda, la cuerda, la cuerda. El arnés. El cabo. Los pies de gato. El casco, el casco.",
                   "La corda. La cima e l'estremità. I ramponi. L'elmo.")
    assert [(r["src_term"], r["flag"]) for r in result["rows"]] == [
        ("pies de gato", "forbidden used"), ("arnés", "missing"), ("cabo", "mixed"),
        ("cuerda", "as expected"), ("casco", "not settled")]
    assert result["summary"] == {"forbidden used": 1, "missing": 1, "mixed": 1, "as expected": 1, "not settled": 1}


def test_highlights_carry_kinds_and_concepts(client, project):
    shoes = term(client, project, "pies de gato", "scarpette")
    term(client, project, "pies de gato", "ramponi", "forbidden")
    rope = term(client, project, "cuerda", "corda")
    end = term(client, project, "cabo", "cima")
    term(client, project, "cabo", "corda", "admitted", end["concept_id"])
    term(client, project, "arnés", "imbracatura", "admitted")      # not in the source: never highlighted
    translation = "Portiamo i ramponi.\n\nNiente da segnalare qui.\nLe scarpette, la corda e l'imbracatura."
    result = check(project, "Los pies de gato, la cuerda y el cabo.", translation)

    def spans(p):
        return [(p["text"][m["start"]:m["end"]], m["kinds"], m["concepts"]) for m in p["marks"]]

    s, r, e = shoes["concept_id"], rope["concept_id"], end["concept_id"]
    assert [spans(p) for p in result["highlights"]] == [
        [("ramponi", {s: "forbidden"}, [s])],
        [("scarpette", {s: "term"}, [s]), ("corda", {r: "term", e: "variant"}, sorted([r, e]))],
    ]
    assert result["highlights"][1]["text"] == "Le scarpette, la corda e l'imbracatura."


def test_forbidden_variant_approved_for_another_concept_sets_no_flag(client, project):
    rope = term(client, project, "cuerda", "corda")                         # B: corda approved
    end = term(client, project, "cabo", "cima")                             # A: cima approved, corda forbidden
    term(client, project, "cabo", "corda", "forbidden", end["concept_id"])
    result = check(project, "La cuerda y el cabo.", "La corda e la cima.")
    rows = by_term(result)
    assert rows["cabo"]["variants"] == [{"term": "corda", "status": "forbidden", "count": 1, "other_concept": True}]
    assert rows["cabo"]["flag"] == "as expected" and rows["cuerda"]["flag"] == "as expected"
    # the highlight agrees with the rows: corda is B's approved term, not a forbidden one
    marks = result["highlights"][0]["marks"]
    r, e = rope["concept_id"], end["concept_id"]
    assert [m["kinds"] for m in marks] == [{r: "term", e: "variant"}, {e: "term"}]


def test_highlight_kind_is_per_concept(client, project):
    end = term(client, project, "cabo", "cima")                             # A: cima approved, corda admitted
    term(client, project, "cabo", "corda", "admitted", end["concept_id"])
    knot = term(client, project, "nudo", "nodo")                            # C: nodo approved, corda forbidden
    term(client, project, "nudo", "corda", "forbidden", knot["concept_id"])
    result = check(project, "El cabo y el nudo.", "La corda.")
    a, c = end["concept_id"], knot["concept_id"]
    assert [m["kinds"] for m in result["highlights"][0]["marks"]] == [{a: "variant", c: "forbidden"}]


def test_highlight_ignores_concepts_absent_from_the_source(client, project):
    rope = term(client, project, "cuerda", "corda")                         # B: in the source
    term(client, project, "arnés", "imbrago")                               # X: not in the source ...
    term(client, project, "arnés", "corda", "forbidden")                    # ... forbids corda
    result = check(project, "La cuerda.", "La corda.")
    assert by_term(result)["cuerda"]["flag"] == "as expected"
    assert [m["kinds"] for m in result["highlights"][0]["marks"]] == [{rope["concept_id"]: "term"}]


def test_highlight_of_a_variant_only(client, project):
    term(client, project, "arnés", "imbrago")
    concept = term(client, project, "arnés", "imbracatura", "admitted")["concept_id"]
    result = check(project, "El arnés.", "Con imbracatura.")
    assert [m["kinds"] for m in result["highlights"][0]["marks"]] == [{concept: "variant"}]


# --------------------------------------------------------------------------- corpus evidence
def evidence(project, translation: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project["id"],)).fetchone()
        return validation.corpus_evidence(conn, row, list(nlp.annotate(translation, project["tgt_lang"])))


def items(result: dict) -> dict:
    return {i["item"]: i for i in result["items"]}


def test_evidence_skips_stopwords_numbers_propn_and_termbase_translations(client, project):
    doc(client, project["target_corpus_id"], "La parete è alta. La corda è lunga.")
    term(client, project, "pies de gato", "scarpette")
    term(client, project, "cintas exprés", "rinvii", "candidate")
    result = evidence(project, "Mario usa le scarpette sulla parete con 25 rinvii.")
    assert result["empty_target"] is False
    # Mario (proper noun), 25, the stopwords and the two termbase translations are left out
    assert set(items(result)) == {"usare", "parete"}
    assert items(result)["usare"] == {"item": "usare", "words": 1, "target_hits": 0, "target_docs": 0,
                                      "note": "not found"}
    assert items(result)["parete"] == {"item": "parete", "words": 1, "target_hits": 1, "target_docs": 1,
                                       "note": "rare"}


def test_evidence_word_rare_and_phrase_repeated_twice_not_in_target(client, project):
    doc(client, project["target_corpus_id"], "La parete è lunga. La corda è rossa. La corda è nuova. La corda è forte.")
    result = items(evidence(project, "La parete lunga e la corda verde. La parete lunga e la corda verde. "
                                     "Il sasso grigio."))
    assert result["parete"]["note"] == "rare" and result["lungo"]["note"] == "rare"
    assert result["verde"]["note"] == "not found" and "corda" not in result          # corda: 3 in the target
    assert result["parete lunga"] == {"item": "parete lunga", "words": 2, "target_hits": 0, "target_docs": 0,
                                      "note": "not found as a phrase"}
    assert "sasso grigio" not in result               # seen once in the translation
    assert "corda verde" not in result                # verde is already listed as not found


def test_evidence_max_25_least_evidence_first(client, project):
    doc(client, project["target_corpus_id"], "La torre del castello è antica.")
    nouns = ["albero", "cane", "gatto", "lago", "mare", "monte", "luna", "stella", "vento", "neve", "pioggia",
             "nuvola", "fiore", "foglia", "radice", "sasso", "isola", "collina", "strada", "ponte", "libro", "tavolo",
             "sedia", "finestra", "porta", "muro", "tetto", "giardino"]
    translation = "La torre. " + " ".join(f"Il {n} è qui." for n in nouns)
    result = evidence(project, translation)["items"]
    assert len(result) == 25
    assert all(i["target_hits"] == 0 for i in result) and "torre" not in [i["item"] for i in result]
    listed = [i["item"] for i in result]
    assert listed[:3] == ["albero", "cane", "gatto"]                 # then by first appearance


def test_evidence_skips_phrases_with_a_proper_noun(client, project):
    doc(client, project["target_corpus_id"], "La corda è lunga. Il monte è alto. Usiamo la corda.")
    result = items(evidence(project, "Saliamo sul Monte Bianco con la corda. Dal Monte Bianco si vede tutto. "
                                     "Usiamo Petzl Grigri spesso. Il Petzl Grigri tiene."))
    assert "monte bianco" not in result and "petzl grigri" not in result


def _many_phrases(client, project, n: int) -> str:
    """A translation repeating `n` two-word phrases, each word known to the Target corpus but no phrase."""
    doc(client, project["target_corpus_id"], "Rosso. " + " ".join(f"{w}." for w in NOUNS[:n]))
    return " ".join(f"Il {w} rosso. Il {w} rosso." for w in NOUNS[:n])


NOUNS = ["albero", "cane", "gatto", "lago", "mare", "monte", "luna", "stella", "vento", "neve", "pioggia",
         "nuvola", "fiore", "foglia", "radice", "sasso", "isola", "collina", "strada", "ponte", "libro", "tavolo",
         "sedia", "finestra", "porta", "muro", "tetto", "giardino", "bosco", "campo", "fiume", "prato"]


def test_evidence_phrase_lookups_stop_once_the_list_is_full(client, project, monkeypatch):
    translation = _many_phrases(client, project, 32)
    calls = []

    def no_hits(*args, **kwargs):
        calls.append(args[2])
        return []
    monkeypatch.setattr(validation.analysis, "_find_hits", no_hits)
    result = evidence(project, translation)["items"]
    assert len(calls) == validation.MAX_EVIDENCE              # no later phrase can enter the list
    assert [i["item"] for i in result if i["words"] == 2][:2] == ["albero rosso", "cane rosso"]


def test_evidence_phrase_lookups_are_capped(client, project, monkeypatch):
    translation = _many_phrases(client, project, 12)
    calls = []

    def found(*args, **kwargs):
        calls.append(args[2])
        return [{"doc_id": 1}]
    monkeypatch.setattr(validation.analysis, "_find_hits", found)
    monkeypatch.setattr(validation, "MAX_PHRASE_LOOKUPS", 5)
    assert not [i for i in evidence(project, translation)["items"] if i["words"] > 1]
    assert len(calls) == 5


def test_evidence_empty_target_side(client, project):
    assert evidence(project, "La parete lunga e la corda verde.") == {"empty_target": True, "items": []}


# --------------------------------------------------------------------------- the endpoint
SOURCE = "Llevamos pies de gato. Los pies de gato aprietan. El arnés está bien."
TRANSLATION = "Portiamo i ramponi. I ramponi stringono. L'imbrago va bene."


def climbing_terms(client, project) -> None:
    term(client, project, "pies de gato", "scarpette")
    term(client, project, "pies de gato", "ramponi", "forbidden")
    term(client, project, "arnés", "imbrago")


def validate(client, project, files=None, **data):
    return client.post(f"/api/projects/{project['id']}/validate", data=data, files=files)


def validated(client, project, files=None, **data) -> dict:
    r = validate(client, project, files, **data)
    assert r.status_code == 202, r.text
    jid = r.json()["job_id"]
    job = next(j for j in wait_for_jobs(client, project["source_corpus_id"]) if j["id"] == jid)
    assert job["status"] == "done" and job["kind"] == "validation", job
    return {"job_id": jid, **client.get(f"/api/jobs/{jid}/result").json()}


def test_validate_endpoint_with_source_document(client, project):
    climbing_terms(client, project)
    did = doc(client, project["source_corpus_id"], SOURCE, title="Manual de escalada")
    result = validated(client, project, files={"file": ("traduzione.txt", TRANSLATION.encode(), "text/plain")},
                       source_doc_id=str(did))
    assert result["kind"] == "validation"
    assert result["source_label"] == "Manual de escalada" and result["translation_label"] == "traduzione.txt"
    assert result["source_words"] is None and result["translation_pasted"] is False
    assert [(r["src_term"], r["flag"]) for r in result["rows"]] == [("pies de gato", "forbidden used"),
                                                                    ("arnés", "as expected")]
    assert result["summary"]["forbidden used"] == 1
    assert result["highlights"] and "items" in result["evidence"]


def test_validate_endpoint_with_pasted_passage(client, project):
    climbing_terms(client, project)
    doc(client, project["source_corpus_id"], SOURCE, title="Manual de escalada")
    result = validated(client, project, source_text="El arnés está bien puesto.", text=TRANSLATION)
    assert [r["src_term"] for r in result["rows"]] == ["arnés"]          # only the passage's terms
    assert result["source_label"] == "pasted passage, 5 words" and result["translation_label"] == "pasted text"
    assert result["source_words"] == 5 and result["translation_pasted"] is True


def test_validate_requires_exactly_one_source_and_one_translation(client, project):
    did = doc(client, project["source_corpus_id"], SOURCE)
    upload = {"file": ("t.txt", TRANSLATION.encode(), "text/plain")}
    assert validate(client, project, text=TRANSLATION).status_code == 400                       # no source
    assert validate(client, project, source_doc_id=str(did), source_text=SOURCE,
                    text=TRANSLATION).status_code == 400                                         # both sources
    assert validate(client, project, source_doc_id=str(did)).status_code == 400                 # no translation
    assert validate(client, project, upload, source_doc_id=str(did), text=TRANSLATION).status_code == 400   # both


def test_validate_foreign_document_404(client, project):
    other = make_project(client)
    foreign = doc(client, other["source_corpus_id"], SOURCE)
    target_side = doc(client, project["target_corpus_id"], TRANSLATION)
    trashed = doc(client, project["source_corpus_id"], SOURCE, title="trashed")
    assert client.delete(f"/api/documents/{trashed}").status_code in (200, 204)
    for did in (foreign, target_side, trashed, 987654):
        assert validate(client, project, source_doc_id=str(did), text=TRANSLATION).status_code == 404, did


def test_validate_trashed_project_404(client, project):
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert validate(client, project, source_text=SOURCE, text=TRANSLATION).status_code == 404


def test_validate_too_short_and_language_mismatch(client, project):
    r = validated_job(client, project, source_text=SOURCE, text="Corto.")
    assert r["status"] == "error"
    spanish = " ".join([SOURCE] * 4)
    r = validated_job(client, project, source_text=SOURCE, text=spanish)
    assert r["status"] == "error" and r["code"] == "language_mismatch"
    r = validated_job(client, project, source_text=SOURCE, text=spanish, force_language="true")
    assert r["status"] == "done"


def validated_job(client, project, **data) -> dict:
    r = validate(client, project, **data)
    assert r.status_code == 202, r.text
    return next(j for j in wait_for_jobs(client, project["source_corpus_id"]) if j["id"] == r.json()["job_id"])


def test_validate_long_translation_over_20000_chars(client, project):
    climbing_terms(client, project)
    translation = "\n".join(["Portiamo i ramponi sulla parete con la corda."] * 500)
    assert len(translation) > 20_000
    result = validated(client, project, source_text=SOURCE, text=translation)
    row = next(r for r in result["rows"] if r["src_term"] == "pies de gato")
    assert row["variants"][0]["count"] == 500 and row["flag"] == "forbidden used"


# --------------------------------------------------------------------------- repeated phrases
def phrases_of(text: str) -> list[tuple[str, int]]:
    return [(" ".join(words), times) for words, times, _ in validation.repeated_phrases(list(nlp.annotate(text, "es")))]


def test_repeated_phrases_have_no_stopword_at_the_edges():
    found = dict(phrases_of("El contrato fija el plazo de entrega. El plazo de entrega es esencial."))
    assert found["plazo de entrega"] == 2
    assert "plazo de" not in found and "de entrega" not in found


def test_phrases_inside_longer_repeats_are_dropped():
    text = "El contrato de alquiler vigente es claro. Revisar el contrato de alquiler vigente hoy."
    assert phrases_of(text) == [("contrato de alquiler vigente", 2)]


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
