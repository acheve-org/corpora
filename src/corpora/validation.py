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

The corpus evidence lists the content words and repeated phrases of the translation that the project's Target
corpus has little or no evidence for. The texts are analysed and forgotten: a saved report keeps only these
findings.
"""
import sqlite3
from collections import Counter, defaultdict

from . import analysis, importer, ingest, nlp
from .language import langcheck
from .terms import termbase, termhits

MAX_EVIDENCE = 25
MAX_PHRASE_LOOKUPS = 500        # at most this many repeated phrases are looked up in the Target corpus
MAX_WORD_HITS = 1               # a word is listed when the Target corpus has it at most this often (by lemma)
PHRASE_LENGTHS = (4, 3, 2)       # the lengths of a repeated phrase, in words


def _contains(longer: tuple, shorter: tuple) -> bool:
    n = len(shorter)
    return any(longer[i:i + n] == shorter for i in range(len(longer) - n + 1))


def repeated_phrases(tokens: list[tuple]) -> list[tuple[tuple[str, ...], int, int]]:
    """Phrases (2-4 words, by word form, no stopword at either edge, inside one sentence) that the text uses at
    least twice: (words, times, position of the first token of the first occurrence), in order of first
    appearance. A phrase contained in a longer one with the same count is redundant and left out."""
    counts: Counter = Counter()
    first: dict[tuple[str, ...], int] = {}
    by_sentence: dict[int, list[tuple]] = defaultdict(list)
    for t in tokens:
        by_sentence[t[1]].append(t)
    for sent in by_sentence.values():
        for n in PHRASE_LENGTHS:
            for i in range(len(sent) - n + 1):
                win = sent[i:i + n]
                if all(t[6] for t in win) and not win[0][7] and not win[-1][7]:
                    key = tuple(t[3] for t in win)
                    counts[key] += 1
                    first[key] = min(first.get(key, win[0][0]), win[0][0])
    repeated = [(k, c) for k, c in counts.items() if c >= 2]
    keep = [(k, c, first[k]) for k, c in repeated
            if not any(len(k2) > len(k) and c2 == c and _contains(k2, k) for k2, c2 in repeated)]
    keep.sort(key=lambda kcf: kcf[2])
    return keep
FLAGS = ("forbidden used", "missing", "mixed", "as expected", "not settled")
_FLAG_ORDER = {"forbidden used": 0, "missing": 1, "mixed": 2}


def termbase_check(conn: sqlite3.Connection, project: sqlite3.Row, source_text: str, translation_text: str) -> dict:
    """The termbase check of `translation_text` against `source_text`: {summary, rows, highlights}.

    `rows`: one per concept found in the source, {concept_id, src_term, source_count, approved: [{term, count}],
    variants: [{term, status, count, other_concept}], flag}, flagged ones first (forbidden used, missing, mixed),
    then by source count, most first, and source term. `highlights`: the translation's paragraphs holding a mark of
    those concepts, [{text, marks: [{start, end, concepts, kinds}]}], `kinds` giving what the mark is to each of
    its concepts (`term`, `forbidden` or `variant`)."""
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
            kinds = {}             # what the mark is to each concept found, as that concept's rows judge it
            for concept, rows in hit.items():
                best = min(rows, key=lambda r: termbase.STRENGTH.get(r["status"], 99))
                key = best["tgt_term"].lower()
                if best["status"] == "approved":
                    approved[concept][key]["count"] += 1
                    kinds[concept] = "term"
                else:
                    variants[concept].setdefault(key, {"term": best["tgt_term"], "status": best["status"],
                                                       "count": 0})["count"] += 1
                    own = not approved_elsewhere.get(key, set()) - {concept}
                    kinds[concept] = "forbidden" if best["status"] == "forbidden" and own else "variant"
            marks.append({"start": mark["start"], "end": mark["end"], "concepts": sorted(hit),
                          "kinds": {c: kinds[c] for c in sorted(kinds)}})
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


def _positions_of(tokens: list[tuple], translations: set[tuple[str, ...]]) -> set[int]:
    """The indexes of `tokens` that are part of a use of a multi-word translation (matched by forms or lemmas)."""
    wanted = {tuple(w.lower() for w in words) for words in translations if len(words) > 1}
    forms = [t[3].lower() for t in tokens]
    lemmas = [t[4].lower() for t in tokens]
    return {j for n in {len(w) for w in wanted} for i in range(len(tokens) - n + 1)
            if tuple(forms[i:i + n]) in wanted or tuple(lemmas[i:i + n]) in wanted
            for j in range(i, i + n)}


def corpus_evidence(conn: sqlite3.Connection, project: sqlite3.Row, translation_tokens: list[tuple],
                    progress=None) -> dict:
    """Words and phrases of the translation (`nlp.annotate` tokens) with little or no evidence in the project's
    Target corpus: {empty_target, items: [{item, words, target_hits, target_docs, note}]}.

    Words (by lemma; no stopwords, numbers or proper nouns) seen at most once in the Target corpus; phrases (2-4
    words, repeated in the translation, no stopword at either edge, no proper noun) never seen there as a phrase,
    unless they hold a word already listed as not found. Any translation in the termbase is left to the termbase
    check. At most 25, least evidence first, then in order of first appearance. `progress(fraction)` follows the
    phrase lookups."""
    target = conn.execute("SELECT id FROM corpora WHERE project_id=? AND role='target'",
                          (project["id"],)).fetchone()["id"]
    if not analysis.n_docs(conn, target):
        return {"empty_target": True, "items": []}
    translations = _termbase_translations(conn, project)

    used = _positions_of(translation_tokens, translations)
    first: dict[str, int] = {}
    for i, t in enumerate(translation_tokens):
        if i not in used and t[6] and not t[7] and t[5] not in ("PROPN", "NUM") \
                and (t[3],) not in translations and (t[4],) not in translations:
            first.setdefault(t[4], t[0])
    hits = analysis.counts_for(conn, target, "lemma", list(first))
    found: list[tuple[int, int, dict]] = []          # (target hits, first position, item)
    for lemma, at in first.items():
        if hits[lemma] <= MAX_WORD_HITS:     # docs = hits here: one occurrence is in one document
            found.append((hits[lemma], at, {"item": lemma, "words": 1, "target_hits": hits[lemma],
                                            "target_docs": hits[lemma],
                                            "note": "rare" if hits[lemma] else "not found"}))
    not_found = {lemma for lemma, at in first.items() if not hits[lemma]}

    # Phrases come in order of first appearance and a listed one has no hits, so once MAX_EVIDENCE of them are
    # listed no later phrase can sort into the first MAX_EVIDENCE items: stop there.
    index_of = {t[0]: i for i, t in enumerate(translation_tokens)}
    phrases = repeated_phrases(translation_tokens)
    listed = lookups = 0
    for n, (words, _, at) in enumerate(phrases):
        if listed >= MAX_EVIDENCE or lookups >= MAX_PHRASE_LOOKUPS:
            break
        if progress:
            progress(n / len(phrases))
        start = index_of[at]
        span = translation_tokens[start:start + len(words)]
        lemmas = tuple(t[4] for t in span)
        if words in translations or lemmas in translations or not_found & set(lemmas) \
                or any(t[5] == "PROPN" for t in span):
            continue
        lookups += 1
        if not analysis._find_hits(conn, target, list(words), "norm", limit=1):
            listed += 1
            found.append((0, at, {"item": " ".join(words), "words": len(words), "target_hits": 0,
                                  "target_docs": 0, "note": "not found as a phrase"}))
    found.sort(key=lambda f: (f[0], f[1]))
    return {"empty_target": False, "items": [item for _, _, item in found[:MAX_EVIDENCE]]}


def _termbase_translations(conn: sqlite3.Connection, project: sqlite3.Row) -> set[tuple[str, ...]]:
    """The word forms and the lemmas of every live translation (any status) in the project's termbase."""
    terms = sorted({" ".join(r[0].split()) for r in conn.execute(
        """SELECT tgt_term FROM terms WHERE project_id=? AND tgt_lang=? AND deleted_at IS NULL
           AND tgt_term IS NOT NULL AND TRIM(tgt_term)<>''""", (project["id"], project["tgt_lang"]))})
    if not terms:
        return set()
    spans: list[tuple[int, int]] = []
    toks = list(nlp.annotate("\n".join(terms), project["tgt_lang"], None, spans))
    out: set[tuple[str, ...]] = set()
    for a, b in spans:
        out.add(tuple(t[3] for t in toks[a:b]))
        out.add(tuple(t[4] for t in toks[a:b]))
    return out


