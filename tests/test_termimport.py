"""Glossary import. No real CAT-tool files exist yet: every fixture is built from Corpora's own export
(termexport) or from docs/samples, so these tests prove the round trip, not compatibility with any CAT tool."""
import io
import json
import time
from pathlib import Path

import pytest
from openpyxl import Workbook

from corpora import db
from corpora.terms import termimport

from .helpers import make_project
from .test_projects import project

SAMPLES = Path(__file__).parent.parent / "docs" / "samples"
FIELDS = ("src_lang", "tgt_lang", "src_term", "tgt_term", "pos", "status", "domain", "definition", "notes", "context")
MAPPING = {"src_term": 0, "tgt_term": 1, "src_lang": 2, "tgt_lang": 3, "pos": 4, "status": 5, "domain": 6,
           "definition": 7, "notes": 8, "context": 9, "tgt_context": 11, "src_gender": 13, "src_number": 14,
           "src_note": 15, "tgt_gender": 16, "tgt_number": 17, "tgt_note": 18, "concept": 19}

ENTRIES = [
    dict(src_term="contrato", tgt_term="contratto", pos="noun", status="approved", domain="legal",
         definition="Acuerdo entre partes", notes="siempre", context="El contrato establece las reglas."),
    dict(src_term="contrato", tgt_term="accordo", pos="noun", status="forbidden", domain="legal",
         definition="Acuerdo entre partes", context="El contrato establece las reglas."),
    dict(src_term="demanda", tgt_term="causa", pos="noun", status="admitted"),
    dict(src_term="Rescindir", tgt_term="risolvere", pos="verb", status="superseded"),
    dict(src_term="cláusula", tgt_term="", status="candidate"),
    dict(src_term="=cmd", tgt_term="clausola", status="candidate"),
]


@pytest.fixture(autouse=True)
def _clean_terms(client):
    with db.session() as conn:
        conn.execute("DELETE FROM terms")


def seed(client, pid, entries=ENTRIES):
    for e in entries:
        r = client.post("/api/terms", json={"src_lang": "es", "tgt_lang": "it", "project_id": pid, **e})
        assert r.status_code == 201, r.text


def entries_of(client, pid):
    rows = client.get("/api/terms", params={"project": str(pid)}).json()
    return sorted(tuple(r[f] for f in FIELDS) for r in rows)


def do_import(client, name, data, *, dry_run=False, **form):
    form = {"dry_run": str(dry_run).lower(), **{k: v if isinstance(v, str) else json.dumps(v)
                                                 for k, v in form.items()}}
    return client.post("/api/terms/import", files={"file": (name, data)}, data=form)


# --------------------------------------------------------------------------- round trips
@pytest.mark.parametrize("fmt", ["tbx", "tbx2"])
def test_tbx_round_trip(client, fmt):
    a, b = project(client), project(client)
    seed(client, a)
    data = client.get("/api/terms/export", params={"format": fmt, "project": str(a), "status": ",".join(
        ["candidate", "approved", "admitted", "superseded", "forbidden"])}).content
    r = do_import(client, "termbase.tbx", data, project_id=str(b))
    assert r.status_code == 200, r.text
    assert r.json()["to_add"] == len(ENTRIES) and r.json()["rejected"] == 0
    assert entries_of(client, b) == entries_of(client, a)


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_spreadsheet_round_trip(client, fmt):
    a, b = project(client), project(client)
    seed(client, a)
    name = f"termbase.{fmt}"
    data = client.get("/api/terms/export", params={"format": fmt, "project": str(a), "status": ",".join(
        ["candidate", "approved", "admitted", "superseded", "forbidden"])}).content
    pre = client.post("/api/terms/import/preview", files={"file": (name, data)}, data={"project_id": str(b)}).json()
    assert pre["kind"] == "sheet" and pre["header"] is True and pre["mapping"] == MAPPING
    r = do_import(client, name, data, project_id=str(b), mapping=pre["mapping"])
    assert r.status_code == 200, r.text
    assert r.json()["to_add"] == len(ENTRIES)
    assert entries_of(client, b) == entries_of(client, a)


