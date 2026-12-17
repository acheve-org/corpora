"""A project's termbase concepts as a worklist, most frequent in the Source corpus first,
and its candidate translations compared in the Target corpus.

A concept is the rows of the project's termbase sharing `concept_id`; it is *settled* once one of its translations is
`approved`. Its frequency is that of all its source terms in the project's Source corpus (see `concept_source_hits`).
"""
import datetime
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from typing import Literal

from . import analysis, nlp, trash
from .terms import termbase, termhits

MAX_CANDIDATES = 10
_MAX_EVIDENCE = 2000            # characters of stored evidence read back; more is not ours (e.g. a doctored backup)


class TranslationError(ValueError):
    """A request the termbase page cannot honour (status is the HTTP code to answer with; code, when set, names the
    refusal so the interface can say it in its own language)."""

    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code


def _side(conn: sqlite3.Connection, project: sqlite3.Row, role: Literal["source", "target"]) -> int | None:
    row = conn.execute(f"SELECT id FROM corpora c WHERE c.project_id=? AND c.role=? AND {trash.live_corpus()}",
                       (project["id"], role)).fetchone()
    return row[0] if row else None


def _words(text: str, lang: str) -> list[tuple]:
    """The tokens of `text` (`nlp.annotate` tuples) as a phrase of consecutive tokens: punctuation before the first
    and after the last letter or digit is dropped, the rest kept (*punto d'ancoraggio* is punto | d' | ancoraggio,
    *big-wall* big | - | wall). A text with a `*` has no words, so a `*` is never a wildcard. The text is
    lower-cased first: a lemmatiser reads a capitalised word as a name and leaves it as it is."""
    return _phrase(list(nlp.annotate(text.lower(), lang)))


def _many_words(texts: Iterable[str], lang: str) -> dict[str, list[tuple]]:
    """`_words` of each of `texts`, in one run of the language model: one run per term is slow with many terms."""
    lines = {text: " ".join(text.lower().split()) for text in texts}
    wanted = [text for text, line in lines.items() if line]
    spans: list[tuple[int, int]] = []
    toks = list(nlp.annotate("\n".join(lines[text] for text in wanted), lang, None, spans))
    found = {text: _phrase(toks[a:b]) for text, (a, b) in zip(wanted, spans, strict=True)}
    return {text: found.get(text, []) for text in lines}


def _phrase(toks: list[tuple]) -> list[tuple]:
    """The tokens of one text as `_words` keeps them."""
    if any("*" in t[3] for t in toks):
        return []
    keep = [i for i, t in enumerate(toks) if any(ch.isalnum() for ch in t[3])]
    return toks[keep[0]:keep[-1] + 1] if keep else []


def base_form(text: str, lang: str) -> str:
    """The lemmas of the tokens of `text` (see `_words`), lower-case, space-joined: *Moschettoni* -> *moschettone*."""
    return " ".join(t[4] for t in _words(text, lang))


def _search(conn: sqlite3.Connection, corpus: int, query: str) -> list[dict] | None:
    """Hits of `query` in `corpus` matched on lemmas, a multi-word query as a phrase whose words are each compared
    with the lemmas of consecutive tokens (as `analysis.search` reads a query). An empty query finds nothing; None
    when the search cannot run (more than 6 words, or stopped for taking too long)."""
    if not query:
        return []
    try:
        hits, _, _ = analysis.search(conn, corpus, query, unit="lemma")
    except ValueError:
        return None
    return hits


def _hits(conn: sqlite3.Connection, corpus: int, words: list[tuple]) -> tuple[str, list[dict] | None]:
    """(query used, hits) of `words` (see `_words`) in `corpus`, counting inflected forms. The words as written are
    searched against the lemmas first (*hamaca* finds *hamacas*); only when that finds nothing is the base form
    searched (*hamacas* -> *hamaca*). A word alone may lemmatise as another word (*porta* alone reads as the verb
    *portare*), so the base form is a fallback, never added to what the written words find."""
    written = " ".join(t[3] for t in words)
    hits = _search(conn, corpus, written)
    if hits or hits is None:
        return written, hits
    base = " ".join(t[4] for t in words)
    if base == written:
        return written, hits
    return base, _search(conn, corpus, base)


