"""Glossary import: CSV/TSV, Excel and TBX (2008 and 2019 structures) into the termbase.

The mirror of `termexport`: what it writes (`approved`, `admitted`, `superseded`, `forbidden`, `candidate`; TBX
administrativeStatus, a candidate having none) is read back the same way.

An import is two steps on the same file: a dry run reports what would be added, skipped as duplicates and rejected
(with the reason per row); the same call with `dry_run=False` writes the rows to add. Nothing is stored in between.
Row validation is `termbase.clean` and `termbase.check_consistency`, the rules of the entry form.
"""
import csv
import io
import re
import sqlite3

import defusedxml
from defusedxml import ElementTree as SafeET
from openpyxl import load_workbook

from . import termbase, termhits
from .termexport import _FORMULA_START

MAX_BYTES = 25 * 1024 * 1024
MAX_ROWS = 100_000
REPORT_ROWS = 200          # rejected / duplicate rows listed in a report (the counts are always complete)
PREVIEW_ROWS = 10

FIELDS = ("src_term", "tgt_term", "pos", "status", "domain", "definition", "notes", "context", "tgt_context",
          "src_lang", "tgt_lang", "src_gender", "src_number", "src_note", "tgt_gender", "tgt_number", "tgt_note",
          "concept")
# Header words (lower-case) recognised when guessing the mapping: the labels `termexport` writes, plus common ones.
_HEADERS = {
    "src_term": ("source term", "source", "term", "src", "termino", "término", "termine"),
    "tgt_term": ("translation", "target term", "target", "tgt", "traduccion", "traducción", "traduzione"),
    "pos": ("part of speech", "pos"),
    "status": ("status", "estado", "stato"),
    "domain": ("domain", "subject field", "subject", "field", "dominio", "ambito", "ámbito"),
    "definition": ("definition", "definición", "definizione"),
    "notes": ("notes", "note", "notas", "comment", "comments"),
    "context": ("example", "context", "ejemplo", "esempio"),
    "tgt_context": ("target context", "contexto meta", "contesto destinazione"),
    "src_lang": ("source language", "src lang", "source lang"),
    "tgt_lang": ("target language", "tgt lang", "target lang"),
    "src_gender": ("source gender",), "src_number": ("source number",), "src_note": ("source note",),
    "tgt_gender": ("translation gender", "target gender"), "tgt_number": ("translation number", "target number"),
    "tgt_note": ("translation note", "target note"),
    "concept": ("concept", "concept id"),      # rows with the same value are synonyms of one concept
}
_STATUS_WORDS = {
    "approved": "approved", "preferred": "approved", "admitted": "admitted", "superseded": "superseded",
    "forbidden": "forbidden", "deprecated": "forbidden", "candidate": "candidate", "proposed": "candidate"}
_TBX_STATUS = {"preferredterm": "approved", "admittedterm": "admitted", "supersededterm": "superseded",
               "deprecatedterm": "forbidden"}
_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


class ImportFailure(ValueError):
    """The file cannot be read at all (as opposed to a row that is rejected)."""


def kind_of(filename: str) -> str:
    name = (filename or "").lower()
    for ext, kind in ((".xlsx", "sheet"), (".csv", "sheet"), (".tsv", "sheet"), (".txt", "sheet"), (".tbx", "tbx"),
                      (".xml", "tbx")):
        if name.endswith(ext):
            return kind
    raise ImportFailure("Upload a .xlsx, .csv, .tsv or .tbx file")


def _check_size(data: bytes) -> None:
    if not data:
        raise ImportFailure("The file is empty")
    if len(data) > MAX_BYTES:
        raise ImportFailure(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB")


# --------------------------------------------------------------------------- spreadsheets
def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _csv_rows(data: bytes, filename: str) -> list[list[str]]:
    text = _decode(data)
    sample = text[:8192]
    if filename.lower().endswith(".tsv"):
        delimiter = "\t"
    else:
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    rows = []
    for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter):
        # termexport writes a leading apostrophe in front of text that looks like a formula: take it off again
        rows.append([c[1:] if c[:1] == "'" and c[1:2] and c[1] in _FORMULA_START else c for c in row])
        if len(rows) > MAX_ROWS:
            raise ImportFailure(f"More than {MAX_ROWS} rows: split the file")
    return rows


def _xlsx_rows(data: bytes) -> list[list[str]]:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:    # a corrupt or non-Excel file: openpyxl raises several unrelated types
        raise ImportFailure("The file is not a readable .xlsx workbook") from exc
    try:
        ws = wb.worksheets[0]
        rows = []
        for values in ws.iter_rows(values_only=True):
            rows.append(["" if v is None else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
                         for v in values])
            if len(rows) > MAX_ROWS:
                raise ImportFailure(f"More than {MAX_ROWS} rows: split the file")
    finally:
        wb.close()
    return rows


