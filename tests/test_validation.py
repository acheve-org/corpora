"""Validate a translation: the termbase check (one row per concept of the source, flagged by what the translation
uses) and the highlighted translation."""
import pytest

from corpora import db, validation

from .test_api import make_project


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
        return [(p["text"][m["start"]:m["end"]], m["kind"], m["concepts"]) for m in p["marks"]]

    assert [spans(p) for p in result["highlights"]] == [
        [("ramponi", "forbidden", [shoes["concept_id"]])],
        [("scarpette", "term", [shoes["concept_id"]]),
         ("corda", "term", sorted([rope["concept_id"], end["concept_id"]]))],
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
    assert [(m["kind"], m["concepts"]) for m in marks] == [
        ("term", sorted([rope["concept_id"], end["concept_id"]])), ("term", [end["concept_id"]])]


def test_highlight_ignores_concepts_absent_from_the_source(client, project):
    rope = term(client, project, "cuerda", "corda")                         # B: in the source
    term(client, project, "arnés", "imbrago")                               # X: not in the source ...
    term(client, project, "arnés", "corda", "forbidden")                    # ... forbids corda
    result = check(project, "La cuerda.", "La corda.")
    assert by_term(result)["cuerda"]["flag"] == "as expected"
    assert [(m["kind"], m["concepts"]) for m in result["highlights"][0]["marks"]] == [("term", [rope["concept_id"]])]


def test_highlight_of_a_variant_only(client, project):
    term(client, project, "arnés", "imbrago")
    concept = term(client, project, "arnés", "imbracatura", "admitted")["concept_id"]
    result = check(project, "El arnés.", "Con imbracatura.")
    assert [(m["kind"], m["concepts"]) for m in result["highlights"][0]["marks"]] == [("variant", [concept])]
