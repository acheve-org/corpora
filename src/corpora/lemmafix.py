"""Hand corrections of the lemmas spaCy gets wrong (table `lemma_fixes`).

A correction says "the word form F (optionally only as part of speech P) has the lemma L" in one language. A rule for
the token's own part of speech wins over one for any part of speech. `nlp.annotate` applies the rules to everything it
annotates; saving or removing a rule rewrites the tokens already stored in that language (every corpus, base corpora and
trashed ones included), so no document has to be re-annotated. Removing a rule gives the tokens spaCy's lemma back: the
sentences holding them are run through the model again.
"""
import re
import threading

from . import db

UPOS = ("ADJ", "ADP", "ADV", "AUX", "CCONJ", "DET", "INTJ", "NOUN", "NUM", "PART", "PRON", "PROPN", "PUNCT", "SCONJ",
        "SYM", "VERB", "X")
MAX_LEN = 80
_WORD = re.compile(r"\S+")

_lock = threading.Lock()
_cache: dict[str, dict[tuple[str, str], str]] = {}       # lang -> {(form, upos): lemma}


def _clean(value: str, what: str) -> str:
    v = value.strip().lower()
    if not v:
        raise ValueError(f"The {what} is empty")
    if len(v) > MAX_LEN:
        raise ValueError(f"The {what} is longer than {MAX_LEN} characters")
    if not _WORD.fullmatch(v):
        raise ValueError(f"The {what} must be one word")
    return v


def _check_upos(upos: str) -> str:
    upos = upos.strip().upper()
    if upos and upos not in UPOS:
        raise ValueError(f"Unknown part of speech '{upos}'")
    return upos


def rules(lang: str) -> dict[tuple[str, str], str]:
    """{(form, upos): lemma} of a language ('' upos = any part of speech); cached until a rule changes."""
    with _lock:
        hit = _cache.get(lang)
    if hit is not None:
        return hit
    with db.session() as conn:
        got = {(r["form"], r["upos"]): r["lemma"]
               for r in conn.execute("SELECT form, upos, lemma FROM lemma_fixes WHERE lang=?", (lang,))}
    with _lock:
        _cache[lang] = got
    return got


def resolve(fixes: dict[tuple[str, str], str], norm: str, upos: str) -> str | None:
    """The corrected lemma of a token, or None when no rule applies."""
    if not fixes:
        return None
    return fixes.get((norm, upos)) or fixes.get((norm, ""))


def forget(lang: str) -> None:
    """Drop everything computed from the old lemmas of this language."""
    from . import related
    from .terms import candidates, termhits
    with _lock:
        _cache.pop(lang, None)
    with related._lock:
        related._cache.clear()
    with candidates._lock:
        candidates._cache.clear()
    termhits._LEMMAS.clear()
    termhits._INDEX.clear()


def listing(conn, lang: str) -> list[dict]:
    """The rules of a language, each with the number of stored tokens it applies to."""
    out = []
    for r in conn.execute("SELECT form, upos, lemma, added FROM lemma_fixes WHERE lang=? ORDER BY form, upos", (lang,)):
        n = conn.execute(
            f"""SELECT COUNT(*) FROM tokens t JOIN documents d ON d.id=t.doc_id JOIN corpora c ON c.id=d.corpus_id
                WHERE c.lang=? AND t.norm=? {'AND t.upos=?' if r['upos'] else ''}""",
            (lang, r["form"], r["upos"]) if r["upos"] else (lang, r["form"])).fetchone()[0]
        out.append({**dict(r), "tokens": n})
    return out


def save(conn, lang: str, form: str, upos: str, lemma: str) -> int:
    """Add or change a rule; returns the number of stored tokens whose lemma changed."""
    form, upos, lemma = _clean(form, "word form"), _check_upos(upos), _clean(lemma, "lemma")
    conn.execute("""INSERT INTO lemma_fixes (lang, form, upos, lemma) VALUES (?,?,?,?)
                    ON CONFLICT (lang, form, upos) DO UPDATE SET lemma=excluded.lemma""", (lang, form, upos, lemma))
    forget(lang)
    return _reapply(conn, lang, form)


def remove(conn, lang: str, form: str, upos: str) -> int:
    """Remove a rule (KeyError when there is none); returns the number of stored tokens whose lemma changed."""
    form, upos = form.strip().lower(), upos.strip().upper()
    if not conn.execute("DELETE FROM lemma_fixes WHERE lang=? AND form=? AND upos=?", (lang, form, upos)).rowcount:
        raise KeyError(form)
    forget(lang)
    return _reapply(conn, lang, form)


