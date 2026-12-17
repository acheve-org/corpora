"""Termbase: validation and queries for the (source term, translation) entries of a project."""
import re

from .. import nlp, trash
from . import termhits

# approved = the preferred term, admitted = an acceptable alternative, superseded = obsolete, forbidden = do not use
STATUSES = ("candidate", "approved", "admitted", "superseded", "forbidden")
NEEDS_TRANSLATION = ("approved", "admitted", "superseded", "forbidden")
STATUS_ORDER = ("approved", "forbidden", "admitted", "superseded", "candidate")    # strongest first
STRENGTH = {s: i for i, s in enumerate(STATUS_ORDER)}                            # status -> place, 0 strongest
# what a row says about its translation; everything else it says is about its source term (or the concept)
_TRANSLATION_FIELDS = ("tgt_term", "status", "tgt_context", "tgt_gender", "tgt_number", "tgt_note", "notes")
POS_VALUES = ("noun", "verb", "adjective", "adverb", "properNoun", "other")   # TBX-Basic partOfSpeech values
ORIGINS = ("manual", "frequency", "keyness", "collocation", "ngram", "concordance", "equivalent", "job")
UPOS_TO_TBX = {"NOUN": "noun", "VERB": "verb", "AUX": "verb", "ADJ": "adjective", "ADV": "adverb",
               "PROPN": "properNoun"}
GENDERS = ("masculine", "feminine", "neuter", "other")                  # TBX-Basic grammaticalGender values
NUMBERS = ("singular", "plural", "dual", "mass", "other")                # no TBX-Basic category: CSV and Excel only
_GENDER_WORDS = {"m": "masculine", "masc": "masculine", "masculino": "masculine", "maschile": "masculine",
                 "f": "feminine", "fem": "feminine", "femenino": "feminine", "femminile": "feminine",
                 "n": "neuter", "neutro": "neuter", "mf": "other", "m/f": "other", "otro": "other", "altro": "other"}
_NUMBER_WORDS = {"sg": "singular", "sing": "singular", "singolare": "singular", "pl": "plural", "plur": "plural",
                 "plurale": "plural", "dualnumber": "dual", "massa": "mass", "masa": "mass", "otro": "other",
                 "altro": "other"}
LIMITS = {"src_term": 200, "tgt_term": 200, "domain": 80, "definition": 2000, "notes": 2000,
          "context": 1000, "context_source": 300, "tgt_context": 2000, "src_note": 2000, "tgt_note": 2000}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")    # characters XML 1.0 cannot carry


class TermError(ValueError):
    pass


class TermConflict(TermError):
    """The project already has an entry with the same source lemma and the same translation."""


def _text(value, field: str, *, multiline: bool = False) -> str:
    value = _CONTROL.sub("", str(value or ""))
    value = value.strip() if multiline else " ".join(value.split())
    if len(value) > LIMITS[field]:
        raise TermError(f"{field.replace('_', ' ').capitalize()} is longer than {LIMITS[field]} characters")
    return value