def _source_search(conn: sqlite3.Connection, project: sqlite3.Row, term: str,
                   words: list[tuple] | None = None) -> tuple[int | None, str, list[dict]]:
    """(Source corpus, query used, hits) of `term` (see `_hits`; `words` when already read); no corpus, no hits."""
    corpus = _side(conn, project, "source")
    if corpus is None:
        return None, "", []
    query, hits = _hits(conn, corpus, _words(term, project["src_lang"]) if words is None else words)
    return corpus, query, hits or []


def concept_source_hits(conn: sqlite3.Connection, project: sqlite3.Row, terms: list[str],
                        words: dict[str, list[tuple]] | None = None) -> tuple[int, int]:
    """(hits, distinct documents) of `terms`, the source terms of a concept, in the project's Source corpus, counting
    inflected forms (see `_hits`): *casa rural* and *casas rurales* both find *casas rurales*. Hits of two terms
    starting at the same position are one."""
    words = words or {}
    found = {(h["doc_id"], h["pos"]) for term in terms
             for h in _source_search(conn, project, term, words.get(term))[2]}
    return len(found), len({doc_id for doc_id, _ in found})


Domain = Literal["domain", "general", "not found", "no base corpus", "not counted"]


def compare(conn: sqlite3.Connection, project: sqlite3.Row, candidates: list[str]) -> list[dict]:
    """One row per candidate translation, in order, measured in the project's whole Target corpus (counting
    inflected forms, see `_hits`); `base_form` is the query that was counted, and the same query is counted in the
    base corpus. `share` is its part of all the candidates' hits; `domain` says whether it is significantly more
    frequent there than in the target language's base corpus (log-likelihood keyness). `base_per_million` is the
    query's frequency in that base corpus (2 decimals, never 0 when it is there), None when it was not searched."""
    lang = project["tgt_lang"]
    corpus = _side(conn, project, "target")
    size = analysis.corpus_size(conn, corpus) if corpus else 0
    total_docs = analysis.n_docs(conn, corpus) if corpus else 0
    ref = analysis.reference_corpus(conn, lang)
    ref_size = analysis.corpus_size(conn, ref["id"]) if ref else 0
    rows: list[dict] = []
    for candidate in candidates:
        query, hits = _hits(conn, corpus, _words(candidate, lang)) if corpus else (base_form(candidate, lang), [])
        domain: Domain
        base_per_million = None
        if hits is None:
            domain, hits = "not counted", []
        elif not hits:
            domain = "not found"
        elif not ref_size:
            domain = "no base corpus"
        else:
            ref_hits = len(_search(conn, ref["id"], query) or [])   # the query counted in the Target corpus
            base_per_million = max(round(ref_hits * 1e6 / ref_size, 2), 0.01) if ref_hits else 0.0
            ll = analysis.keyness_ll(len(hits), ref_hits, size, ref_size)
            domain = "domain" if ll >= 3.84 and len(hits) / size > ref_hits / ref_size else "general"
        rows.append({"candidate": candidate, "base_form": query, "hits": len(hits),
                     "per_million": round(len(hits) * 1e6 / size, 1) if size else 0.0,
                     "docs": len({h["doc_id"] for h in hits}), "total_docs": total_docs, "domain": domain,
                     "base_per_million": base_per_million})
    total = sum(r["hits"] for r in rows)
    for r in rows:
        r["share"] = round(r["hits"] / total, 4) if total else 0.0
    return rows


def _header(concept_id: int, members: list[sqlite3.Row]) -> dict:
    """What names a concept: its first source term, the other source terms (each once, any case), and the first
    term's part of speech and gender."""
    first = members[0]
    seen, synonyms = {first["src_term"].lower()}, []
    for r in members:
        if r["src_term"].lower() not in seen:
            seen.add(r["src_term"].lower())
            synonyms.append(r["src_term"])
    return {"concept_id": concept_id, "src_term": first["src_term"], "synonyms": synonyms, "pos": first["pos"],
            "src_gender": first["src_gender"]}