def read_sheet(data: bytes, filename: str) -> list[list[str]]:
    _check_size(data)
    rows = _xlsx_rows(data) if filename.lower().endswith(".xlsx") else _csv_rows(data, filename)
    return [r for r in rows if any(c.strip() for c in r)] if rows else []


def guess_mapping(first_row: list[str]) -> tuple[bool, dict[str, int]]:
    """(the first row looks like a header, {field: column index})."""
    mapping: dict[str, int] = {}
    for index, cell in enumerate(first_row):
        word = " ".join(cell.lower().split())
        for field, words in _HEADERS.items():
            if word in words and field not in mapping:
                mapping[field] = index
                break
    return bool(mapping), mapping


def preview(data: bytes, filename: str) -> dict:
    """What the import dialog shows: the kind of file and, for a spreadsheet, the first rows and a guessed mapping."""
    if kind_of(filename) == "tbx":
        _check_size(data)
        return {"kind": "tbx"}
    rows = read_sheet(data, filename)
    if not rows:
        raise ImportFailure("The file has no rows")
    header, mapping = guess_mapping(rows[0])
    if not header:
        mapping = {"src_term": 0, **({"tgt_term": 1} if len(rows[0]) > 1 else {})}
    return {"kind": "sheet", "rows": rows[:PREVIEW_ROWS], "columns": max(len(r) for r in rows[:PREVIEW_ROWS]),
            "total_rows": len(rows) - (1 if header else 0), "header": header, "mapping": mapping}


def sheet_records(data: bytes, filename: str, mapping: dict[str, int], header: bool) -> list[dict]:
    if "src_term" not in mapping:
        raise ImportFailure("Map a column to the source term")
    for field, column in mapping.items():
        if field not in FIELDS or not isinstance(column, int) or column < 0:
            raise ImportFailure(f"Invalid column mapping for {field}")
    rows = read_sheet(data, filename)
    records = []
    for number, row in enumerate(rows, 1):
        if header and number == 1:
            continue
        record: dict = {"row": number}
        for field, column in mapping.items():
            record[field] = row[column].strip() if column < len(row) else ""
        records.append(record)
    return records


# --------------------------------------------------------------------------- TBX
def _local(node) -> str:
    tag = node.tag
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _lang(value: str | None) -> str:
    return (value or "").split("-")[0].split("_")[0].lower()


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _descrips(node, kind: str, *, deep: bool = False) -> list[str]:
    found = node.iter() if deep else list(node)
    return [t for n in found if _local(n) == "descrip" and n.get("type") == kind and (t := _text(n))]


def _term_sections(lang_sec) -> list[dict]:
    """The terms of a language section (`tig`/`ntig` in 2008, `termSec` in 2019) with their data categories."""
    out = []
    for sec in lang_sec:
        if _local(sec) not in ("tig", "ntig", "termSec"):
            continue
        term = next((n for n in sec.iter() if _local(n) == "term"), None)
        if term is None or not _text(term):
            continue
        notes: dict = {}
        for n in sec.iter():
            if _local(n) == "termNote" and n.get("type"):
                notes.setdefault(n.get("type"), _text(n))
        out.append({
            "term": _text(term), "pos": notes.get("partOfSpeech", ""), "admin": notes.get("administrativeStatus", ""),
            "gender": notes.get("grammaticalGender", ""),
            "context": next(iter(_descrips(sec, "context", deep=True)), ""),
            "definition": next(iter(_descrips(sec, "definition", deep=True)), ""),
            "notes": "\n".join(t for n in sec.iter() if _local(n) == "note" and (t := _text(n)))})
    return out