@pytest.mark.parametrize("fmt", ["csv", "xlsx", "tbx", "tbx2"])
def test_export_and_import_keep_target_context(client, fmt):
    a, b = project(client), project(client)
    seed(client, a, [dict(src_term="contrato", tgt_term="contratto", status="approved",
                          context="El contrato establece las reglas.", tgt_context="Il contratto è firmato.")])
    data = client.get("/api/terms/export", params={"format": fmt, "project": str(a)}).content
    name = f"termbase.{'tbx' if fmt.startswith('tbx') else fmt}"
    form: dict = {"project_id": str(b)}
    if not fmt.startswith("tbx"):
        form["mapping"] = client.post("/api/terms/import/preview", files={"file": (name, data)},
                                      data={"project_id": str(b)}).json()["mapping"]
    r = do_import(client, name, data, **form)
    assert r.status_code == 200, r.text
    [row] = client.get("/api/terms", params={"project": str(b)}).json()
    assert (row["context"], row["tgt_context"]) == ("El contrato establece las reglas.", "Il contratto è firmato.")


@pytest.mark.parametrize("header", ["Target context", "contexto meta", "Contesto destinazione"])
def test_target_context_header_aliases(client, header):
    pid = project(client)
    data = csv_bytes(f"Source term,Translation,{header}", "plazo,termine,Il termine scade domani.")
    pre = client.post("/api/terms/import/preview", files={"file": ("t.csv", data)},
                      data={"project_id": str(pid)}).json()
    assert pre["mapping"]["tgt_context"] == 2
    assert do_import(client, "t.csv", data, project_id=str(pid), mapping=pre["mapping"]).status_code == 200
    [row] = client.get("/api/terms", params={"project": str(pid)}).json()
    assert row["tgt_context"] == "Il termine scade domani."


def test_reversed_sheet_row_swaps_the_examples(client):
    pid = project(client)
    data = csv_bytes("Source term,Translation,Source language,Target language,Example,Target context",
                     "contratto,contrato,it,es,Il contratto è firmato.,El contrato establece las reglas.")
    pre = client.post("/api/terms/import/preview", files={"file": ("t.csv", data)},
                      data={"project_id": str(pid)}).json()
    assert do_import(client, "t.csv", data, project_id=str(pid), mapping=pre["mapping"]).status_code == 200
    [row] = client.get("/api/terms", params={"project": str(pid)}).json()
    assert (row["src_term"], row["context"], row["tgt_context"]) == (
        "contrato", "El contrato establece las reglas.", "Il contratto è firmato.")


def test_sample_files_import(client):
    for sample in ("termbase-sample.tbx", "termbase-sample-tbx2.tbx"):
        pid = project(client)
        r = do_import(client, sample, (SAMPLES / sample).read_bytes(), project_id=str(pid))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["to_add"] > 5 and body["rejected"] == 0 and (body["src_lang"], body["tgt_lang"]) == ("es", "it")
        assert body["swapped"] is False


# --------------------------------------------------------------------------- dry run and duplicate report
def csv_bytes(*lines):
    return ("\n".join(lines) + "\n").encode()


def test_dry_run_stores_nothing_and_reports_duplicates_and_rejections(client):
    pid = project(client)
    seed(client, pid, [dict(src_term="contrato", tgt_term="contratto", status="approved")])
    data = csv_bytes("Source;Translation;Status",
                     "Contrato;CONTRATTO;approved",       # duplicate of the termbase, case-insensitive
                     "demanda;causa;",                     # new, no status -> candidate
                     "demanda;Causa;admitted",             # repeated in the file
                     "juicio;;approved",                   # approved without a translation
                     ";x;",                                # no source term
                     "pleito;lite;maybe",                  # unknown status
                     "fallo;sentenza;approved")
    args = dict(project_id=str(pid), mapping={"src_term": 0, "tgt_term": 1, "status": 2})
    dry = do_import(client, "g.csv", data, dry_run=True, **args).json()
    assert (dry["to_add"], dry["duplicates"], dry["rejected"], dry["total"], dry["applied"]) == (2, 2, 3, 7, False)
    assert [(x["row"], x["src_term"]) for x in dry["duplicate_rows"]] == [(2, "Contrato"), (4, "demanda")]
    reasons = {x["row"]: x["reason"] for x in dry["rejected_rows"]}
    assert "needs a translation" in reasons[5] and "source term is required" in reasons[6]
    assert "Unknown status" in reasons[7]
    assert len(client.get("/api/terms", params={"project": str(pid)}).json()) == 1      # nothing stored
    done = do_import(client, "g.csv", data, **args).json()
    assert done["applied"] and done["to_add"] == 2
    rows = {r["src_term"]: r for r in client.get("/api/terms", params={"project": str(pid)}).json()}
    assert rows["demanda"]["status"] == "candidate" and rows["fallo"]["status"] == "approved"
    # importing the same file again adds nothing
    again = do_import(client, "g.csv", data, **args).json()
    assert again["to_add"] == 0 and again["duplicates"] == 4