def validate(conn: sqlite3.Connection, project: sqlite3.Row, source_text: str, translation_text: str, *,
             source_label: str, translation_label: str, force_language: bool = False, progress=None,
             source_pasted: bool = False) -> dict:
    """The validation report of a translation against its source: the termbase check, the highlighted translation
    and the corpus evidence. The same text limits as Job analysis apply to both texts, and the translation must
    look like the project's target language (`language_mismatch` unless `force_language`)."""
    source_text = ingest.normalize_text(source_text)
    translation_text = ingest.normalize_text(translation_text)
    for name, text in (("source text", source_text), ("translation", translation_text)):
        if len(text) < importer.MIN_CHARS:
            raise importer.ImportRejected(400, f"The {name} is too short to analyse")
        if len(text) > ingest.MAX_TEXT_CHARS:
            raise importer.ImportRejected(413, f"The {name} is too large to analyse", "too_large")
    if source_pasted and not force_language:            # a source document was checked when it was added
        check = langcheck.check(source_text, project["src_lang"])
        if check["verdict"] == "mismatch":
            raise importer.ImportRejected(
                422, f"This source passage looks {nlp.SUPPORTED[check['detected']]}, but the project translates from "
                     f"{nlp.SUPPORTED[project['src_lang']]}. Tick “analyse even if the language looks wrong” to "
                     "continue.", "language_mismatch")
    lang = project["tgt_lang"]
    check = langcheck.check(translation_text, lang)
    if check["verdict"] == "mismatch" and not force_language:
        raise importer.ImportRejected(
            422, f"This translation looks {nlp.SUPPORTED[check['detected']]}, but the project translates into "
                 f"{nlp.SUPPORTED[lang]}. Tick “analyse even if the language looks wrong” to continue.",
            "language_mismatch")
    if progress:
        progress(0.1)
    result = termbase_check(conn, project, source_text, translation_text)
    if progress:
        progress(0.6)
    evidence = corpus_evidence(conn, project, list(nlp.annotate(translation_text, lang)),
                               progress=(lambda f: progress(0.6 + 0.4 * f)) if progress else None)
    if progress:
        progress(1.0)
    return {**result, "evidence": evidence, "source_label": source_label, "translation_label": translation_label,
            "kind": "validation"}