def _concepts(conn: sqlite3.Connection, project: sqlite3.Row) -> list[dict]:
    """The project's concepts, in order: what names each (see `_header`), its distinct candidates and whether it is
    settled (a row approved). No search."""
    rows = conn.execute("""SELECT concept_id, src_term, tgt_term, status, pos, src_gender FROM terms
                           WHERE project_id=? AND deleted_at IS NULL AND concept_id IS NOT NULL
                           ORDER BY id""", (project["id"],)).fetchall()
    concepts: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for r in rows:
        concepts[r["concept_id"]].append(r)
    return [{**_header(concept_id, members),
             "candidates": len({r["tgt_term"].lower() for r in members if r["tgt_term"]}),
             "settled": any(r["status"] == "approved" for r in members)}
            for concept_id, members in concepts.items()]


def progress(conn: sqlite3.Connection, project: sqlite3.Row) -> dict:
    """How many of the project's concepts are settled, of all: the worklist's totals, without searching the Source
    corpus. `used` is every translation of those concepts, lower-case, each once, sorted."""
    items = _concepts(conn, project)
    rows = conn.execute("""SELECT tgt_term FROM terms WHERE project_id=? AND deleted_at IS NULL
                           AND concept_id IS NOT NULL AND tgt_term<>''""", (project["id"],))
    return {"settled": sum(i["settled"] for i in items), "total": len(items),
            "used": sorted({r["tgt_term"].lower() for r in rows})}


def entries(conn: sqlite3.Connection, project: sqlite3.Row) -> dict:
    """Every concept of the project, as `_concepts` names it, without searching the Source corpus: for picking one,
    where the worklist's frequencies would only make the choice wait."""
    return {"items": _concepts(conn, project)}


def worklist(conn: sqlite3.Connection, project: sqlite3.Row, filter: Literal["open", "all"]) -> dict:
    """The project's concepts: `settled` and `total` count them all; `items` are those `filter` keeps ("open": the
    unsettled ones), by source hits, most first, then by source term (any case)."""
    items = _concepts(conn, project)
    settled = sum(i["settled"] for i in items)
    shown = [i for i in items if filter == "all" or not i["settled"]]
    words = _many_words((t for i in shown for t in (i["src_term"], *i["synonyms"])), project["src_lang"])
    for item in shown:
        item["source_hits"], item["source_docs"] = concept_source_hits(
            conn, project, [item["src_term"], *item["synonyms"]], words)
    shown.sort(key=lambda i: (-i["source_hits"], i["src_term"].lower()))
    return {"settled": settled, "total": len(items), "items": shown}


# --------------------------------------------------------------------------- one entry and its candidates
def _members(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int) -> list[sqlite3.Row]:
    """The live rows of the concept in the project, in order (404 when there are none)."""
    rows = conn.execute("SELECT * FROM terms WHERE project_id=? AND concept_id=? AND deleted_at IS NULL ORDER BY id",
                        (project["id"], concept_id)).fetchall()
    if not rows:
        raise TranslationError("Entry not found", 404)
    return rows


def _example(conn: sqlite3.Connection, corpus: int | None, query: str) -> str:
    """The first example sentence of `query` (a lemma query, see `_hits`) in `corpus`, or ''."""
    if corpus is None or not query:
        return ""
    try:
        found = analysis.examples(conn, corpus, query, unit="lemma", limit=1)
    except ValueError:
        return ""
    return found[0]["sentence"] if found else ""


def entry(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int) -> dict:
    """The entry's header: what names it (see `_header`), its hits in the Source corpus and an example: the stored
    context of one of its rows, else the first example sentence in the Source corpus of its first source term found
    there, else ''."""
    members = _members(conn, project, concept_id)
    head = _header(concept_id, members)
    terms = [head["src_term"], *head["synonyms"]]
    head["source_hits"], head["source_docs"] = concept_source_hits(conn, project, terms)
    example = next((r["context"] for r in members if r["context"]), "")
    if not example and head["source_hits"]:
        searches = (_source_search(conn, project, term) for term in terms)
        corpus, query = next((corpus, query) for corpus, query, hits in searches if hits)
        example = _example(conn, corpus, query)
    return {**head, "example": example}