def _parse_tbx(data: bytes):
    _check_size(data)
    try:
        # entities are refused (entity bombs, external entities); a DOCTYPE that merely names a DTD is harmless
        # because the parser never fetches it
        root = SafeET.fromstring(data, forbid_entities=True, forbid_external=True)
    except defusedxml.EntitiesForbidden as exc:
        raise ImportFailure("The file defines XML entities, which are refused for safety") from exc
    except defusedxml.ExternalReferenceForbidden as exc:
        raise ImportFailure("The file refers to an external resource, which is refused for safety") from exc
    except defusedxml.DefusedXmlException as exc:
        raise ImportFailure("The XML in this file is refused for safety") from exc
    except SafeET.ParseError as exc:
        raise ImportFailure(f"The file is not well-formed XML ({exc})") from exc
    if _local(root) not in ("tbx", "martif"):
        raise ImportFailure("The file is not TBX (no <tbx> or <martif> root element)")
    entries = []
    for n, entry in enumerate((e for e in root.iter() if _local(e) in ("termEntry", "conceptEntry")), 1):
        sections: dict = {}
        for sec in entry:
            if _local(sec) in ("langSet", "langSec"):
                lang = _lang(sec.get(_XML_LANG) or sec.get("lang"))
                section = sections.setdefault(lang, {"terms": [], "definition": "", "notes": ""})
                section["terms"] += _term_sections(sec)
                section["definition"] = section["definition"] or next(iter(_descrips(sec, "definition")), "")
        entries.append({
            "row": entry.get("id") or f"entry {n}", "sections": sections,
            "domain": next(iter(_descrips(entry, "subjectField")), ""),
            "definition": next(iter(_descrips(entry, "definition")), "")})
    return root, entries


def _match_pair(root, entries, src: str, tgt: str) -> bool:
    """Whether the file runs tgt -> src: its root xml:lang is the project's target language or, when it is neither
    language of the pair, the first entry holding both has the target first. The file must hold terms in both."""
    langs = {lang for e in entries for lang, section in e["sections"].items() if section["terms"]}
    if src not in langs or tgt not in langs:
        raise ImportFailure(f"This file has no {src} → {tgt} terms")
    root_lang = _lang(root.get(_XML_LANG))
    if root_lang in (src, tgt):
        return root_lang == tgt
    for e in entries:
        order = [lang for lang, section in e["sections"].items() if lang in (src, tgt) and section["terms"]]
        if len(order) == 2:
            return order[0] == tgt
    return False


def tbx_records(data: bytes, src_lang: str, tgt_lang: str) -> tuple[list[dict], bool]:
    """The records of the project's pair, read the project's way round whatever the file's direction, plus one
    record per term in any other language (plan() rejects those). Returns the records and whether the file was
    reversed."""
    root, entries = _parse_tbx(data)
    swapped = _match_pair(root, entries, src_lang, tgt_lang)
    records = []
    for entry in entries:
        sources = entry["sections"].get(src_lang, {}).get("terms", [])
        targets = entry["sections"].get(tgt_lang, {}).get("terms", [])
        base = {"row": entry["row"], "src_lang": src_lang, "tgt_lang": tgt_lang, "domain": entry["domain"],
                "concept": f"tbx:{entry['row']}"}              # the terms of one entry are one concept
        others = [{**base, "tgt_lang": lang, "src_term": sources[0]["term"] if sources else "", "tgt_term": t["term"]}
                  for lang, section in entry["sections"].items() if lang not in (src_lang, tgt_lang)
                  for t in section["terms"]]
        records += others
        if not sources:
            if targets or not others:       # an entry with only other languages is reported by those rows
                records.append({**base, "src_term": "", "tgt_term": targets[0]["term"] if targets else ""})
            continue
        # the file's own source side carries the definition, its target side the statuses
        file_src, file_sources = (tgt_lang, targets) if swapped else (src_lang, sources)
        definition = (entry["sections"].get(file_src, {}).get("definition", "") or entry["definition"]
                      or next((s["definition"] for s in file_sources if s["definition"]), ""))
        for src in sources:
            for tgt in targets or [None]:
                pos = (tgt or {}).get("pos") or src["pos"]
                file_tgt = src if swapped else (tgt or {})
                admin = file_tgt.get("admin", "")      # a translation's status is its own, never its source's
                status = _TBX_STATUS.get(re.sub(r"-admn-sts$", "", admin).lower(), "candidate")
                records.append({
                    **base, "src_term": src["term"], "tgt_term": tgt["term"] if tgt else "",
                    "pos": pos if pos in termbase.POS_VALUES else ("other" if pos else ""),
                    "status": status if tgt else "candidate", "definition": definition,
                    "notes": (tgt or src)["notes"], "context": src["context"],
                    "tgt_context": (tgt or {}).get("context", ""),
                    "src_gender": src["gender"], "tgt_gender": (tgt or {}).get("gender", ""),
                    "src_note": src["notes"] if tgt else ""})
    return records, swapped


# --------------------------------------------------------------------------- dry run and apply
_ASCII_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _key(project_id, src_lang, tgt_lang, src_term, tgt_term) -> tuple:
    # SQLite's lower() (used by idx_terms_unique) folds ASCII only, so the same fold decides what is a duplicate;
    # a smarter one would let a row through that the index then refuses.
    return project_id, src_lang, tgt_lang, src_term.translate(_ASCII_FOLD), tgt_term.translate(_ASCII_FOLD)


