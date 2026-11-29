"""Validate a translation against its source: which termbase concepts the source uses, and how the translation
renders each of them.

The termbase check takes the project's live concepts whose source term (or a source synonym) occurs in the source
text and, for each, counts its approved translations and the other translations (any status) found in the
translation. Matching is `termhits` (word forms or lemmas, single words or phrases). One occurrence in the
translation counts for every concept it is a translation of: as the approved one for a concept where it is
approved, otherwise as that concept's variant. A row gets the first flag that applies:

  * `forbidden used`: a forbidden translation occurs;
  * `missing`: no approved translation occurs;
  * `mixed`: an approved translation occurs and another (not forbidden) one too;
  * `as expected`: none of these.

A concept without an approved translation is `not settled` instead, never flagged. A variant that is the approved
translation of another concept found in the source is listed (`other_concept`) but sets no flag: it is most likely
that concept's correct term. Counts alone never flag a row (rephrasing and pronouns make them differ).
"""
import sqlite3
from collections import defaultdict

from . import termhits

FLAGS = ("forbidden used", "missing", "mixed", "as expected", "not settled")
_FLAG_ORDER = {"forbidden used": 0, "missing": 1, "mixed": 2}
_STATUS_ORDER = {s: i for i, s in enumerate(("approved", "forbidden", "admitted", "superseded", "candidate"))}


def termbase_check(conn: sqlite3.Connection, project: sqlite3.Row, source_text: str, translation_text: str) -> dict:
    """The termbase check of `translation_text` against `source_text`: {summary, rows, highlights}.

    `rows`: one per concept found in the source, {concept_id, src_term, source_count, approved: [{term, count}],
    variants: [{term, status, count, other_concept}], flag}, flagged ones first (forbidden used, missing, mixed),
    then by source count, most first, and source term. `highlights`: the translation's paragraphs holding a mark of
    those concepts, [{text, marks: [{start, end, kind, concepts}]}]."""
    pid, src, tgt = project["id"], project["src_lang"], project["tgt_lang"]
    terms = {r["id"]: r for r in conn.execute(
        """SELECT id, concept_id, src_term, tgt_term, status FROM terms
           WHERE project_id=? AND src_lang=? AND tgt_lang=? AND deleted_at IS NULL AND concept_id IS NOT NULL
           ORDER BY id""", (pid, src, tgt))}
    members: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for r in terms.values():
        members[r["concept_id"]].append(r)

    def concepts_of(mark: dict) -> dict[int, list[sqlite3.Row]]:
        rows: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for i in mark["ids"]:
            if i in terms:
                rows[terms[i]["concept_id"]].append(terms[i])
        return rows

    # the source: one count per mark and concept (synonyms count together)
    source_count: dict[int, int] = defaultdict(int)
    for p in termhits.annotate_text(source_text, src):
        for mark in termhits.find(conn, pid, src, p["tokens"]):
            for concept in concepts_of(mark):
                source_count[concept] += 1
    found = set(source_count)

    # each concept's approved translations (all listed) and its other translations (listed once found)
    approved: dict[int, dict[str, dict]] = {}
    variants: dict[int, dict[str, dict]] = {}
    for concept in found:
        approved[concept], variants[concept] = {}, {}
        for r in members[concept]:
            if r["tgt_term"] and r["status"] == "approved":
                approved[concept].setdefault(r["tgt_term"].lower(), {"term": r["tgt_term"], "count": 0})
    approved_elsewhere: dict[str, set[int]] = defaultdict(set)     # translation -> concepts approving it
    for concept in found:
        for key in approved[concept]:
            approved_elsewhere[key].add(concept)

    # the translation: each mark counts once for every concept found in the source that it translates
    highlights = []
    for p in termhits.annotate_text(translation_text, tgt):
        marks = []
        for mark in termhits.find(conn, pid, tgt, p["tokens"], variants=True):
            hit = {c: [r for r in rows if r["tgt_term"]] for c, rows in concepts_of(mark).items() if c in found}
            hit = {c: rows for c, rows in hit.items() if rows}
            if not hit:
                continue
            kinds = set()          # what the mark is to the concepts found, as their rows judge it
            for concept, rows in hit.items():
                best = min(rows, key=lambda r: _STATUS_ORDER.get(r["status"], 99))
                key = best["tgt_term"].lower()
                if best["status"] == "approved":
                    approved[concept][key]["count"] += 1
                    kinds.add("term")
                else:
                    variants[concept].setdefault(key, {"term": best["tgt_term"], "status": best["status"],
                                                       "count": 0})["count"] += 1
                    own = not approved_elsewhere.get(key, set()) - {concept}
                    kinds.add("forbidden" if best["status"] == "forbidden" and own else "variant")
            kind = next(k for k in ("forbidden", "term", "variant") if k in kinds)
            marks.append({"start": mark["start"], "end": mark["end"], "kind": kind, "concepts": sorted(hit)})
        if marks:
            highlights.append({"text": p["text"], "marks": marks})

    report = []
    for concept in found:
        listed = [{**v, "other_concept": bool(approved_elsewhere.get(key, set()) - {concept})}
                  for key, v in variants[concept].items()]
        report.append({"concept_id": concept, "src_term": members[concept][0]["src_term"],
                     "source_count": source_count[concept], "approved": list(approved[concept].values()),
                     "variants": listed, "flag": _flag(list(approved[concept].values()), listed)})
    report.sort(key=lambda r: (_FLAG_ORDER.get(r["flag"], 3), -r["source_count"], r["src_term"].lower()))
    summary = {flag: sum(r["flag"] == flag for r in report) for flag in FLAGS}
    return {"summary": summary, "rows": report, "highlights": highlights}


def _flag(approved: list[dict], variants: list[dict]) -> str:
    if not approved:
        return "not settled"
    own = [v for v in variants if not v["other_concept"]]
    if any(v["status"] == "forbidden" for v in own):
        return "forbidden used"
    if not any(a["count"] for a in approved):
        return "missing"
    if own:
        return "mixed"
    return "as expected"