def source_queries(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int) -> list[dict]:
    """The queries that count the concept's source terms in the project's Source corpus (see `_hits`), in the terms'
    order: `{term, query, hits}` for each term found there, a query once."""
    head = _header(concept_id, _members(conn, project, concept_id))
    found: dict[str, dict] = {}
    for term in [head["src_term"], *head["synonyms"]]:
        _, query, hits = _source_search(conn, project, term)
        if hits:
            found.setdefault(query, {"term": term, "query": query, "hits": len(hits)})
    return list(found.values())


def _evidence(text: str) -> dict | None:
    if not text or len(text) > _MAX_EVIDENCE:
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def candidates(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int) -> list[dict]:
    """The concept's translations (its rows with a target term), in order, with their stored evidence parsed (None
    when there is none or it cannot be read)."""
    return [{"id": r["id"], "tgt_term": r["tgt_term"], "status": r["status"], "tgt_context": r["tgt_context"],
             "evidence": _evidence(r["evidence"])}
            for r in _members(conn, project, concept_id) if r["tgt_term"]]


def add_candidate(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int, text: str) -> dict:
    """Adds a candidate translation to the concept: it fills the empty-translation row of the concept's first source
    term when there is one, else it is a new row of that term. At most `MAX_CANDIDATES`, each once (any case). Its
    evidence and target example are stored with it (see `_store`)."""
    members = _members(conn, project, concept_id)
    main = members[0]
    try:
        tgt = termbase.clean({"tgt_term": text}, partial=True)["tgt_term"]
    except termbase.TermError as exc:
        raise TranslationError(str(exc)) from exc
    if not tgt:
        raise TranslationError("Type a candidate")
    have = {r["tgt_term"].lower() for r in members if r["tgt_term"]}
    if tgt.lower() in have:
        raise TranslationError("That candidate is already there", 409, "candidate_exists")
    if len(have) >= MAX_CANDIDATES:
        raise TranslationError(f"At most {MAX_CANDIDATES} candidates per entry", 409, "too_many_candidates")
    termbase.drop_trashed_twin(conn, project["id"], main["src_lang"], main["tgt_lang"], main["src_term"], tgt)
    empty = next((r for r in members if not r["tgt_term"] and r["src_term"].lower() == main["src_term"].lower()), None)
    try:
        if empty:
            conn.execute("UPDATE terms SET tgt_term=?, status='candidate', updated=CURRENT_TIMESTAMP WHERE id=?",
                         (tgt, empty["id"]))
            term_id = empty["id"]
        else:
            term_id = conn.execute(
                """INSERT INTO terms (project_id, src_lang, tgt_lang, src_term, tgt_term, status, origin, concept_id)
                   VALUES (?,?,?,?,?,'candidate','manual',?)""",
                (project["id"], main["src_lang"], main["tgt_lang"], main["src_term"], tgt, concept_id)).lastrowid
    except sqlite3.IntegrityError as exc:       # the same term and translation in another concept
        raise TranslationError("This term and translation are already in the termbase", 409,
                               "term_exists") from exc
    _store(conn, project, [c for c in candidates(conn, project, concept_id) if c["id"] == term_id], {})
    return next(c for c in candidates(conn, project, concept_id) if c["id"] == term_id)