_SIDES = (("src_term", "tgt_term"), ("src_gender", "tgt_gender"), ("src_number", "tgt_number"),
          ("src_note", "tgt_note"), ("context", "tgt_context"), ("src_lang", "tgt_lang"))


def _row_pair(rec: dict, src_lang: str, tgt_lang: str) -> tuple[str, str]:
    """A row's language pair: its own language columns, the project's where it has none."""
    return (rec.get("src_lang") or src_lang).lower(), (rec.get("tgt_lang") or tgt_lang).lower()


def _match_sheet_pair(records: list[dict], src: str, tgt: str) -> None:
    """A sheet with language columns must hold rows of the project's pair, either way round."""
    if not any(_row_pair(r, src, tgt) in ((src, tgt), (tgt, src)) for r in records):
        raise ImportFailure(f"This file has no {src} → {tgt} terms")


def plan(conn: sqlite3.Connection, records: list[dict], *, project_id: int, src_lang: str, tgt_lang: str,
         default_status: str = "candidate") -> dict:
    """Classify every record as to add, duplicate or rejected. `src_lang`/`tgt_lang` are the project's pair: they
    fill the rows that carry none, a row of the reversed pair is swapped and a row of another pair is rejected.
    `swapped` says whether any row was."""
    existing = conn.execute("SELECT project_id, src_lang, tgt_lang, src_term, tgt_term FROM terms "
                            "WHERE project_id=? AND deleted_at IS NULL", (project_id,)).fetchall()
    seen = {_key(*r) for r in existing}
    cleaned, duplicates, rejected = [], [], []
    swapped = False
    for rec in records:
        shown = {"row": rec["row"], "src_term": rec.get("src_term", ""), "tgt_term": rec.get("tgt_term", "")}
        try:
            fields = {k: rec[k] for k in FIELDS if rec.get(k)}
            fields["src_lang"], fields["tgt_lang"] = _row_pair(fields, src_lang, tgt_lang)
            if (fields["src_lang"], fields["tgt_lang"]) == (tgt_lang, src_lang):
                for a, b in _SIDES:
                    fields[a], fields[b] = fields.get(b, ""), fields.get(a, "")
                fields = {k: v for k, v in fields.items() if v}
                swapped = True
            word = (fields.pop("status", "") or default_status).strip().lower()
            if word not in _STATUS_WORDS:
                raise termbase.TermError(
                    f"Unknown status '{word}' (use {', '.join(termbase.STATUSES)})")
            fields["status"] = _STATUS_WORDS[word]
            fields.setdefault("src_term", "")
            fields.setdefault("tgt_term", "")
            group = fields.pop("concept", "")
            if (fields["src_lang"], fields["tgt_lang"]) != (src_lang, tgt_lang):
                raise termbase.TermError(f"Language pair {fields['src_lang']} → {fields['tgt_lang']} is not this "
                                         f"project's ({src_lang} → {tgt_lang})")
            entry = termbase.clean(fields)
            entry.setdefault("status", fields["status"])
            termbase.check_consistency(entry)
            if group:
                entry["group"] = str(group)
        except termbase.TermError as exc:
            rejected.append({**shown, "reason": str(exc)})
            continue
        cleaned.append((rec["row"], shown, entry))
    # a duplicate has the same source term and translation (the unique index's ASCII fold), or the same source lemmas
    # and translation (any case): "paredes → muro" repeats "pared → muro"
    keys = termhits.lemma_keys([r["src_term"] for r in existing if r["src_lang"] == src_lang]
                               + [e["src_term"] for _, _, e in cleaned], src_lang)
    seen_lemma = {(keys[r["src_term"]][1], r["tgt_term"].lower()) for r in existing
                  if r["src_lang"] == src_lang and r["tgt_lang"] == tgt_lang}
    add = []
    for row, shown, entry in cleaned:
        key = _key(project_id, entry["src_lang"], entry["tgt_lang"], entry["src_term"], entry["tgt_term"])
        lemma_key = (keys[entry["src_term"]][1], entry["tgt_term"].lower())
        if key in seen or lemma_key in seen_lemma:
            duplicates.append({**shown, "reason": "already in the termbase or repeated in the file"})
            continue
        seen.add(key)
        seen_lemma.add(lemma_key)
        add.append((row, entry))
    duplicates.sort(key=lambda d: d["row"])
    return {"add": add, "duplicates": duplicates, "rejected": rejected, "swapped": swapped}


