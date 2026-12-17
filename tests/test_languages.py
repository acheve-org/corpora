import contextlib
import sqlite3

import pytest

from corpora import cql, db, nlp
from corpora.language import languages


def _add_corpus(lang, deleted=False):
    with db.session() as conn:
        conn.execute("INSERT INTO corpora (name,lang,deleted_at) VALUES ('c',?,?)",
                     (lang, "2026-01-01" if deleted else None))


@pytest.fixture()
def xx(client):
    languages.add("xx", "Testish", "sm", "xxx")
    yield
    with db.session() as conn:
        conn.execute("DELETE FROM corpora WHERE lang='xx'")
    with contextlib.suppress(KeyError):
        languages.remove("xx")


def test_add_get_update_remove_roundtrip(xx):
    assert languages.get("xx").name == "Testish"
    with pytest.raises(ValueError):
        languages.add("xx", "Again", None, "")
    languages.update("xx", name="Other", model_size=None, tesseract="yyy")
    got = languages.get("xx")
    assert (got.name, got.model_size, got.tesseract) == ("Other", None, "yyy")
    languages.update("xx", name="Third")                 # model_size left untouched
    assert languages.get("xx").model_size is None
    languages.remove("xx")
    assert languages.get("xx") is None
    with pytest.raises(KeyError):
        languages.update("xx", name="n")


def test_remove_refused_with_live_corpus(xx):
    _add_corpus("xx")
    with pytest.raises(languages.LanguageInUse) as e:
        languages.remove("xx")
    assert e.value.count == 1


def test_remove_refused_when_only_trashed_corpus_exists(xx):
    _add_corpus("xx", deleted=True)
    with pytest.raises(languages.LanguageInUse) as e:
        languages.remove("xx")
    assert e.value.count == 1


def _add_base_corpus(lang, trashed=False):
    with db.session() as conn:
        cid = conn.execute("INSERT INTO corpora (name,lang,is_reference) VALUES ('base',?,1)", (lang,)).lastrowid
        conn.execute("INSERT INTO documents (corpus_id,title,text,text_hash) VALUES (?,'d','t','h')", (cid,))
        if trashed:
            from corpora import trash
            trash.trash_corpus(conn, cid)
    return cid


@pytest.mark.parametrize("trashed", [False, True])
def test_base_corpus_is_not_counted_as_a_corpus_using_the_language(xx, trashed):
    _add_base_corpus("xx", trashed=trashed)
    assert languages.corpus_count("xx") == 0
    _add_corpus("xx")
    assert languages.corpus_count("xx") == 1


@pytest.mark.parametrize("trashed", [False, True])
def test_remove_deletes_the_language_base_corpus(xx, trashed):
    cid = _add_base_corpus("xx", trashed=trashed)
    languages.remove("xx")
    assert languages.get("xx") is None
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE id=?", (cid,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM documents WHERE corpus_id=?", (cid,)).fetchone()[0] == 0


def test_remove_refused_keeps_the_base_corpus(xx):
    cid = _add_base_corpus("xx")
    _add_corpus("xx")
    with pytest.raises(languages.LanguageInUse):
        languages.remove("xx")
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM corpora WHERE id=?", (cid,)).fetchone()[0] == 1


def test_registry_mapping_is_live(client):
    assert "xx" not in nlp.SUPPORTED
    languages.add("xx", "Name", None, "")
    try:
        assert nlp.SUPPORTED["xx"] == "Name"
        assert "xx" in list(nlp.SUPPORTED)
    finally:
        languages.remove("xx")
    assert "xx" not in nlp.SUPPORTED


def test_migration_v14_seeds_on_existing_database(tmp_path):
    conn = sqlite3.connect(tmp_path / "a.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._V1)
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('Client X', 'es')")
    conn.commit()
    db.migrate(conn)
    rows = conn.execute("SELECT code, name, model_size, tesseract FROM languages ORDER BY added, code").fetchall()
    assert [tuple(r) for r in rows] == [("es", "Spanish", None, "spa"), ("it", "Italian", None, "ita")]


def test_migration_v14_seeds_when_only_terms_exist(tmp_path):
    conn = sqlite3.connect(tmp_path / "t.db")
    cql.register(conn)
    for version, sql in db.MIGRATIONS:
        if version < 14:
            conn.executescript(sql)
    conn.execute("PRAGMA user_version = 13")
    conn.execute("INSERT INTO terms (src_lang, tgt_lang, src_term) VALUES ('es', 'it', 'casa')")
    conn.commit()
    db.migrate(conn)
    assert [r[0] for r in conn.execute("SELECT code FROM languages ORDER BY code")] == ["es", "it"]


def test_fresh_install_sets_up_no_language(tmp_path):
    conn = sqlite3.connect(tmp_path / "fresh.db")
    db.migrate(conn)
    assert conn.execute("SELECT COUNT(*) FROM languages").fetchone()[0] == 0


def test_registry_lookups_do_not_open_a_connection_each(client, monkeypatch):
    assert "es" in nlp.SUPPORTED                    # warms the cache
    opened = []
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda *a, **k: opened.append(1) or real(*a, **k))
    for _ in range(200):
        assert "it" in nlp.SUPPORTED and nlp.SUPPORTED["es"] == "Spanish"
    assert opened == []


def test_registry_cache_follows_changes(client):
    assert "xx" not in nlp.SUPPORTED
    languages.add("xx", "Testish", None, "")
    assert nlp.SUPPORTED["xx"] == "Testish"
    languages.update("xx", name="Renamed")
    assert nlp.SUPPORTED["xx"] == "Renamed"
    languages.remove("xx")
    assert "xx" not in nlp.SUPPORTED
