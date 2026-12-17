import sqlite3

import pytest

from corpora import cql, db


def columns(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def stop_at(monkeypatch, version):
    """Make db.migrate stop at `version`, to test an older step on data a later step (v17) clears."""
    monkeypatch.setattr(db, "MIGRATIONS", [m for m in db.MIGRATIONS if m[0] <= version])
    monkeypatch.setattr(db, "SCHEMA_VERSION", version)


def raw(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def test_fresh_database_reaches_latest_version(tmp_path):
    conn = raw(tmp_path / "a.db")
    assert db.migrate(conn) == db.SCHEMA_VERSION == db.schema_version(conn)
    assert "lang_check" in columns(conn, "documents")
    assert db.migrate(conn) == db.SCHEMA_VERSION            # idempotent


def test_unversioned_mvp_database_is_upgraded_and_backed_up(tmp_path, monkeypatch):
    stop_at(monkeypatch, 16)                                 # v17 drops working corpora
    path = tmp_path / "old.db"
    old = raw(path)
    old.executescript(db._V1)                                # what the unversioned MVP created: user_version 0
    old.execute("INSERT INTO corpora (name, lang) VALUES ('Client X', 'es')")
    old.execute("INSERT INTO documents (corpus_id,title,text,text_hash,n_tokens) VALUES (1,'d','hola mundo','h',2)")
    old.commit()
    assert db.schema_version(old) == 0

    backup = tmp_path / "old.db.bak"
    assert db.migrate(old, backup_path=str(backup)) == db.SCHEMA_VERSION

    assert old.execute("SELECT name FROM corpora").fetchone()[0] == "Client X"       # data kept
    doc = old.execute("SELECT title, lang_check FROM documents").fetchone()
    assert (doc["title"], doc["lang_check"]) == ("d", "")                             # new column defaulted
    saved = raw(backup)                                                               # backup = pre-migration state
    assert db.schema_version(saved) == 0 and "lang_check" not in columns(saved, "documents")
    assert saved.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1


def test_no_backup_for_an_empty_new_database(tmp_path):
    conn = raw(tmp_path / "n.db")
    backup = tmp_path / "n.db.bak"
    db.migrate(conn, backup_path=str(backup))
    assert not backup.exists()


def test_database_from_a_newer_version_is_refused(tmp_path):
    conn = raw(tmp_path / "f.db")
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="newer"):
        db.migrate(conn)


def test_failed_migration_rolls_back_completely(tmp_path, monkeypatch):
    conn = raw(tmp_path / "x.db")
    db.migrate(conn)
    bad = "CREATE TABLE half_done (id INTEGER); ALTER TABLE no_such_table ADD COLUMN x TEXT;"
    monkeypatch.setattr(db, "MIGRATIONS", db.MIGRATIONS + [(db.SCHEMA_VERSION + 1, bad)])
    monkeypatch.setattr(db, "SCHEMA_VERSION", db.SCHEMA_VERSION + 1)
    with pytest.raises(sqlite3.Error):
        db.migrate(conn)
    assert db.schema_version(conn) == db.SCHEMA_VERSION - 1                          # version not bumped
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='half_done'").fetchone() is None


def at_version(path, target):
    conn = raw(path)
    cql.register(conn)
    for version, sql in db.MIGRATIONS:
        if version <= target:
            conn.executescript(sql)
    conn.execute(f"PRAGMA user_version = {target}")
    conn.commit()
    return conn


def v14(path):
    return at_version(path, 14)


def general_ids(conn):
    return [r[0] for r in conn.execute("SELECT id FROM projects WHERE name = 'General' COLLATE NOCASE")]


def test_v15_moves_projectless_corpora_into_general(tmp_path, monkeypatch):
    stop_at(monkeypatch, 15)
    conn = v14(tmp_path / "a.db")
    conn.execute("INSERT INTO corpora (id, name, lang) VALUES (1, 'work', 'es')")
    conn.execute("INSERT INTO corpora (id, name, lang, is_reference) VALUES (2, 'base', 'es', 1)")
    conn.execute("INSERT INTO corpora (id, name, lang, deleted_at) VALUES (3, 'trashed', 'it', '2026-01-01 00:00:00')")
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    (gid,) = general_ids(conn)

    def pid(table, row_id):
        return conn.execute(f"SELECT project_id FROM {table} WHERE id = ?", (row_id,)).fetchone()[0]

    assert pid("corpora", 1) == gid and pid("corpora", 3) == gid
    assert pid("corpora", 2) is None


def test_v15_reuses_an_existing_general_project_case_insensitively(tmp_path, monkeypatch):
    stop_at(monkeypatch, 15)
    conn = v14(tmp_path / "b.db")
    conn.execute("INSERT INTO projects (id, name) VALUES (7, 'general')")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('work', 'es')")
    conn.commit()
    db.migrate(conn)
    assert conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 1
    assert conn.execute("SELECT project_id FROM corpora").fetchone()[0] == 7


def test_v15_creates_nothing_when_nothing_is_unassigned(tmp_path, monkeypatch):
    stop_at(monkeypatch, 15)
    conn = v14(tmp_path / "c.db")
    conn.execute("INSERT INTO projects (id, name) VALUES (1, 'Acme')")
    conn.execute("INSERT INTO corpora (name, lang, project_id) VALUES ('work', 'es', 1)")
    conn.commit()
    db.migrate(conn)
    assert general_ids(conn) == []
    fresh = raw(tmp_path / "d.db")
    db.migrate(fresh)
    assert general_ids(fresh) == []


def test_v15_is_idempotent(tmp_path, monkeypatch):
    stop_at(monkeypatch, 15)
    conn = v14(tmp_path / "e.db")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('work', 'es')")
    conn.commit()
    db.migrate(conn)
    db.migrate(conn)
    assert len(general_ids(conn)) == 1


def test_v15_leaves_the_general_termbase_alone_and_creates_no_general_for_it(tmp_path, monkeypatch):
    stop_at(monkeypatch, 15)
    conn = v14(tmp_path / "f.db")
    conn.execute("INSERT INTO terms (src_lang, tgt_lang, src_term) VALUES ('es', 'it', 'casa')")
    conn.execute("INSERT INTO term_rejections (lang, term) VALUES ('es', 'foo')")
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    assert general_ids(conn) == []
    assert conn.execute("SELECT project_id FROM terms").fetchone()[0] is None
    assert conn.execute("SELECT project_id FROM term_rejections").fetchone()[0] is None


def test_v15_keeps_null_terms_null_even_when_general_is_created_for_corpora(tmp_path, monkeypatch):
    stop_at(monkeypatch, 15)
    conn = v14(tmp_path / "g.db")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('work', 'es')")
    conn.execute("INSERT INTO terms (src_lang, tgt_lang, src_term) VALUES ('es', 'it', 'casa')")
    conn.execute("INSERT INTO term_rejections (lang, term) VALUES ('es', 'foo')")
    conn.commit()
    db.migrate(conn)
    assert len(general_ids(conn)) == 1
    assert conn.execute("SELECT project_id FROM terms").fetchone()[0] is None
    assert conn.execute("SELECT project_id FROM term_rejections").fetchone()[0] is None


def test_v16_adds_line_hashes_and_backfills_host_for_url_documents(tmp_path, monkeypatch):
    stop_at(monkeypatch, 16)
    conn = at_version(tmp_path / "h.db", 15)
    conn.execute("INSERT INTO corpora (id, name, lang) VALUES (1, 'work', 'es')")
    rows = [("https://WWW.Example.com/a/b", "url"), ("http://example.org", "url"), ("report.pdf", "file"),
            ("https://Ex.com:8080/a", "url"), ("http://localhost:3000", "url")]
    for i, (source, kind) in enumerate(rows):
        conn.execute("INSERT INTO documents (corpus_id,title,text,text_hash,n_tokens,source,kind) "
                     "VALUES (1,'d',?,?,2,?,?)", (f"text {i}", f"h{i}", source, kind))
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    hosts = [r[0] for r in conn.execute("SELECT host FROM documents ORDER BY id")]
    assert hosts == ["www.example.com", "example.org", "", "ex.com", "localhost"]
    assert {"line_hashes", "host"} <= columns(conn, "documents")
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE line_hashes IS NOT NULL").fetchone()[0] == 0
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_docs_host'").fetchone()


def test_v17_clears_working_data_and_keeps_base_corpora(tmp_path, monkeypatch):
    stop_at(monkeypatch, 17)
    conn = at_version(tmp_path / "i.db", 16)
    conn.execute("INSERT INTO languages (code, name) VALUES ('es', 'Spanish'), ('it', 'Italian')")
    conn.execute("INSERT INTO projects (id, name) VALUES (1, 'Acme')")
    conn.execute("INSERT INTO corpora (id, name, lang, project_id) VALUES (1, 'work', 'es', 1)")
    conn.execute("INSERT INTO corpora (id, name, lang, project_id, deleted_at) VALUES (2, 'gone', 'it', 1, 'x')")
    conn.execute("INSERT INTO corpora (id, name, lang, is_reference) VALUES (3, 'base', 'es', 1)")
    for cid in (1, 3):
        conn.execute("INSERT INTO documents (corpus_id,title,text,text_hash) VALUES (?,'d','t','h')", (cid,))
    conn.execute("INSERT INTO job_reports (corpus_id, title, payload) VALUES (1, 'r', '{}')")
    conn.execute("INSERT INTO terms (project_id, src_lang, tgt_lang, src_term) VALUES (1, 'es', 'it', 'casa')")
    conn.execute("INSERT INTO terms (src_lang, tgt_lang, src_term) VALUES ('es', 'it', 'perro')")
    conn.execute("INSERT INTO term_rejections (project_id, lang, term) VALUES (1, 'es', 'foo')")
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION == 17 == db.schema_version(conn)

    count = lambda table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: E731
    assert [tuple(r) for r in conn.execute("SELECT id, role FROM corpora")] == [(3, None)]
    assert count("documents") == 1 and count("job_reports") == 0
    assert (count("projects"), count("terms"), count("term_rejections")) == (0, 0, 0)
    assert count("languages") == 2
    assert {"src_lang", "tgt_lang", "deleted_at"} <= columns(conn, "projects")
    with pytest.raises(sqlite3.IntegrityError, match="a term needs a project"):
        conn.execute("INSERT INTO terms (project_id, src_lang, tgt_lang, src_term) VALUES (NULL, 'es', 'it', 'x')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO term_rejections (project_id, lang, term) VALUES (NULL, 'es', 'x')")


def test_v17_allows_one_source_and_one_target_per_project(tmp_path):
    conn = raw(tmp_path / "j.db")
    db.migrate(conn)
    conn.execute("INSERT INTO projects (id, name, src_lang, tgt_lang) VALUES (1, 'Acme', 'es', 'it')")
    conn.execute("INSERT INTO corpora (name, lang, project_id, role) VALUES ('s', 'es', 1, 'source')")
    conn.execute("INSERT INTO corpora (name, lang, project_id, role) VALUES ('t', 'it', 1, 'target')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO corpora (name, lang, project_id, role) VALUES ('s2', 'es', 1, 'source')")
    conn.execute("INSERT INTO terms (project_id, src_lang, tgt_lang, src_term) VALUES (1, 'es', 'it', 'casa')")
    with pytest.raises(sqlite3.IntegrityError, match="a term needs a project"):
        conn.execute("UPDATE terms SET project_id = NULL")


def test_v18_adds_target_context_and_evidence(tmp_path):
    conn = at_version(tmp_path / "k.db", 17)
    conn.execute("INSERT INTO projects (id, name, src_lang, tgt_lang) VALUES (1, 'Acme', 'es', 'it')")
    conn.execute("INSERT INTO terms (project_id, src_lang, tgt_lang, src_term) VALUES (1, 'es', 'it', 'casa')")
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    assert {"tgt_context", "evidence"} <= columns(conn, "terms")
    assert tuple(conn.execute("SELECT tgt_context, evidence FROM terms").fetchone()) == ("", "")


def test_v19_adds_prev_text(tmp_path):
    conn = at_version(tmp_path / "e.db", 18)
    assert db.migrate(conn) == db.SCHEMA_VERSION >= 19
    assert "prev_text" in columns(conn, "documents")


def test_v20_adds_lemma_fixes(tmp_path):
    conn = at_version(tmp_path / "f.db", 19)
    assert db.migrate(conn) == db.SCHEMA_VERSION >= 20
    assert columns(conn, "lemma_fixes") == {"lang", "form", "upos", "lemma", "added"}


def test_v21_deletes_job_reports_and_keeps_validations(tmp_path):
    conn = at_version(tmp_path / "g.db", 20)
    conn.execute("INSERT INTO projects (id, name, src_lang, tgt_lang) VALUES (1, 'Acme', 'es', 'it')")
    conn.execute("INSERT INTO corpora (id, name, lang, project_id) VALUES (1, 'Acme ES', 'es', 1)")
    for title, params in (("old job", "{}"), ("job", '{"kind": "job"}'), ("check", '{"kind": "validation"}')):
        conn.execute("INSERT INTO job_reports (corpus_id, title, params, payload) VALUES (1, ?, ?, '{}')",
                     (title, params))
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION >= 21
    assert [r[0] for r in conn.execute("SELECT title FROM job_reports")] == ["check"]


def test_v3_database_upgrades_and_old_tags_become_filterable(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "MIGRATIONS", [m for m in db.MIGRATIONS if m[0] <= 16])   # v17 drops working corpora
    monkeypatch.setattr(db, "SCHEMA_VERSION", 16)
    conn = sqlite3.connect(tmp_path / "v3.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._V1 + db._V2 + db._V3 + "PRAGMA user_version = 3;")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('Client', 'es')")
    ins = "INSERT INTO documents (corpus_id,title,text,text_hash,tags) VALUES (1,?,'t',?,?)"
    conn.execute(ins, ("d", "h", " Contrato, Cliente X ,,contrato"))
    conn.execute(ins, ("e", "h2", ""))
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    tags = [tuple(r) for r in conn.execute("SELECT doc_id, tag FROM doc_tags ORDER BY tag")]
    assert tags == [(1, "cliente x"), (1, "contrato")]
    general = conn.execute("SELECT id FROM projects WHERE name = 'General'").fetchone()[0]
    assert conn.execute("SELECT project_id FROM corpora").fetchone()[0] == general    # v15: project-less -> General
    assert conn.execute("SELECT text_type, doc_date, author FROM documents").fetchone()[:] == ("", "", "")


def test_v2_database_upgrades_to_v3_keeping_corpora(tmp_path, monkeypatch):
    stop_at(monkeypatch, 16)                                   # v17 clears working data
    conn = sqlite3.connect(tmp_path / "v2.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(db._V1 + db._V2 + "PRAGMA user_version = 2;")
    conn.execute("INSERT INTO corpora (name, lang) VALUES ('Client', 'es')")
    conn.commit()
    assert db.migrate(conn) == db.SCHEMA_VERSION
    assert conn.execute("SELECT name, is_reference FROM corpora").fetchone()[:] == ("Client", 0)