def report(result: dict, *, fmt: str, src_lang: str, tgt_lang: str, swapped: bool, applied: bool) -> dict:
    return {
        "format": fmt, "src_lang": src_lang, "tgt_lang": tgt_lang, "swapped": swapped, "applied": applied,
        "to_add": len(result["add"]), "duplicates": len(result["duplicates"]), "rejected": len(result["rejected"]),
        "total": len(result["add"]) + len(result["duplicates"]) + len(result["rejected"]),
        "sample": [{"row": row, "src_term": e["src_term"], "tgt_term": e["tgt_term"], "status": e["status"]}
                   for row, e in result["add"][:PREVIEW_ROWS]],
        "duplicate_rows": result["duplicates"][:REPORT_ROWS], "rejected_rows": result["rejected"][:REPORT_ROWS]}


def apply(conn: sqlite3.Connection, result: dict, project_id: int) -> int:
    """Insert the rows to add in one transaction; returns how many were stored."""
    before = conn.total_changes
    for _, e in result["add"]:
        termbase.drop_trashed_twin(conn, project_id, e["src_lang"], e["tgt_lang"], e["src_term"], e["tgt_term"])
    # the file's own grouping (a TBX entry, a "Concept" column) -> the concept id it became
    groups: dict[str, int] = {}
    indexes: dict[tuple[str, str], dict[str, int]] = {}         # (src_lang, tgt_lang) -> source lemmas -> concept
    for _, e in result["add"]:
        group = e.get("group")
        pair = (e["src_lang"], e["tgt_lang"])
        if pair not in indexes:
            indexes[pair] = termbase.concept_index(conn, project_id, *pair)
        index = indexes[pair]
        try:
            concept = termbase.assign_concept(conn, project_id, e["src_lang"], e["tgt_lang"], e["src_term"],
                                              groups.get(group) if group else None, index=index)
        except termbase.TermError:                # the first row of the group was not stored: start from the term
            concept = termbase.assign_concept(conn, project_id, e["src_lang"], e["tgt_lang"], e["src_term"],
                                              index=index)
        if group:
            groups.setdefault(group, concept)
        lemma = termhits.lemma_keys([e["src_term"]], e["src_lang"])[e["src_term"]][1]
        if lemma:
            index.setdefault(lemma, concept)
        conn.execute(
            """INSERT OR IGNORE INTO terms (project_id, src_lang, tgt_lang, src_term, tgt_term, pos, status, domain,
                                            definition, notes, context, context_source, origin, concept_id,
                                            src_gender, src_number, tgt_gender, tgt_number, src_note, tgt_note,
                                            tgt_context)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'manual',?,?,?,?,?,?,?,?)""",
            (project_id, e["src_lang"], e["tgt_lang"], e["src_term"], e["tgt_term"], e.get("pos", ""), e["status"],
             e.get("domain", ""), e.get("definition", ""), e.get("notes", ""), e.get("context", ""),
             e.get("context_source", ""), concept, e.get("src_gender", ""), e.get("src_number", ""),
             e.get("tgt_gender", ""), e.get("tgt_number", ""), e.get("src_note", ""), e.get("tgt_note", ""),
             e.get("tgt_context", "")))
    return conn.total_changes - before


def run(conn, data: bytes, filename: str, *, project_id: int, mapping: dict[str, int] | None = None,
        header: bool = True, default_status: str = "candidate", dry_run: bool = True) -> dict:
    """Read the file into the project's language pair, classify its rows and, unless `dry_run`, store the new ones.
    A TBX file written the other way round is swapped; a spreadsheet's columns are read the project's way, except
    that rows whose language columns give the reversed pair are swapped. A file with language columns or TBX
    languages but no row of the project's pair (either way round) is refused."""
    project = conn.execute("SELECT src_lang, tgt_lang FROM projects WHERE id=?", (project_id,)).fetchone()
    if project is None:
        raise ImportFailure("Project not found")
    src_lang, tgt_lang = project["src_lang"], project["tgt_lang"]
    kind = kind_of(filename)
    swapped = False
    if kind == "tbx":
        records, swapped = tbx_records(data, src_lang, tgt_lang)
    else:
        records = sheet_records(data, filename, mapping or {}, header)
        if {"src_lang", "tgt_lang"} & set(mapping or {}):
            _match_sheet_pair(records, src_lang, tgt_lang)
    result = plan(conn, records, project_id=project_id, src_lang=src_lang, tgt_lang=tgt_lang,
                  default_status=default_status)
    if not dry_run:
        apply(conn, result, project_id)
    return report(result, fmt=kind, src_lang=src_lang, tgt_lang=tgt_lang, swapped=swapped or result["swapped"],
                  applied=not dry_run)