def test_import_skips_same_lemma_same_translation_and_groups_synonyms(client):
    pid = project(client)
    data = csv_bytes("Source;Translation", "pared;muro", "paredes;muro", "paredes;parete")
    args = dict(project_id=str(pid), mapping={"src_term": 0, "tgt_term": 1})
    dry = do_import(client, "l.csv", data, dry_run=True, **args).json()
    assert (dry["to_add"], dry["duplicates"]) == (2, 1)
    assert [x["row"] for x in dry["duplicate_rows"]] == [3]
    assert do_import(client, "l.csv", data, **args).json()["applied"]
    rows = client.get("/api/terms", params={"project": str(pid)}).json()
    assert sorted(r["src_term"] for r in rows) == ["pared", "paredes"]
    assert len({r["concept_id"] for r in rows}) == 1


def test_import_skips_a_lemma_of_an_existing_entry(client):
    pid = project(client)
    seed(client, pid, [dict(src_term="pared", tgt_term="muro", status="approved")])
    data = csv_bytes("Source;Translation", "Paredes;Muro")
    dry = do_import(client, "l.csv", data, dry_run=True, project_id=str(pid),
                    mapping={"src_term": 0, "tgt_term": 1}).json()
    assert (dry["to_add"], dry["duplicates"]) == (0, 1)


def test_header_off_tsv_and_default_status(client):
    pid = project(client)
    data = b"contrato\tcontratto\nnotario\tnotaio\n"
    r = do_import(client, "g.tsv", data, project_id=str(pid), header=False,
                  mapping={"src_term": 0, "tgt_term": 1}, default_status="approved")
    assert r.json()["to_add"] == 2
    assert {x["status"] for x in client.get("/api/terms", params={"project": str(pid)}).json()} == {"approved"}


def test_xlsx_mapping_of_arbitrary_columns(client):
    wb = Workbook()
    ws = wb.active
    ws.append(["id", "IT", "ES", "remarks"])
    ws.append([1, "contratto", "contrato", "ok"])
    out = io.BytesIO()
    wb.save(out)
    pid = project(client)
    r = do_import(client, "g.xlsx", out.getvalue(), project_id=str(pid),
                  mapping={"src_term": 2, "tgt_term": 1, "notes": 3})
    assert r.json()["to_add"] == 1
    row = client.get("/api/terms", params={"project": str(pid)}).json()[0]
    assert (row["src_term"], row["tgt_term"], row["notes"]) == ("contrato", "contratto", "ok")


def test_row_language_columns_and_bad_language(client):
    pid = project(client)
    data = csv_bytes("a,b,c", "contrato,contratto,es", "contratto,contrato,it", "xx,yy,zz")
    r = do_import(client, "g.csv", data, project_id=str(pid), mapping={"src_term": 0, "tgt_term": 1, "src_lang": 2})
    body = r.json()
    assert body["to_add"] == 1 and body["rejected"] == 2      # it -> it and zz -> it are not the project's pair
    assert [x["reason"] for x in body["rejected_rows"]] == [
        "Language pair it → it is not this project's (es → it)",
        "Language pair zz → it is not this project's (es → it)"]


def test_sheet_columns_follow_project_direction(client):
    pid = make_project(client, "it", "es")["id"]
    r = do_import(client, "g.csv", csv_bytes("source,target", "contratto,contrato"), project_id=str(pid),
                  mapping={"src_term": 0, "tgt_term": 1})
    assert r.status_code == 200, r.text
    assert (r.json()["src_lang"], r.json()["tgt_lang"], r.json()["swapped"]) == ("it", "es", False)
    row = client.get("/api/terms", params={"project": str(pid)}).json()[0]
    assert (row["src_lang"], row["tgt_lang"], row["src_term"], row["tgt_term"]) == ("it", "es", "contratto", "contrato")


