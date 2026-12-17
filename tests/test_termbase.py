import io
import sqlite3
import xml.etree.ElementTree as ET

import pytest
from openpyxl import load_workbook

from corpora import analysis, db
from corpora.terms import termbase, termexport

from .helpers import ES_TEXT, default_project, make_corpus, make_project
from .test_migrations import stop_at
from .test_projects import doc, project

XML = "{http://www.w3.org/XML/1998/namespace}lang"
NS3 = "{urn:iso:std:iso:30042:ed-2}"


def term(client, **fields):
    body = {"src_term": "contrato", "tgt_term": "contratto", "status": "approved",
            "project_id": default_project(client), **fields}
    return client.post("/api/terms", json=body)


@pytest.fixture(autouse=True)
def _clean_terms(client):
    with db.session() as conn:
        conn.execute("DELETE FROM terms")


# --------------------------------------------------------------------------- CRUD & validation
def test_term_languages_come_from_the_project(client):
    p = make_project(client, "it", "es")
    r = client.post("/api/terms", json={"project_id": p["id"], "src_term": "abitazione", "tgt_term": "vivienda",
                                        "status": "approved"})
    assert r.status_code == 201, r.text
    [row] = client.get("/api/terms", params={"project": p["id"]}).json()
    assert (row["src_lang"], row["tgt_lang"]) == ("it", "es")


def test_term_target_context_roundtrip(client):
    r = term(client, tgt_context="Il contratto è firmato.", evidence='{"hits": 9}')
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    [row] = [x for x in client.get("/api/terms").json() if x["id"] == tid]
    assert (row["tgt_context"], row["evidence"]) == ("Il contratto è firmato.", "")
    r = client.patch(f"/api/terms/{tid}", json={"tgt_context": "  Un altro contratto.  ", "evidence": "{}"})
    assert r.status_code == 200, r.text
    [row] = [x for x in client.get("/api/terms").json() if x["id"] == tid]
    assert (row["tgt_context"], row["evidence"]) == ("Un altro contratto.", "")
    assert term(client, src_term="plazo", tgt_context="x" * 2001).status_code in (400, 422)


def test_term_without_project_is_refused(client):
    assert client.post("/api/terms", json={"src_term": "x"}).status_code == 422
    assert client.get("/api/terms", params={"project": "none"}).status_code == 400


def test_all_projects_means_the_live_ones(client):
    gone = make_project(client)
    term(client, project_id=gone["id"])
    term(client, src_term="plazo")
    with db.session() as conn:
        conn.execute("UPDATE projects SET deleted_at=CURRENT_TIMESTAMP WHERE id=?", (gone["id"],))
    try:
        assert [t["src_term"] for t in client.get("/api/terms").json()] == ["plazo"]
    finally:
        with db.session() as conn:
            conn.execute("UPDATE projects SET deleted_at=NULL WHERE id=?", (gone["id"],))


def test_create_list_update_delete(client):
    pid = project(client)
    r = term(client, project_id=pid, pos="NOUN", domain="legal", context="El contrato establece las reglas.",
             origin="keyness")
    assert r.status_code == 201
    tid = r.json()["id"]
    [t] = client.get("/api/terms", params={"project": str(pid)}).json()
    assert (t["src_term"], t["tgt_term"], t["pos"], t["tgt_lang"]) == ("contrato", "contratto", "noun", "it")
    assert t["project"].startswith("Client")
    assert t["origin"] == "keyness" and t["status"] == "approved"

    patch = {"tgt_term": "il contratto", "notes": "  usar  siempre "}
    assert client.patch(f"/api/terms/{tid}", json=patch).status_code == 200
    t = client.get("/api/terms").json()[0]
    assert t["tgt_term"] == "il contratto" and t["notes"] == "usar  siempre" and t["domain"] == "legal"
    assert client.delete(f"/api/terms/{tid}").status_code == 204
    assert client.get("/api/terms").json() == []
    assert client.patch("/api/terms/999999", json={"notes": "x"}).status_code == 404


def test_validation(client):
    assert term(client, src_term="  ").status_code == 400
    assert term(client, status="maybe").status_code == 400
    assert term(client, pos="gerund").status_code == 400
    assert term(client, src_term="x" * 201).status_code == 400
    assert term(client, project_id=9999).status_code == 404
    r = term(client, tgt_term="", status="approved")
    assert r.status_code == 400 and "needs a translation" in r.json()["detail"]
    assert term(client, tgt_term="", status="candidate").status_code == 201             # candidates may be untranslated
    tid = client.get("/api/terms").json()[0]["id"]
    assert client.patch(f"/api/terms/{tid}", json={"status": "approved"}).status_code == 400
    assert client.patch(f"/api/terms/{tid}", json={"src_term": ""}).status_code == 400