def _reapply(conn, lang: str, form: str) -> int:
    """Give every stored token of `form` in `lang` the lemma the rules (or else spaCy) say it has."""
    fixes = {k: v for k, v in _rules_in(conn, lang).items() if k[0] == form}
    rows = conn.execute("""SELECT t.doc_id, t.pos, t.sent, t.upos, t.lemma FROM tokens t
                           JOIN documents d ON d.id=t.doc_id JOIN corpora c ON c.id=d.corpus_id
                           WHERE c.lang=? AND t.norm=?""", (lang, form)).fetchall()
    want: dict[tuple[int, int], str] = {}
    from_model = []
    for r in rows:
        lemma = resolve(fixes, form, r["upos"])
        if lemma is None:
            from_model.append(r)
        else:
            want[(r["doc_id"], r["pos"])] = lemma
    if from_model:
        want.update(_model_lemmas(conn, lang, from_model))
    current = {(r["doc_id"], r["pos"]): r["lemma"] for r in rows}
    changes = [(lemma, doc, pos) for (doc, pos), lemma in want.items() if current[(doc, pos)] != lemma]
    conn.executemany("UPDATE tokens SET lemma=? WHERE doc_id=? AND pos=?", changes)
    return len(changes)


def _rules_in(conn, lang: str) -> dict[tuple[str, str], str]:
    """The rules as this connection sees them (the change being made is not committed yet)."""
    return {(r["form"], r["upos"]): r["lemma"]
            for r in conn.execute("SELECT form, upos, lemma FROM lemma_fixes WHERE lang=?", (lang,))}


def _model_lemmas(conn, lang: str, rows) -> dict[tuple[int, int], str]:
    """spaCy's lemma of each token in `rows`, found by running the sentences that hold them through the model.
    A token the model splits differently this time keeps its lower-case form as lemma."""
    from . import nlp
    sentences: dict[tuple[int, int], list[int]] = {}
    for r in rows:
        sentences.setdefault((r["doc_id"], r["sent"]), []).append(r["pos"])
    texts, offsets = [], []
    for doc_id, sent in sentences:
        toks = conn.execute("SELECT pos, form, sp FROM tokens WHERE doc_id=? AND sent=? ORDER BY pos",
                            (doc_id, sent)).fetchall()
        text, at = "", {}
        for t in toks:
            at[t["pos"]] = (len(text), t["form"])
            text += t["form"] + (" " if t["sp"] else "")
        texts.append(text)
        offsets.append(at)
    out: dict[tuple[int, int], str] = {}
    model = nlp.load_model(lang)
    for (key, wanted), doc, at in zip(sentences.items(), model.pipe(texts, batch_size=64), offsets, strict=True):
        by_start = {tok.idx: tok for tok in doc}
        for pos in wanted:
            start, form = at[pos]
            tok = by_start.get(start)
            out[(key[0], pos)] = ((tok.lemma_ or tok.text) if tok is not None and tok.text == form else form).lower()
    return out


def forms(conn, scope, lang: str, lemma: str | None = None, form: list[str] | None = None) -> list[dict]:
    """The word forms of a scope with this lemma (or these forms), by part of speech, with their counts and the rule
    that applies to each, if any: what the "Correct lemma" dialog shows."""
    from . import analysis
    where, params = analysis.as_scope(scope).where()
    if lemma is not None:
        cond, args = "t.lemma=?", [lemma.strip().lower()]
    else:
        args = sorted({f.strip().lower() for f in form or []})
        cond = f"t.norm IN ({','.join('?' * len(args))})"
    rows = conn.execute(f"""SELECT t.norm AS form, t.upos, t.lemma, COUNT(*) AS freq FROM tokens t
                            JOIN documents d ON d.id=t.doc_id WHERE {where} AND {cond}
                            GROUP BY t.norm, t.upos, t.lemma ORDER BY freq DESC, t.norm LIMIT 200""",
                        (*params, *args)).fetchall()
    fixes = _rules_in(conn, lang)
    return [{**dict(r), "rule": _rule_of(fixes, r["form"], r["upos"])} for r in rows]


def _rule_of(fixes: dict[tuple[str, str], str], form: str, upos: str) -> dict | None:
    for key in ((form, upos), (form, "")):
        if key in fixes:
            return {"form": key[0], "upos": key[1], "lemma": fixes[key]}
    return None