def _live_rows(conn, project_id: int, src_lang: str, tgt_lang: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT id, src_term, tgt_term, status, concept_id FROM terms WHERE project_id=? AND src_lang=?
           AND tgt_lang=? AND deleted_at IS NULL ORDER BY id""", (project_id, src_lang, tgt_lang))]


def lemma_matches(conn, project_id: int, src_lang: str, tgt_lang: str, src_term: str, *,
                  exclude_id: int | None = None) -> list[dict]:
    """The live entries of the project and pair whose source term has the same lemmas as `src_term` (so "paredes"
    finds "pared", "paredes maestras" finds "pared maestra"), by id; `exclude_id` leaves one entry out."""
    rows = [r for r in _live_rows(conn, project_id, src_lang, tgt_lang) if r["id"] != exclude_id]
    keys = termhits.lemma_keys([src_term, *(r["src_term"] for r in rows)], src_lang)
    key = keys[src_term][1]
    if not key:
        return []
    return [r for r in rows if keys[r["src_term"]][1] == key]


def suggested_lemma(src_term: str, lang: str) -> str | None:
    """The lemma of a single word that is not in its lemma form ("paredes" -> "pared"); None otherwise."""
    form, lemma = termhits.lemma_keys([src_term], lang)[src_term]
    if not form or " " in form or lemma == form:
        return None
    return lemma


def check_lemma_duplicate(conn, project_id: int, src_lang: str, tgt_lang: str, src_term: str, tgt_term: str, *,
                          exclude_id: int | None = None) -> None:
    """Refuse an entry whose source lemma and translation (any case) are already in the project's termbase."""
    tgt = (tgt_term or "").lower()
    for m in lemma_matches(conn, project_id, src_lang, tgt_lang, src_term, exclude_id=exclude_id):
        if (m["tgt_term"] or "").lower() == tgt:
            raise TermConflict("This term and translation are already in the termbase")


def pair_changed(old_src: str, old_tgt: str, new_src: str, new_tgt: str, src_lang: str) -> bool:
    """Whether an edit gives the entry another source lemma or another translation (any case): only then is it
    checked for lemma duplicates, so an entry that already had one (from before lemma matching) can still be saved."""
    if (old_tgt or "").lower() != (new_tgt or "").lower():
        return True
    keys = termhits.lemma_keys([old_src, new_src], src_lang)
    return keys[old_src][1] != keys[new_src][1]


def concept_index(conn, project_id: int, src_lang: str, tgt_lang: str) -> dict[str, int]:
    """Source lemma key -> concept of the first live entry (by id) with that key and a concept."""
    rows = [r for r in _live_rows(conn, project_id, src_lang, tgt_lang) if r["concept_id"] is not None]
    keys = termhits.lemma_keys([r["src_term"] for r in rows], src_lang)
    index: dict[str, int] = {}
    for r in rows:
        key = keys[r["src_term"]][1]
        if key:
            index.setdefault(key, r["concept_id"])
    return index


def assign_concept(conn, project_id: int, src_lang: str, tgt_lang: str, src_term: str,
                   explicit: int | None = None, *, index: dict[str, int] | None = None) -> int:
    """The concept a new row belongs to. `explicit` joins an existing concept of the same project and language pair
    (a synonym of it); otherwise the row joins the concept of the rows whose source term has the same lemmas (any
    case, any inflection), or starts a new one. `index` (see `concept_index`) saves rebuilding it for each row."""
    if explicit is not None:
        row = conn.execute("""SELECT 1 FROM terms WHERE concept_id=? AND project_id=? AND src_lang=?
                              AND tgt_lang=? AND deleted_at IS NULL""",
                           (explicit, project_id, src_lang, tgt_lang)).fetchone()
        if not row:
            raise TermError("That concept does not exist in this project and language pair")
        return explicit
    if index is None:
        index = concept_index(conn, project_id, src_lang, tgt_lang)
    key = termhits.lemma_keys([src_term], src_lang)[src_term][1]
    if key in index:
        return index[key]
    return next_concept(conn)


def next_concept(conn) -> int:
    """A concept number no row has."""
    return conn.execute("SELECT COALESCE(MAX(concept_id), 0) + 1 FROM terms").fetchone()[0]


def clean(fields: dict, *, partial: bool = False) -> dict:
    """Validate and normalise the fields of an entry (only those present when `partial`)."""
    out: dict = {}
    for name in ("src_term", "tgt_term", "domain", "context_source"):
        if name in fields:
            out[name] = _text(fields[name], name)
    for name in ("definition", "notes", "context", "tgt_context", "src_note", "tgt_note"):
        if name in fields:
            out[name] = _text(fields[name], name, multiline=True)
    for side in ("src", "tgt"):
        for name, values, words in ((f"{side}_gender", GENDERS, _GENDER_WORDS),
                                    (f"{side}_number", NUMBERS, _NUMBER_WORDS)):
            if name in fields:
                word = str(fields[name] or "").strip().lower()
                value = next((v for v in values if v.lower() == word), words.get(word, "" if not word else None))
                if value is None:
                    raise TermError(f"{name.replace('_', ' ').capitalize()} must be one of {', '.join(values)}")
                out[name] = value
    if "pos" in fields:
        pos = str(fields["pos"] or "").strip()
        pos = UPOS_TO_TBX.get(pos.upper(), pos)
        if pos and pos not in POS_VALUES:
            raise TermError(f"Part of speech must be one of {', '.join(POS_VALUES)}")
        out["pos"] = pos
    if "status" in fields:
        if fields["status"] not in STATUSES:
            raise TermError(f"Status must be one of {', '.join(STATUSES)}")
        out["status"] = fields["status"]
    if "origin" in fields:
        out["origin"] = fields["origin"] if fields["origin"] in ORIGINS else "manual"
    for name in ("src_lang", "tgt_lang"):
        if fields.get(name):
            if fields[name] not in nlp.SUPPORTED:
                raise TermError(f"{name} must be one of {', '.join(nlp.SUPPORTED)}")
            out[name] = fields[name]
    if not partial:
        if not out.get("src_term"):
            raise TermError("The source term is required")
        if "src_lang" not in out or "tgt_lang" not in out:
            raise TermError("A termbase entry needs a source and a target language")
        if out["tgt_lang"] == out["src_lang"]:
            raise TermError("The target language must differ from the source language")
    return out


def check_consistency(entry: dict) -> None:
    """Rules across fields: every status but candidate needs a translation."""
    if entry["status"] in NEEDS_TRANSLATION and not entry["tgt_term"]:
        raise TermError(f"A {entry['status']} entry needs a translation")


def project_where(project: str) -> tuple[str, list]:
    """'' = every live project, otherwise a project id (a project in the Trash has no entries to show)."""
    live = "t.project_id IN (SELECT id FROM projects WHERE deleted_at IS NULL)"
    if project == "":
        return live, []
    if not project.isdigit():
        raise TermError("project must be empty or a project id")
    return f"t.project_id=? AND {live}", [int(project)]


# Sortable columns (whitelisted: they are interpolated into the SQL). Text sorts case-insensitively.
SORT_COLUMNS = {"src_term": "lower(t.src_term)", "tgt_term": "lower(t.tgt_term)", "pos": "t.pos",
                "status": "t.status", "domain": "lower(t.domain)", "updated": "t.updated", "created": "t.created",
                "context": "lower(t.context)"}


def list_terms(conn, project: str = "", statuses: tuple[str, ...] = (), q: str = "", limit: int = 5000, *,
               sort: str = "", desc: bool = False, domain: str = "", pos: str = "",
               modified_since: str = "") -> list[dict]:
    """Entries of a project (or of every live project), filtered and sorted in SQL so a large termbase is cut after
    sorting, not before. `domain` matches exactly (case-insensitive), `pos` exactly, `modified_since` is an ISO date
    (YYYY-MM-DD)."""
    scope, params = project_where(project)
    where = [scope, "t.deleted_at IS NULL"]
    if statuses:
        where.append(f"t.status IN ({','.join('?' * len(statuses))})")
        params += statuses
    if domain:
        where.append("lower(t.domain)=?")
        params.append(domain.strip().lower())
    if pos:
        where.append("t.pos=?")
        params.append(pos)
    if modified_since:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", modified_since):
            raise TermError("modified_since must be a date like 2026-01-31")
        where.append("t.updated >= ?")
        params.append(modified_since)
    if q.strip():
        like = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(lower(t.src_term) LIKE ? ESCAPE '\\' OR lower(t.tgt_term) LIKE ? ESCAPE '\\')")
        params += [like, like]
    if sort and sort not in SORT_COLUMNS:
        raise TermError(f"sort must be one of {', '.join(SORT_COLUMNS)}")
    order = ""
    if sort:
        order = f"{SORT_COLUMNS[sort]} {'DESC' if desc else 'ASC'}, "
    rows = conn.execute(
        f"""SELECT t.*, p.name AS project FROM terms t JOIN projects p ON p.id=t.project_id
            WHERE {' AND '.join(where)} ORDER BY {order}lower(t.src_term), lower(t.tgt_term), t.id LIMIT ?""",
        [*params, limit]).fetchall()
    return [dict(r) for r in rows]


def concept_rows(rows: list[dict]) -> list[dict]:
    """Every source term of a concept with every translation of it, sorted by the two. A stored pair is returned as
    it is, but for its status; a missing one is made of a row of the source term and, for the translation, of the row
    with the strongest status. Every pair has the strongest status of its translation in the concept. A concept
    without translations keeps its rows; otherwise rows without one are dropped."""
    concepts: dict[tuple, list[dict]] = {}
    for r in rows:
        key = (r["project_id"], r["src_lang"], r["tgt_lang"], r["concept_id"] or r["src_term"].lower())
        concepts.setdefault(key, []).append(r)
    out: list[dict] = []
    for members in concepts.values():
        translations: dict[str, dict] = {}
        for r in sorted(members, key=lambda r: STRENGTH[r["status"]]):
            if r["tgt_term"]:
                translations.setdefault(r["tgt_term"].lower(), r)
        if not translations:
            out += members
            continue
        sources: dict[str, dict] = {}
        for r in sorted(members, key=lambda r: not r["tgt_term"]):          # a stored pair says the most
            sources.setdefault(r["src_term"].lower(), r)
        stored = {(r["src_term"].lower(), r["tgt_term"].lower()): r for r in members}
        for src, source in sources.items():
            for tgt, translation in translations.items():
                pair = (stored.get((src, tgt))
                        or {**source, **{k: translation[k] for k in _TRANSLATION_FIELDS if k in translation}})
                out.append({**pair, "status": translation["status"]})
    return sorted(out, key=lambda r: (r["src_term"].lower(), r["tgt_term"].lower()))


def same_translation(conn, ids: list[int]) -> list[dict]:
    """The live rows (id, status) holding one translation of a concept: those of `ids` and every other row of their
    concept with the same translation (any case). A row without a translation or a concept shares it with none, so it
    is left out."""
    marks = ",".join("?" * len(ids))
    given = conn.execute(f"""SELECT project_id, concept_id, tgt_term FROM terms WHERE id IN ({marks})
                             AND deleted_at IS NULL AND tgt_term<>'' AND concept_id IS NOT NULL""", ids)
    keys = {(r["project_id"], r["concept_id"], r["tgt_term"].lower()) for r in given}
    concepts = list({concept for _, concept, _ in keys})
    rows = conn.execute(f"""SELECT id, status, project_id, concept_id, tgt_term FROM terms
                            WHERE concept_id IN ({",".join("?" * len(concepts))}) AND deleted_at IS NULL""", concepts)
    return [{"id": r["id"], "status": r["status"]} for r in rows
            if (r["project_id"], r["concept_id"], r["tgt_term"].lower()) in keys]


def set_row_status(conn, ids: list[int], status: str) -> None:
    conn.executemany("UPDATE terms SET status=?, updated=CURRENT_TIMESTAMP WHERE id=? AND status<>?",
                     [(status, i, status) for i in ids])


def rename_in_concept(conn, old, changes: dict) -> None:
    """Carries the edit `changes` made to the row `old` (as it was before) to the other live rows of its concept: a
    translation renamed to another non-empty one is renamed on every row that had it, and a renamed source term on
    every row that had that (any case, both). A row whose new pair the concept already has goes to the Trash instead;
    when another concept has it, `TermConflict` is raised (the caller rolls the whole edit back), as the row's source
    term could otherwise leave the concept. Nothing else of those rows changes, but what was measured and quoted for
    a translation that is now another word. A row without a concept has no others."""
    renames = {name: changes[name] for name in ("src_term", "tgt_term")
               if changes.get(name) and old[name] and changes[name] != old[name]}
    if not renames or old["concept_id"] is None:
        return
    others = conn.execute("""SELECT * FROM terms WHERE project_id=? AND src_lang=? AND tgt_lang=? AND concept_id=?
                             AND id<>? AND deleted_at IS NULL ORDER BY id""",
                          [old[k] for k in ("project_id", "src_lang", "tgt_lang", "concept_id", "id")]).fetchall()
    for r in others:
        new = {name: value for name, value in renames.items() if r[name].lower() == old[name].lower()}
        if not new:
            continue
        key = (r["project_id"], r["src_lang"], r["tgt_lang"], new.get("src_term", r["src_term"]),
               new.get("tgt_term", r["tgt_term"]))
        twin = conn.execute("""SELECT concept_id FROM terms WHERE project_id=? AND src_lang=? AND tgt_lang=?
                               AND lower(src_term)=lower(?) AND lower(tgt_term)=lower(?) AND id<>?
                               AND deleted_at IS NULL""", (*key, r["id"])).fetchone()
        if twin:
            if twin["concept_id"] != old["concept_id"]:
                raise TermConflict("This term and translation are already in the termbase")
            trash.trash_terms(conn, [r["id"]])
            continue
        drop_trashed_twin(conn, *key, keep_id=r["id"])
        if "tgt_term" in new and new["tgt_term"].lower() != r["tgt_term"].lower():
            new |= {"evidence": "", "tgt_context": ""}
        cols = ", ".join(f"{c}=?" for c in new)
        conn.execute(f"UPDATE terms SET {cols}, updated=CURRENT_TIMESTAMP WHERE id=?", [*new.values(), r["id"]])


def strongest_status(rows: list[dict]) -> str:
    return min((r["status"] for r in rows), key=STRENGTH.__getitem__)


def bulk_update(conn, ids: list[int], *, status: str | None = None, domain: str | None = None) -> int:
    """Set the status and/or domain of several entries at once; all or nothing.
    Setting a status that needs a translation fails if any selected entry has none. A status also goes to the other
    rows of their concepts with the same translations (see `same_translation`). Returns how many were selected."""
    if not ids:
        raise TermError("No entries selected")
    changes = clean({k: v for k, v in (("status", status), ("domain", domain)) if v is not None}, partial=True)
    if not changes:
        raise TermError("Nothing to change")
    ids = trash.live_term_ids(conn, ids)
    if not ids:
        raise TermError("No entries selected")
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"SELECT id, tgt_term FROM terms WHERE id IN ({marks})", ids).fetchall()
    if changes.get("status") in NEEDS_TRANSLATION:
        missing = [r["id"] for r in rows if not r["tgt_term"]]
        if missing:
            raise TermError(f"{len(missing)} selected entries have no translation, so they cannot be "
                            f"{changes['status']}")
    cols = ", ".join(f"{c}=?" for c in changes)
    conn.execute(f"UPDATE terms SET {cols}, updated=CURRENT_TIMESTAMP WHERE id IN ({marks})",
                 [*changes.values(), *ids])
    if "status" in changes:
        set_row_status(conn, [r["id"] for r in same_translation(conn, ids)], changes["status"])
    return len(rows)


def bulk_delete(conn, ids: list[int]) -> int:
    """Move entries to the Trash (see trash.py)."""
    if not ids:
        raise TermError("No entries selected")
    return trash.trash_terms(conn, trash.live_term_ids(conn, ids))


def drop_trashed_twin(conn, project_id: int, src_lang: str, tgt_lang: str, src_term: str, tgt_term: str,
                      keep_id: int | None = None) -> None:
    """A trashed entry still occupies its place in the unique index; a live entry with the same key replaces it."""
    conn.execute("""DELETE FROM terms WHERE deleted_at IS NOT NULL AND project_id=? AND src_lang=?
                    AND tgt_lang=? AND lower(src_term)=lower(?) AND lower(tgt_term)=lower(?) AND id IS NOT ?""",
                 (project_id, src_lang, tgt_lang, src_term, tgt_term, keep_id))