def test_duplicates_are_rejected_case_insensitively_per_project(client):
    pid = project(client)
    assert term(client).status_code == 201
    assert term(client, src_term="Contrato", tgt_term="CONTRATTO").status_code == 409
    assert term(client, tgt_term="accordo").status_code == 201                          # another translation is fine
    assert term(client, project_id=pid).status_code == 201                              # same pair in another project
    other = term(client, src_term="plazo", tgt_term="termine").json()["id"]
    clash = {"src_term": "contrato", "tgt_term": "contratto"}
    assert client.patch(f"/api/terms/{other}", json=clash).status_code == 409


def test_deleting_a_project_deletes_its_terms(client):
    pid = project(client)
    term(client, project_id=pid)
    term(client)
    with db.session() as conn:                               # (the API moves a project to the Trash: Task 4)
        conn.execute("DELETE FROM corpora WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    assert [t["project"] for t in client.get("/api/terms").json()] == ["Test project"]


def test_list_filters(client):
    pid = project(client)
    term(client, project_id=pid)
    term(client, src_term="plazo", tgt_term="termine", status="candidate")
    term(client, src_term="Garantía", tgt_term="garanzia", status="forbidden")
    ids = lambda **p: [t["src_term"] for t in client.get("/api/terms", params=p).json()]  # noqa: E731
    default = str(default_project(client))
    assert ids(project=default) == ["Garantía", "plazo"] and ids(project=str(pid)) == ["contrato"]
    assert ids(status="approved,forbidden") == ["contrato", "Garantía"]
    assert ids(q="garan") == ["Garantía"] and ids(q="TERMINE") == ["plazo"] and ids(q="%") == []
    assert client.get("/api/terms", params={"project": "abc"}).status_code == 400


# --------------------------------------------------------------------------- examples
def test_example_sentences(client):
    cid = make_corpus(client)
    doc(client, cid, ES_TEXT, title="informe")
    res = client.get(f"/api/corpora/{cid}/examples", params={"q": "terminología", "limit": 3}).json()
    assert 1 <= len(res) <= 3
    assert all("erminolog" in e["sentence"] and e["doc"] == "informe" for e in res)
    assert len({e["sentence"] for e in res}) == len(res)
    assert client.get(f"/api/corpora/{cid}/examples", params={"q": "inexistente"}).json() == []
    assert client.get(f"/api/corpora/{cid}/examples", params={"q": "terminología", "tags": "nope"}).json() == []


# --------------------------------------------------------------------------- exports
ROWS = [
    dict(project_id=1, project="Acme", src_lang="es", tgt_lang="it", src_term="contrato", tgt_term="contratto",
         pos="noun", status="approved", domain="legal", definition="Acuerdo <entre> partes & más",
         notes="siempre", context="El contrato establece las reglas.", context_source="informe"),
    dict(project_id=1, project="Acme", src_lang="es", tgt_lang="it", src_term="Contrato", tgt_term="accordo",
         pos="noun", status="forbidden", domain="", definition="", notes="", context="", context_source=""),
    dict(project_id=1, project="Acme", src_lang="es", tgt_lang="it", src_term="plazo", tgt_term="",
         pos="", status="candidate", domain="", definition="", notes="", context="", context_source=""),
]


def test_tbx3_structure():
    root = ET.fromstring(termexport.to_tbx(ROWS, 3))
    assert root.tag == NS3 + "tbx" and root.get(XML) == "es" and root.get("type") == "TBX-Basic"
    entries = root.findall(f".//{NS3}conceptEntry")
    assert len(entries) == 2                                           # contrato+Contrato share a concept
    c = entries[0]
    assert c.find(f"{NS3}descrip[@type='subjectField']").text == "legal"
    src, tgt = c.findall(f"{NS3}langSec")
    assert (src.get(XML), tgt.get(XML)) == ("es", "it")
    assert src.find(f"{NS3}descrip[@type='definition']").text == "Acuerdo <entre> partes & más"   # escaped on the wire
    assert src.find(f"{NS3}termSec/{NS3}term").text == "contrato"
    assert src.find(f"{NS3}termSec/{NS3}descrip[@type='context']").text.startswith("El contrato")
    secs = tgt.findall(f"{NS3}termSec")
    assert [s.find(f"{NS3}term").text for s in secs] == ["contratto", "accordo"]
    status = [s.find(f"{NS3}termNote[@type='administrativeStatus']").text for s in secs]
    assert status == ["preferredTerm-admn-sts", "deprecatedTerm-admn-sts"]
    assert secs[0].find(f"{NS3}note").text == "siempre"
    assert entries[1].findall(f"{NS3}langSec")[0].get(XML) == "es" and len(entries[1].findall(f"{NS3}langSec")) == 1


def test_tbx_takes_the_first_non_empty_target_example_of_a_shared_translation():
    rows = [{**ROWS[0], "src_term": "contrato", "tgt_term": "contratto", "concept_id": 5, "tgt_context": ""},
            {**ROWS[0], "src_term": "acuerdo", "tgt_term": "Contratto", "concept_id": 5,
             "tgt_context": "Il contratto è firmato."}]
    root = ET.fromstring(termexport.to_tbx(rows, 3))
    [sec] = root.findall(f".//{NS3}langSec[@{XML}='it']/{NS3}termSec")
    assert sec.find(f"{NS3}descrip[@type='context']").text == "Il contratto è firmato."


def test_tbx2_structure():
    root = ET.fromstring(termexport.to_tbx(ROWS, 2))
    assert root.tag == "martif" and root.get("type") == "TBX" and root.get(XML) == "es"
    assert root.find(".//encodingDesc/p").text == "TBXBasicXCSV02.xcs"
    entries = root.findall(".//termEntry")
    assert len(entries) == 2
    tigs = entries[0].findall("langSet/tig")
    assert [t.find("term").text for t in tigs] == ["contrato", "contratto", "accordo"]
    assert tigs[1].find("termNote[@type='administrativeStatus']").text == "preferredTerm-admn-sts"
    assert entries[0].find("langSet[@{http://www.w3.org/XML/1998/namespace}lang='it']") is not None


def test_tbx_strips_control_characters_and_handles_empty():
    rows = [{**ROWS[0], "src_term": "con\x0btrato", "tgt_term": "ok"}]
    clean = termbase.clean({"src_term": rows[0]["src_term"], "src_lang": "es", "tgt_lang": "it"})
    assert clean["src_term"] == "contrato"
    assert ET.fromstring(termexport.to_tbx([], 3)).findall(f".//{NS3}conceptEntry") == []
    with pytest.raises(ValueError):
        termexport.to_tbx([], 4)


def test_csv_is_formula_safe():
    rows = [{**ROWS[0], "src_term": "=HYPERLINK(\"http://x\")", "notes": "+1"}]
    text = termexport.to_csv(rows)
    assert text.startswith("﻿Source term,Translation") and "'=HYPERLINK" in text and "'+1" in text


def test_xlsx_roundtrip_and_formula_safety():
    rows = [{**ROWS[0], "src_term": "=1+1", "tgt_term": "@x"}, ROWS[1]]
    ws = load_workbook(io.BytesIO(termexport.to_xlsx(rows))).active
    assert [c.value for c in ws[1]][:3] == ["Source term", "Translation", "Source language"]
    assert ws["A2"].value == "=1+1" and ws["A2"].data_type == "s"        # stored as text, not as a formula
    assert ws["B3"].value == "accordo" and ws.max_row == 3


def test_export_endpoint(client):
    pid = project(client)
    term(client, project_id=pid, domain="legal")
    term(client, project_id=pid, src_term="plazo", tgt_term="", status="candidate")
    term(client, src_term="otro", tgt_term="altro")
    r = client.get("/api/terms/export", params={"format": "tbx", "project": str(pid)})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    root = ET.fromstring(r.content)
    assert [t.text for t in root.iter(f"{NS3}term")] == ["contrato", "contratto"]          # approved only, this project
    both = client.get("/api/terms/export",
                      params={"format": "tbx2", "project": str(pid), "status": "approved,candidate"})
    assert sorted(t.text for t in ET.fromstring(both.content).iter("term")) == ["contrato", "contratto", "plazo"]
    csv_r = client.get("/api/terms/export", params={"format": "csv", "project": str(default_project(client))})
    assert csv_r.headers["content-type"].startswith("text/csv")
    assert "otro" in csv_r.text and "contrato" not in csv_r.text
    xl = client.get("/api/terms/export", params={"format": "xlsx"})
    assert load_workbook(io.BytesIO(xl.content)).active.max_row == 3                       # header + 2 approved
    assert client.get("/api/terms/export", params={"format": "doc"}).status_code == 400
    assert client.get("/api/terms/export", params={"project": "x"}).status_code == 400


# --------------------------------------------------------------------------- T10: statuses, sort, filters, bulk
def test_admitted_and_superseded_statuses(client):
    assert term(client, tgt_term="contratto", status="admitted").status_code == 201
    assert term(client, tgt_term="patto", status="superseded").status_code == 201
    assert term(client, tgt_term="", status="admitted").status_code == 400        # needs a translation
    assert term(client, tgt_term="", status="superseded").status_code == 400
    assert term(client, tgt_term="x", status="proposed").status_code == 400
    tid = term(client, src_term="plazo", tgt_term="", status="candidate").json()["id"]
    assert client.patch(f"/api/terms/{tid}", json={"status": "admitted"}).status_code == 400


def test_admitted_exports_as_admitted_and_candidate_has_no_status():
    rows = [dict(ROWS[0], status="approved"), dict(ROWS[0], tgt_term="patto", status="admitted"),
            dict(ROWS[0], tgt_term="vecchio", status="superseded"), dict(ROWS[0], tgt_term="nuovo", status="candidate")]
    root = ET.fromstring(termexport.to_tbx(rows, 3))
    secs = root.findall(f".//{NS3}langSec")[1].findall(f"{NS3}termSec")
    status = [(s.find(f"{NS3}term").text, getattr(s.find(f"{NS3}termNote[@type='administrativeStatus']"), "text", None))
              for s in secs]
    assert status == [("contratto", "preferredTerm-admn-sts"), ("patto", "admittedTerm-admn-sts"),
                      ("vecchio", "supersededTerm-admn-sts"), ("nuovo", None)]


def test_export_default_includes_admitted(client):
    term(client, src_term="a", tgt_term="b", status="approved")
    term(client, src_term="c", tgt_term="d", status="admitted")
    term(client, src_term="e", tgt_term="f", status="superseded")
    csv_r = client.get("/api/terms/export", params={"format": "csv"}).text
    assert "admitted" in csv_r and "superseded" not in csv_r


def test_sort_and_filters(client):
    pid = project(client)
    term(client, project_id=pid, src_term="zeta", tgt_term="z", domain="Legal", pos="noun")
    term(client, project_id=pid, src_term="Alfa", tgt_term="a", domain="tax", pos="verb", status="admitted")
    term(client, project_id=pid, src_term="beta", tgt_term="b", domain="legal", pos="noun", status="candidate")

    def names(**p):
        return [t["src_term"] for t in client.get("/api/terms", params=p).json()]

    assert names(sort="src_term") == ["Alfa", "beta", "zeta"]                  # case-insensitive
    assert names(sort="src_term", dir="desc") == ["zeta", "beta", "Alfa"]
    assert names(sort="tgt_term", dir="desc") == ["zeta", "beta", "Alfa"]
    assert names(domain="legal", sort="src_term") == ["beta", "zeta"]          # exact, case-insensitive
    assert names(pos="verb") == ["Alfa"]
    assert names(status="admitted,candidate", sort="src_term") == ["Alfa", "beta"]
    assert sorted(names(modified_since="2000-01-01")) == ["Alfa", "beta", "zeta"]
    assert names(modified_since="2999-01-01") == []
    assert client.get("/api/terms", params={"sort": "id; DROP TABLE terms"}).status_code == 400
    assert client.get("/api/terms", params={"modified_since": "yesterday"}).status_code == 400
    assert len(names(sort="status")) == 3                                      # nothing lost by sorting


def test_bulk_update_and_delete(client):
    a = term(client, src_term="a", tgt_term="x", status="candidate").json()["id"]
    b = term(client, src_term="b", tgt_term="y", status="candidate").json()["id"]
    c = term(client, src_term="c", tgt_term="", status="candidate").json()["id"]
    r = client.patch("/api/terms", json={"ids": [a, b], "status": "admitted", "domain": " legal  "})
    assert r.status_code == 200 and r.json() == {"updated": 2}
    rows = {t["src_term"]: t for t in client.get("/api/terms").json()}
    assert rows["a"]["status"] == rows["b"]["status"] == "admitted" and rows["a"]["domain"] == "legal"
    assert rows["c"]["status"] == "candidate"
    # all or nothing: c has no translation, so nothing changes
    bad = client.patch("/api/terms", json={"ids": [a, c], "status": "approved"})
    assert bad.status_code == 400 and "no translation" in bad.json()["detail"]
    assert {t["src_term"]: t["status"] for t in client.get("/api/terms").json()}["a"] == "admitted"
    assert client.patch("/api/terms", json={"ids": [], "status": "approved"}).status_code == 400
    assert client.patch("/api/terms", json={"ids": [a]}).status_code == 400
    assert client.patch("/api/terms", json={"ids": [a], "status": "bogus"}).status_code == 400
    assert client.post("/api/terms/delete", json={"ids": [a, c]}).json() == {"deleted": 2}
    assert [t["src_term"] for t in client.get("/api/terms").json()] == ["b"]
    assert client.post("/api/terms/delete", json={"ids": []}).status_code == 400


# --------------------------------------------------------------------------- migration
def test_v4_database_upgrades_to_v5(tmp_path, monkeypatch):
    stop_at(monkeypatch, 16)                                   # v17 clears working data
    conn = sqlite3.connect(tmp_path / "v4.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._V1 + db._V2 + db._V3 + db._V4 + "PRAGMA user_version = 4;")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('Client', 'es')")
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    conn.execute("INSERT INTO terms (src_lang,tgt_lang,src_term) VALUES ('es','it','a')")
    with pytest.raises(sqlite3.IntegrityError):                              # NULL project still enforces uniqueness
        conn.execute("INSERT INTO terms (src_lang,tgt_lang,src_term) VALUES ('es','it','A')")
    assert conn.execute("SELECT COUNT(*) FROM corpora").fetchone()[0] == 1


def test_examples_prefer_sentences_of_comfortable_length(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.migrate(conn)
    cid = conn.execute("INSERT INTO corpora (name, lang) VALUES ('c','es')").lastrowid
    did = conn.execute("INSERT INTO documents (corpus_id,title,text,text_hash,n_tokens) VALUES (?,?,?,?,?)",
                       (cid, "d", "x", "h", 0)).lastrowid
    short = ["casa", "es", "grande", "y", "bonita"]                                   # 5 tokens
    long_ = ["la", "casa"] + ["muy"] * 16 + ["grande"]                               # 19 tokens, closest to 18
    pos = 0
    for sent, words in enumerate([short, long_]):
        for w in words:
            conn.execute("INSERT INTO tokens VALUES (?,?,?,?,?,?,?,?,?,?)", (did, pos, sent, w, w, w, "NOUN", 1, 0, 1))
            pos += 1
    res = analysis.examples(conn, cid, "casa", "form", 2)
    assert [len(e["sentence"].split()) for e in res] == [19, 5]


# --------------------------------------------------------------------------- lemma matching
def test_lemma_matches_find_other_forms(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="muro")
    with db.session() as conn:
        got = termbase.lemma_matches(conn, pid, "es", "it", "Paredes")
    assert [m["src_term"] for m in got] == ["pared"]
    assert set(got[0]) == {"id", "src_term", "tgt_term", "status", "concept_id"}


def test_lemma_matches_phrases_by_lemma_sequence(client):
    pid = default_project(client)
    term(client, src_term="pared maestra", tgt_term="muro portante")
    with db.session() as conn:
        assert [m["src_term"] for m in termbase.lemma_matches(conn, pid, "es", "it", "paredes maestras")] \
            == ["pared maestra"]
        assert termbase.lemma_matches(conn, pid, "es", "it", "pared") == []


def test_lemma_matches_skip_trashed_and_excluded(client):
    pid = default_project(client)
    a = term(client, src_term="pared", tgt_term="muro").json()["id"]
    with db.session() as conn:
        assert termbase.lemma_matches(conn, pid, "es", "it", "paredes", exclude_id=a) == []
    client.delete(f"/api/terms/{a}")
    with db.session() as conn:
        assert termbase.lemma_matches(conn, pid, "es", "it", "paredes") == []


def test_suggested_lemma_only_for_single_inflected_words():
    assert termbase.suggested_lemma("paredes", "es") == "pared"
    assert termbase.suggested_lemma("pared", "es") is None
    assert termbase.suggested_lemma("Pared", "es") is None
    assert termbase.suggested_lemma("paredes maestras", "es") is None


def test_check_lemma_duplicate_same_translation_any_case(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="Muro")
    with db.session() as conn:
        with pytest.raises(termbase.TermConflict):
            termbase.check_lemma_duplicate(conn, pid, "es", "it", "paredes", "muro")
        termbase.check_lemma_duplicate(conn, pid, "es", "it", "paredes", "parete")


def test_lemma_lookup_reports_matches_and_the_lemma(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="muro")
    r = client.get("/api/terms/lemma-matches", params={"project_id": pid, "src_term": "paredes"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["lemma"] == "pared"
    assert [(m["src_term"], m["tgt_term"]) for m in body["matches"]] == [("pared", "muro")]
    blank = client.get("/api/terms/lemma-matches", params={"project_id": pid, "src_term": "  "}).json()
    assert blank == {"lemma": None, "matches": []}
    assert client.get("/api/terms/lemma-matches", params={"project_id": 999999, "src_term": "x"}).status_code == 404


def test_same_lemma_same_translation_is_refused(client):
    term(client, src_term="pared", tgt_term="muro")
    r = term(client, src_term="paredes", tgt_term="MURO")
    assert r.status_code == 409 and r.json()["detail"] == "This term and translation are already in the termbase"


def test_same_lemma_other_translation_is_a_synonym(client):
    a = term(client, src_term="pared", tgt_term="muro").json()
    b = term(client, src_term="paredes", tgt_term="parete")
    assert b.status_code == 201 and b.json()["concept_id"] == a["concept_id"]


def test_two_untranslated_forms_are_duplicates(client):
    assert term(client, src_term="pared", tgt_term="", status="candidate").status_code == 201
    assert term(client, src_term="paredes", tgt_term="", status="candidate").status_code == 409


def test_editing_keeps_its_own_lemma(client):
    tid = term(client, src_term="pared", tgt_term="muro").json()["id"]
    assert client.patch(f"/api/terms/{tid}", json={"notes": "x"}).status_code == 200
    assert client.patch(f"/api/terms/{tid}", json={"src_term": "paredes"}).status_code == 200


def test_editing_into_a_lemma_duplicate_is_refused(client):
    term(client, src_term="pared", tgt_term="muro")
    tid = term(client, src_term="tabique", tgt_term="muro").json()["id"]
    assert client.patch(f"/api/terms/{tid}", json={"src_term": "paredes"}).status_code == 409


def test_an_existing_lemma_duplicate_can_still_be_saved_from_the_dialog(client):
    pid = default_project(client)
    term(client, src_term="pared", tgt_term="muro")
    with db.session() as conn:                     # a duplicate from before lemma matching, so in its own concept
        conn.execute("""INSERT INTO terms (project_id, src_lang, tgt_lang, src_term, tgt_term, status, concept_id)
                        VALUES (?, 'es', 'it', 'paredes', 'muro', 'approved', 999)""", (pid,))
        tid = conn.execute("SELECT id FROM terms WHERE src_term='paredes'").fetchone()[0]
    draft = {"src_term": "paredes", "tgt_term": "muro", "status": "admitted", "notes": "fixed typo"}
    assert client.patch(f"/api/terms/{tid}", json=draft).status_code == 200
    assert client.patch(f"/api/terms/{tid}", json={**draft, "src_term": "Paredes", "tgt_term": "MURO"}).status_code \
        == 200
    assert client.patch(f"/api/terms/{tid}", json={**draft, "tgt_term": "parete"}).status_code == 200
    assert client.patch(f"/api/terms/{tid}", json={**draft, "tgt_term": "muro"}).status_code == 409


def test_the_terms_of_a_trashed_project_cannot_be_changed_or_deleted(client):
    p = make_project(client)
    made = term(client, project_id=p["id"], src_term="cuerda", tgt_term="corda").json()
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204

    assert client.patch(f"/api/terms/{made['id']}", json={"notes": "x"}).status_code == 404
    assert client.delete(f"/api/terms/{made['id']}").status_code == 404
    bulk = client.patch("/api/terms", json={"ids": [made["id"]], "domain": "escalada"})
    assert bulk.status_code == 400, bulk.text
    assert client.post("/api/terms/delete", json={"ids": [made["id"]]}).json() == {"deleted": 0}
    with db.session() as conn:
        row = conn.execute("SELECT notes, domain, deleted_at FROM terms WHERE id=?", (made["id"],)).fetchone()
    assert tuple(row) == ("", "", None)