def remove_candidate(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int, term_id: int) -> None:
    """Moves a candidate to the Trash, unless its row is the concept's last row of that source term (any case): that
    one is emptied instead (its translation, status, evidence and target example), so the source term stays in the
    concept and the entry on the worklist. When an empty row of that term already exists elsewhere in the project
    (the termbase holds each term and translation once), the row goes to the Trash after all."""
    members = _members(conn, project, concept_id)
    row = next((r for r in members if r["id"] == term_id and r["tgt_term"]), None)
    if row is None:
        raise TranslationError("Candidate not found", 404)
    last_of_term = not any(r["id"] != term_id and r["src_term"].lower() == row["src_term"].lower() for r in members)
    taken = conn.execute("""SELECT 1 FROM terms WHERE project_id=? AND src_lang=? AND tgt_lang=?
                            AND lower(src_term)=lower(?) AND tgt_term='' AND id<>? AND deleted_at IS NULL""",
                         (project["id"], row["src_lang"], row["tgt_lang"], row["src_term"], term_id)).fetchone()
    if last_of_term and not taken:
        termbase.drop_trashed_twin(conn, project["id"], row["src_lang"], row["tgt_lang"], row["src_term"], "",
                                   keep_id=term_id)
        conn.execute("""UPDATE terms SET tgt_term='', status='candidate', evidence='', tgt_context='',
                        updated=CURRENT_TIMESTAMP WHERE id=?""", (term_id,))
    else:
        trash.trash_terms(conn, [term_id])


def _check_statuses(statuses: Iterable[str]) -> None:
    if any(s not in termbase.STATUSES for s in statuses):
        raise TranslationError(f"Status must be one of {', '.join(termbase.STATUSES)}")


def _store(conn: sqlite3.Connection, project: sqlite3.Row, rows: list[dict], statuses: dict[int, str]) -> None:
    """Measures the candidates `rows` (see `candidates`) and stores, on each, its status from `statuses` (unchanged
    when not given), the evidence and, when it has no target example, the first example sentence in the Target
    corpus."""
    measured = compare(conn, project, [c["tgt_term"] for c in rows])
    corpus = _side(conn, project, "target")
    today = datetime.date.today().isoformat()
    for c, m in zip(rows, measured, strict=True):
        evidence = {"hits": m["hits"], "docs": m["docs"], "total_docs": m["total_docs"],
                    "per_million": m["per_million"], "domain": m["domain"], "measured": today}
        example = c["tgt_context"]          # never replaced: it may be the user's own
        if not example and m["hits"]:
            example = _example(conn, corpus, m["base_form"])[:termbase.LIMITS["tgt_context"]]
        conn.execute("""UPDATE terms SET status=?, evidence=?, tgt_context=?, updated=CURRENT_TIMESTAMP
                        WHERE id=?""",
                     (statuses.get(c["id"], c["status"]), json.dumps(evidence), example, c["id"]))


def set_status(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int, term_id: int,
               status: str) -> list[dict]:
    """Gives `status` to the candidate and to every other row of the concept with its translation (any case), and
    stores their evidence and target examples (see `_store`). Returns the concept's candidates."""
    rows = candidates(conn, project, concept_id)
    row = next((c for c in rows if c["id"] == term_id), None)
    if row is None:
        raise TranslationError("Candidate not found", 404)
    _check_statuses([status])
    same = [c for c in rows if c["tgt_term"].lower() == row["tgt_term"].lower()]
    _store(conn, project, same, {c["id"]: status for c in same})
    return candidates(conn, project, concept_id)


# --------------------------------------------------------------------------- synonyms
def join(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int, concept_ids: list[int]) -> dict:
    """Moves the rows of the concepts `concept_ids` (those in the Trash too, so none is left under a number that can
    be given out again) into `concept_id`. Where the live rows of one translation (any case) then disagree on the
    status, all take the strongest and it is listed in `clashes`. `undo` (see `restore`) holds, of every changed row,
    its concept and status before and the status the join left (`joined_status`); it also names the rows already in
    `concept_id` whose source term one of the others brings too, so that `restore` knows the term was there."""
    ids = list({concept_id, *concept_ids})
    for each in ids:
        _members(conn, project, each)
    rows = conn.execute(f"""SELECT id, concept_id, status, src_term, tgt_term, src_lang, deleted_at FROM terms
                            WHERE project_id=? AND concept_id IN ({",".join("?" * len(ids))}) ORDER BY id""",
                        (project["id"], *ids)).fetchall()
    moved = [r for r in rows if r["concept_id"] != concept_id]
    changed = {r["id"] for r in moved}
    conn.executemany("UPDATE terms SET concept_id=?, updated=CURRENT_TIMESTAMP WHERE id=?",
                     [(concept_id, term_id) for term_id in changed])
    if moved:
        stayed = [r for r in rows if r["concept_id"] == concept_id]
        changed.update(r["id"] for r in _matching(stayed, [r["src_term"] for r in moved], moved[0]["src_lang"]))
    by_translation: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["tgt_term"] and r["deleted_at"] is None:
            by_translation[r["tgt_term"].lower()].append(dict(r))
    clashes, joined = [], {}
    for same in by_translation.values():
        if len({r["status"] for r in same}) > 1:
            status = termbase.strongest_status(same)
            joined.update({r["id"]: status for r in same})
            changed.update(r["id"] for r in same if r["status"] != status)
            termbase.set_row_status(conn, [r["id"] for r in same], status)
            clashes.append({"translation": same[0]["tgt_term"], "status": status})
    undo = [{"id": r["id"], "concept_id": r["concept_id"], "status": r["status"],
             "joined_status": joined.get(r["id"], r["status"])} for r in rows if r["id"] in changed]
    return {"concept_id": concept_id, "added_id": None, "undo": undo, "clashes": clashes}