def test_sheet_rows_of_another_pair_are_rejected_with_reason(client):
    pid = project(client)
    data = csv_bytes("a,b,c,d", "contrato,contratto,es,it", "contrato,contrat,es,fr")
    body = do_import(client, "g.csv", data, project_id=str(pid),
                     mapping={"src_term": 0, "tgt_term": 1, "src_lang": 2, "tgt_lang": 3}).json()
    assert body["to_add"] == 1 and body["rejected"] == 1
    assert body["rejected_rows"][0]["reason"] == "Language pair es → fr is not this project's (es → it)"


def test_sheet_rows_of_the_reversed_pair_are_swapped(client):
    pid = project(client)                                  # es -> it
    data = csv_bytes("a,b,c,d,e,f", "contratto,contrato,it,es,m,m", "causa,demanda,it,es,f,f",
                     "contrato,contrat,es,fr,,", "notario,notaio,es,it,m,m")
    mapping = {"src_term": 0, "tgt_term": 1, "src_lang": 2, "tgt_lang": 3, "src_gender": 4, "tgt_gender": 5}
    body = do_import(client, "g.csv", csv_bytes("a,b,c,d,e,f", "contratto,contrato,it,es,m,"), project_id=str(pid),
                     mapping=mapping).json()
    assert body["swapped"] is True and body["to_add"] == 1
    body = do_import(client, "g.csv", data, project_id=str(pid), mapping=mapping).json()
    assert (body["to_add"], body["rejected"], body["duplicates"], body["swapped"]) == (2, 1, 1, True)
    assert body["rejected_rows"][0]["reason"] == "Language pair es → fr is not this project's (es → it)"
    rows = {x["src_term"]: x for x in client.get("/api/terms", params={"project": str(pid)}).json()}
    assert (rows["contrato"]["src_lang"], rows["contrato"]["tgt_lang"], rows["contrato"]["tgt_term"]) == \
        ("es", "it", "contratto")
    assert (rows["contrato"]["src_gender"], rows["contrato"]["tgt_gender"]) == ("", "masculine")
    assert rows["demanda"]["tgt_term"] == "causa" and rows["notario"]["tgt_term"] == "notaio"
    # no swap without language columns
    plain = do_import(client, "g.csv", csv_bytes("a,b", "juicio,giudizio"), project_id=str(pid),
                      mapping={"src_term": 0, "tgt_term": 1}).json()
    assert plain["swapped"] is False and plain["to_add"] == 1


def test_sheet_with_no_row_of_the_project_pair_is_refused(client):
    pid = project(client)                                  # es -> it
    data = csv_bytes("a,b,c,d", "contrato,contrat,es,fr", "pacto,pacte,es,fr")
    r = do_import(client, "g.csv", data, project_id=str(pid), dry_run=True,
                  mapping={"src_term": 0, "tgt_term": 1, "src_lang": 2, "tgt_lang": 3})
    assert r.status_code == 400 and r.json()["detail"] == "This file has no es → it terms"


def test_project_is_required_and_must_exist(client):
    data = csv_bytes("a,b", "x,y")
    assert do_import(client, "g.csv", data, mapping={"src_term": 0}).status_code == 422
    assert do_import(client, "g.csv", data, mapping={"src_term": 0}, project_id="99999").status_code == 404
    preview = "/api/terms/import/preview"
    assert client.post(preview, files={"file": ("g.csv", data)}).status_code == 422
    assert client.post(preview, files={"file": ("g.csv", data)}, data={"project_id": "99999"}).status_code == 404


def test_unmapped_source_and_bad_files(client):
    pid = str(project(client))
    data = csv_bytes("a,b", "x,y")
    assert do_import(client, "g.csv", data, project_id=pid, mapping={"tgt_term": 1}).status_code == 400
    assert do_import(client, "g.pdf", b"x", project_id=pid).status_code == 400
    assert do_import(client, "g.xlsx", b"not a workbook", project_id=pid, mapping={"src_term": 0}).status_code == 400
    assert do_import(client, "g.tbx", b"<html/>", project_id=pid).status_code == 400
    assert do_import(client, "g.tbx", b"<tbx><oops", project_id=pid).status_code == 400
    assert do_import(client, "g.csv", b"", project_id=pid).status_code == 400