def _matching(rows: list[sqlite3.Row], terms: list[str], lang: str) -> list[sqlite3.Row]:
    """The rows whose source term is one of `terms`: the same lemmas (as `termbase.lemma_matches` compares them), or
    the same text in any case."""
    keys = termhits.lemma_keys([*terms, *(r["src_term"] for r in rows)], lang)
    lemmas = {keys[t][1] for t in terms} - {""}
    texts = {t.lower() for t in terms}
    return [r for r in rows if r["src_term"].lower() in texts or keys[r["src_term"]][1] in lemmas]


def _term_rows(conn: sqlite3.Connection, project: sqlite3.Row, main: sqlite3.Row, src_term: str) -> list[sqlite3.Row]:
    """The live rows of the project, in the language pair of `main`, whose source term is `src_term` (see
    `_matching`)."""
    rows = conn.execute("""SELECT id, concept_id, src_term FROM terms WHERE project_id=? AND src_lang=? AND tgt_lang=?
                           AND deleted_at IS NULL ORDER BY id""", (project["id"], main["src_lang"], main["tgt_lang"]))
    return _matching(rows.fetchall(), [src_term], main["src_lang"])


def add_synonym(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int, text: str) -> dict:
    """Gives the concept another source term. Where the term is already in other concepts, they are joined into this
    one (see `join`); else it gets a row without a translation, `added_id`."""
    main = _members(conn, project, concept_id)[0]
    try:
        src = termbase.clean({"src_term": text}, partial=True)["src_term"]
    except termbase.TermError as exc:
        raise TranslationError(str(exc)) from exc
    if not src:
        raise TranslationError("Type a synonym")
    found = _term_rows(conn, project, main, src)
    if any(r["concept_id"] == concept_id for r in found):
        raise TranslationError("That term is already there", 409, "synonym_exists")
    others = [r["concept_id"] for r in found if r["concept_id"] is not None]
    if others:
        return join(conn, project, concept_id, others)
    termbase.drop_trashed_twin(conn, project["id"], main["src_lang"], main["tgt_lang"], src, "")
    try:
        added = conn.execute(
            """INSERT INTO terms (project_id, src_lang, tgt_lang, src_term, tgt_term, status, origin, concept_id)
               VALUES (?,?,?,?,'','candidate','manual',?)""",
            (project["id"], main["src_lang"], main["tgt_lang"], src, concept_id)).lastrowid
    except sqlite3.IntegrityError as exc:       # a row of it that belongs to no concept
        raise TranslationError("This term and translation are already in the termbase", 409,
                               "term_exists") from exc
    return {"concept_id": concept_id, "added_id": added, "undo": [], "clashes": []}


def separate(conn: sqlite3.Connection, project: sqlite3.Row, concept_id: int, src_term: str) -> int:
    """Moves the concept's rows of the source term `src_term` (see `_term_rows`), with their translations, to a new
    concept and returns its number. The concept must keep another term."""
    members = _members(conn, project, concept_id)
    found = {r["id"] for r in _term_rows(conn, project, members[0], src_term)}
    moved = [r["id"] for r in members if r["id"] in found]
    if not moved:
        raise TranslationError("Term not found", 404)
    if len(moved) == len(members):
        raise TranslationError("The entry has no other term", 409, "one_term")
    new = termbase.next_concept(conn)
    conn.executemany("UPDATE terms SET concept_id=?, updated=CURRENT_TIMESTAMP WHERE id=?",
                     [(new, term_id) for term_id in moved])
    return new


def restore(conn: sqlite3.Connection, project: sqlite3.Row, rows: list[dict]) -> None:
    """Undoes a join, given its `undo` (see `join`), keeping what was done since. Each row goes back to its concept;
    its status goes back only if it still has the one the join left (a row without a translation stays a candidate).
    Rows no longer in the database are skipped. A source term going back takes with it the rows added to it since
    (see `_followers`). When the old concept number has since been given to other rows, the rows going back to it get
    a new one together."""
    _check_statuses(r[key] for r in rows for key in ("status", "joined_status"))
    ids = list({r["id"] for r in rows})
    marks = ",".join("?" * len(ids))
    now = {r["id"]: r for r in conn.execute(
        f"""SELECT id, project_id, concept_id, status, src_term, tgt_term, src_lang, tgt_lang FROM terms
            WHERE id IN ({marks})""", ids)}
    if any(r["project_id"] != project["id"] for r in now.values()):
        raise TranslationError("Only the entries of this project can be restored")
    groups: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        if r["id"] in now:
            groups[r["concept_id"]].append(r)
    # the listed rows that belong where they are: their terms are not taken away from there
    listed = [r for group in groups.values() for r in group]
    staying = [now[r["id"]] for r in listed if now[r["id"]]["concept_id"] == r["concept_id"]]
    for old, group in groups.items():
        target = old
        # rows that never left the old number keep it theirs, whoever else has it
        if all(now[r["id"]]["concept_id"] != old for r in group) and conn.execute(
                f"SELECT 1 FROM terms WHERE concept_id=? AND id NOT IN ({marks})", (old, *ids)).fetchone():
            target = max(termbase.next_concept(conn), max(groups) + 1)     # not a number still to be restored
        returning = [now[r["id"]] for r in group if now[r["id"]]["concept_id"] != target]
        followers = _followers(conn, project, returning, staying, ids)
        for r in group:
            row = now[r["id"]]
            back = row["status"] == r["joined_status"] and (row["tgt_term"] or r["status"] == "candidate")
            status = r["status"] if back else row["status"]
            conn.execute("UPDATE terms SET concept_id=?, status=?, updated=CURRENT_TIMESTAMP WHERE id=?",
                         (target, status, r["id"]))
        conn.executemany("UPDATE terms SET concept_id=?, updated=CURRENT_TIMESTAMP WHERE id=?",
                         [(target, term_id) for term_id in followers])


def _followers(conn: sqlite3.Connection, project: sqlite3.Row, returning: list[sqlite3.Row],
               staying: list[sqlite3.Row], listed: list[int]) -> list[int]:
    """The rows (in the Trash too) not among `listed` that have to leave with the `returning` rows: those in the
    concept these are leaving, with one of their source terms, unless a row `staying` there has that term too."""
    found = []
    for concept, src_lang, tgt_lang in {(r["concept_id"], r["src_lang"], r["tgt_lang"]) for r in returning}:
        others = conn.execute(
            f"""SELECT id, src_term FROM terms WHERE project_id=? AND concept_id=? AND src_lang=? AND tgt_lang=?
                AND id NOT IN ({",".join("?" * len(listed))})""",
            (project["id"], concept, src_lang, tgt_lang, *listed)).fetchall()
        leaving = _matching(others, [r["src_term"] for r in returning if r["concept_id"] == concept], src_lang)
        kept = {r["id"] for r in _matching(leaving, [r["src_term"] for r in staying if r["concept_id"] == concept],
                                           src_lang)}
        found += [r["id"] for r in leaving if r["id"] not in kept]
    return found