# --------------------------------------------------------------------------- TBX details
TBX3 = """<?xml version="1.0" encoding="UTF-8"?>
<tbx xmlns="urn:iso:std:iso:30042:ed-2" style="dca" type="TBX-Basic" xml:lang="it">
 <tbxHeader><fileDesc><sourceDesc><p>x</p></sourceDesc></fileDesc></tbxHeader>
 <text><body>
  <conceptEntry id="a">
   <descrip type="subjectField">legal</descrip>
   <langSec xml:lang="it"><descrip type="definition">Accordo tra le parti</descrip>
    <termSec><term>contratto</term>
    <termNote type="partOfSpeech">noun</termNote></termSec></langSec>
   <langSec xml:lang="es">
    <termSec><term>contrato</term><termNote type="administrativeStatus">preferredTerm-admn-sts</termNote></termSec>
    <termSec><term>pacto</term><termNote type="administrativeStatus">admittedTerm-admn-sts</termNote></termSec>
    <termSec><term>trato</term><termNote type="administrativeStatus">deprecatedTerm-admn-sts</termNote></termSec>
    <termSec><term>convenio</term><termNote type="partOfSpeech">pronoun</termNote></termSec>
   </langSec>
  </conceptEntry>
  <conceptEntry id="b"><langSec xml:lang="es"><termSec><term>solo</term></termSec></langSec></conceptEntry>
  <conceptEntry id="c"><langSec xml:lang="es"><termSec><term>vacío</term></termSec></langSec></conceptEntry>
 </body></text>
</tbx>"""


def test_tbx_2019_statuses_several_terms(client):
    pid = make_project(client, "it", "es")["id"]
    r = do_import(client, "x.tbx", TBX3.encode(), project_id=str(pid))
    assert r.status_code == 200, r.text
    assert r.json()["swapped"] is False
    rows = {x["tgt_term"]: x for x in client.get("/api/terms", params={"project": str(pid)}).json()}
    assert {k: v["status"] for k, v in rows.items()} == {
        "contrato": "approved", "pacto": "admitted", "trato": "forbidden", "convenio": "candidate"}
    assert rows["convenio"]["pos"] == "other" and rows["contrato"]["domain"] == "legal"
    # entries b and c have no Italian term: rejected, not silently dropped
    assert r.json()["rejected"] == 2 and r.json()["to_add"] == 4


def test_reversed_tbx_is_swapped(client):
    pid = project(client)                                  # es -> it; the file is it -> es (root xml:lang="it")
    r = do_import(client, "x.tbx", TBX3.encode(), project_id=str(pid))
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["src_lang"], body["tgt_lang"], body["swapped"]) == ("es", "it", True)
    rows = client.get("/api/terms", params={"project": str(pid)}).json()
    assert {(x["src_lang"], x["tgt_lang"]) for x in rows} == {("es", "it")}
    assert {x["src_term"] for x in rows} == {"contrato", "pacto", "trato", "convenio", "solo", "vacío"}
    assert {x["tgt_term"] for x in rows if x["src_term"] == "contrato"} == {"contratto"}
    # the statuses sit on the file's target side (now the source) and the definition on its source side
    assert {x["src_term"]: x["status"] for x in rows if x["tgt_term"]} == {
        "contrato": "approved", "pacto": "admitted", "trato": "forbidden", "convenio": "candidate"}
    assert {x["definition"] for x in rows if x["tgt_term"]} == {"Accordo tra le parti"}


def tbx(*concepts, root_lang="es"):
    def sec(lang, terms):
        return f'<langSec xml:lang="{lang}">' + "".join(
            f"<termSec><term>{t}</term></termSec>" for t in terms) + "</langSec>"
    body = "".join(f'<conceptEntry id="c{n}">' + "".join(sec(lang, terms) for lang, terms in c.items())
                   + "</conceptEntry>" for n, c in enumerate(concepts, 1))
    return (f'<?xml version="1.0"?><tbx xmlns="urn:iso:std:iso:30042:ed-2" xml:lang="{root_lang}">'
            f"<text><body>{body}</body></text></tbx>").encode()


def test_a_deprecated_source_synonym_does_not_set_the_translation_status(client):
    pid = project(client)                                  # es -> it, the file too: not swapped
    file = (b'<?xml version="1.0"?><tbx xmlns="urn:iso:std:iso:30042:ed-2" xml:lang="es"><text><body>'
            b'<conceptEntry id="a"><langSec xml:lang="es">'
            b'<termSec><term>trato</term><termNote type="administrativeStatus">deprecatedTerm-admn-sts</termNote>'
            b'</termSec></langSec><langSec xml:lang="it"><termSec><term>contratto</term></termSec></langSec>'
            b'</conceptEntry></body></text></tbx>')
    r = do_import(client, "x.tbx", file, project_id=str(pid))
    assert r.status_code == 200, r.text
    assert r.json()["swapped"] is False
    rows = client.get("/api/terms", params={"project": str(pid)}).json()
    assert [(x["src_term"], x["tgt_term"], x["status"]) for x in rows] == [("trato", "contratto", "candidate")]


def test_other_pairs_are_rejected_with_reason(client):
    pid = project(client)                                  # es -> it
    three = tbx({"es": ["contrato"], "it": ["contratto"], "fr": ["contrat"]})
    body = do_import(client, "x.tbx", three, project_id=str(pid)).json()
    assert body["to_add"] == 1 and body["rejected"] == 1 and body["swapped"] is False
    assert body["rejected_rows"][0]["tgt_term"] == "contrat"
    assert body["rejected_rows"][0]["reason"] == "Language pair es → fr is not this project's (es → it)"
    rows = client.get("/api/terms", params={"project": str(pid)}).json()
    assert [(x["src_term"], x["tgt_term"]) for x in rows] == [("contrato", "contratto")]
    other = tbx({"es": ["contrato"], "fr": ["contrat"]}, {"es": ["pacto"], "fr": ["pacte"]})
    r = do_import(client, "x.tbx", other, project_id=str(pid), dry_run=True)
    assert r.status_code == 400 and r.json()["detail"] == "This file has no es → it terms"


def test_tbx_entity_bomb_and_external_entity_refused(client):
    bomb = ('<?xml version="1.0"?><!DOCTYPE tbx [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">'
            '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;"><!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;">]>'
            "<tbx><text><body><conceptEntry><langSec xml:lang=\"es\"><termSec><term>&d;</term></termSec>"
            "</langSec></conceptEntry></body></text></tbx>")
    pid = str(project(client))
    r = do_import(client, "bomb.tbx", bomb.encode(), project_id=pid, dry_run=True)
    assert r.status_code == 400 and "entities" in r.json()["detail"]
    xxe = ('<?xml version="1.0"?><!DOCTYPE tbx [<!ENTITY x SYSTEM "file:///etc/passwd">]><tbx><text><body>'
           '<conceptEntry><langSec xml:lang="es"><termSec><term>&x;</term></termSec></langSec></conceptEntry>'
           "</body></text></tbx>")
    assert do_import(client, "xxe.tbx", xxe.encode(), project_id=pid, dry_run=True).status_code == 400


def test_five_thousand_rows_in_seconds(client):
    pid = project(client)
    lines = ["Source,Translation"] + [f"término{n},termine{n}" for n in range(5000)]
    started = time.perf_counter()
    r = do_import(client, "big.csv", csv_bytes(*lines), project_id=str(pid),
                  mapping={"src_term": 0, "tgt_term": 1})
    assert r.json()["to_add"] == 5000
    assert time.perf_counter() - started < 5
    assert len(client.get("/api/terms", params={"project": str(pid), "limit": 20000}).json()) == 5000


def test_a_reversed_tbx_without_a_language_of_the_pair_at_its_root_follows_the_entries():
    def sec(lang, word):
        return f'<langSec xml:lang="{lang}"><termSec><term>{word}</term></termSec></langSec>'
    body = f'<conceptEntry id="a">{sec("it", "corda")}{sec("es", "cuerda")}</conceptEntry>'
    data = ('<?xml version="1.0"?><tbx xmlns="urn:iso:std:iso:30042:ed-2" xml:lang="en"><text><body>'
            f"{body}</body></text></tbx>").encode()
    records, swapped = termimport.tbx_records(data, "es", "it")
    assert swapped is True
    assert (records[0]["src_term"], records[0]["tgt_term"]) == ("cuerda", "corda")
