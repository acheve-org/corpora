"""The Trash: soft delete of projects, base corpora, documents and terms (T14).

Deleting sets `deleted_at`; every query in the application ignores such rows. A trashed row keeps all of its
data (tokens, segments, tags, its link to the aligned partner), so restoring it brings everything back. Rows
are removed for good by `delete_forever` / `empty`, or by `purge_expired` once they are older than the
retention period (setting `trash_days`, default 30; 0 keeps the Trash until it is emptied by hand).

A project goes to the Trash as one row: its two corpora, their documents and its terms are left as they are and
hidden by the "live" queries (`live_corpus`). Documents and terms trashed on their own before the project stay in
the Trash, are hidden with it, and are removed for good with it. A project's corpus is never trashed alone: the
`corpus` kind is for base corpora only.
"""
import sqlite3

KINDS = ("project", "corpus", "document", "term")
_TABLE = {"project": "projects", "corpus": "corpora", "document": "documents", "term": "terms"}
DEFAULT_DAYS = 30
MAX_DAYS = 3650
_NOW = "strftime('%Y-%m-%d %H:%M:%S','now')"
_TRASHED_PROJECTS = "SELECT id FROM projects WHERE deleted_at IS NOT NULL"
_SIDE_ALONE = "A project's side can't be removed on its own"


def live_corpus(alias: str = "c") -> str:
    """SQL condition: the corpus `alias` is not in the Trash, nor is its project."""
    return f"{alias}.deleted_at IS NULL AND IFNULL({alias}.project_id, 0) NOT IN ({_TRASHED_PROJECTS})"


def live_term_ids(conn, ids: list[int]) -> list[int]:
    """Those of `ids` that are entries neither in the Trash nor of a project in the Trash."""
    if not ids:
        return []
    return [r[0] for r in conn.execute(
        f"""SELECT id FROM terms WHERE id IN ({",".join("?" * len(ids))}) AND deleted_at IS NULL
            AND IFNULL(project_id, 0) NOT IN ({_TRASHED_PROJECTS})""", ids)]


class TrashError(ValueError):
    """A request the Trash cannot honour (status is the HTTP code to answer with)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- retention
def retention_days(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM settings WHERE key='trash_days'").fetchone()
    try:
        return max(0, min(MAX_DAYS, int(row["value"]))) if row else DEFAULT_DAYS
    except (TypeError, ValueError):
        return DEFAULT_DAYS


def set_retention_days(conn: sqlite3.Connection, days: int) -> int:
    if not 0 <= days <= MAX_DAYS:
        raise TrashError(f"Retention must be between 0 (keep until emptied) and {MAX_DAYS} days")
    conn.execute("INSERT INTO settings (key, value) VALUES ('trash_days', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(days),))
    return days


def purge_expired(conn: sqlite3.Connection) -> dict[str, int]:
    """Remove what has been in the Trash longer than the retention period."""
    days = retention_days(conn)
    out = {k: 0 for k in KINDS}
    if days <= 0:
        return out
    limit = f"datetime('now', '-{int(days)} days')"
    expired = f"deleted_at IS NOT NULL AND deleted_at <= {limit}"
    _delete_project_corpora(conn, f"SELECT id FROM projects WHERE {expired}")
    for kind in KINDS:     # projects, then corpora: what they hold goes with them
        out[kind] = conn.execute(f"DELETE FROM {_TABLE[kind]} WHERE {expired}").rowcount
    return out


def _delete_project_corpora(conn, projects_sql: str, params: list | tuple = ()) -> None:
    """corpora.project_id is ON DELETE SET NULL: a project's corpora must go before the project."""
    conn.execute(f"DELETE FROM corpora WHERE project_id IN ({projects_sql})", params)


# --------------------------------------------------------------------------- move to the Trash
def _mark(conn, kind: str, ids: list[int]) -> int:
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    return conn.execute(f"UPDATE {_TABLE[kind]} SET deleted_at={_NOW} WHERE deleted_at IS NULL AND id IN ({marks})",
                        ids).rowcount


def trash_project(conn, project_id: int) -> int:
    return _mark(conn, "project", [project_id])


def _refuse_sides(conn, ids: list[int]) -> None:
    marks = ",".join("?" * len(ids))
    if conn.execute(f"SELECT 1 FROM corpora WHERE role IS NOT NULL AND id IN ({marks})", ids).fetchone():
        raise TrashError(_SIDE_ALONE, 409)


def trash_corpus(conn, corpus_id: int) -> int:
    """Base corpora only. A base (reference) corpus gives up its place while in the Trash (only one per language is
    allowed, and a new one may be wanted); restoring it takes the place back if it is still free."""
    _refuse_sides(conn, [corpus_id])
    conn.execute("UPDATE corpora SET was_reference=is_reference, is_reference=0 WHERE id=? AND deleted_at IS NULL",
                 (corpus_id,))
    return _mark(conn, "corpus", [corpus_id])


def trash_documents(conn, ids: list[int]) -> int:
    return _mark(conn, "document", ids)


def trash_terms(conn, ids: list[int]) -> int:
    return _mark(conn, "term", ids)


# --------------------------------------------------------------------------- the listing
def listing(conn: sqlite3.Connection) -> dict:
    projects = conn.execute(
        """SELECT p.id, p.name, p.src_lang, p.tgt_lang, p.deleted_at,
                  (SELECT COUNT(*) FROM documents d JOIN corpora c ON c.id=d.corpus_id
                   WHERE c.project_id=p.id AND d.deleted_at IS NULL AND c.deleted_at IS NULL) AS docs,
                  (SELECT COUNT(*) FROM terms t WHERE t.project_id=p.id AND t.deleted_at IS NULL) AS terms
           FROM projects p WHERE p.deleted_at IS NOT NULL ORDER BY p.deleted_at DESC, p.id DESC""").fetchall()
    corpora = conn.execute(
        """SELECT c.id, c.name, c.lang, c.was_reference AS is_reference, c.deleted_at, COUNT(d.id) AS docs,
                  COALESCE(SUM(d.n_tokens), 0) AS tokens
           FROM corpora c LEFT JOIN documents d ON d.corpus_id=c.id AND d.deleted_at IS NULL
           WHERE c.deleted_at IS NOT NULL AND c.role IS NULL GROUP BY c.id ORDER BY c.deleted_at DESC, c.id DESC"""
    ).fetchall()
    # documents of a trashed corpus or project are not listed apart: they come back with it
    docs = conn.execute(
        f"""SELECT d.id, d.title, d.source, d.n_tokens, d.deleted_at, d.corpus_id, c.name AS corpus,
                   (d.pair_doc_id IS NOT NULL) AS aligned, p.title AS partner
            FROM documents d JOIN corpora c ON c.id=d.corpus_id LEFT JOIN documents p ON p.id=d.pair_doc_id
            WHERE d.deleted_at IS NOT NULL AND {live_corpus("c")}
            ORDER BY d.deleted_at DESC, d.id DESC""").fetchall()
    terms = conn.execute(
        """SELECT t.id, t.src_term, t.tgt_term, t.src_lang, t.tgt_lang, t.status, t.deleted_at, p.name AS project
           FROM terms t JOIN projects p ON p.id=t.project_id WHERE t.deleted_at IS NOT NULL AND p.deleted_at IS NULL
           ORDER BY t.deleted_at DESC, t.id DESC""").fetchall()
    days = retention_days(conn)
    return {"retention_days": days, "projects": [dict(r) for r in projects], "corpora": [dict(r) for r in corpora],
            "documents": [dict(r) for r in docs], "terms": [dict(r) for r in terms]}


# --------------------------------------------------------------------------- restore and remove for good
def restore(conn: sqlite3.Connection, kind: str, ids: list[int]) -> int:
    if kind not in KINDS:
        raise TrashError(f"kind must be one of {', '.join(KINDS)}")
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    if kind == "corpus":
        _refuse_sides(conn, ids)
    if kind in ("document", "term"):
        owner = ("documents x JOIN corpora c ON c.id=x.corpus_id JOIN projects p ON p.id=c.project_id"
                 if kind == "document" else "terms x JOIN projects p ON p.id=x.project_id")
        blocked = conn.execute(f"""SELECT DISTINCT p.name FROM {owner}
                                   WHERE x.id IN ({marks}) AND x.deleted_at IS NOT NULL AND p.deleted_at IS NOT NULL""",
                               ids).fetchall()
        if blocked:
            raise TrashError("Restore the project first: " + ", ".join(r["name"] for r in blocked), 409)
    if kind == "document":
        blocked = conn.execute(
            f"""SELECT DISTINCT c.name FROM documents d JOIN corpora c ON c.id=d.corpus_id
                WHERE d.id IN ({marks}) AND d.deleted_at IS NOT NULL AND c.deleted_at IS NOT NULL""", ids).fetchall()
        if blocked:
            raise TrashError("Restore the corpus first: " + ", ".join(r["name"] for r in blocked), 409)
    n = conn.execute(f"UPDATE {_TABLE[kind]} SET deleted_at=NULL WHERE deleted_at IS NOT NULL AND id IN ({marks})",
                     ids).rowcount
    if kind == "corpus":
        for cid in ids:
            row = conn.execute("SELECT lang FROM corpora WHERE id=? AND was_reference=1 AND is_reference=0",
                               (cid,)).fetchone()
            if row and not conn.execute("SELECT 1 FROM corpora WHERE lang=? AND is_reference=1",
                                        (row["lang"],)).fetchone():
                conn.execute("UPDATE corpora SET is_reference=1, project_id=NULL WHERE id=?", (cid,))
            conn.execute("UPDATE corpora SET was_reference=0 WHERE id=?", (cid,))
    return n


def delete_forever(conn: sqlite3.Connection, kind: str, ids: list[int]) -> int:
    """Remove trashed rows for good (only rows already in the Trash can be removed this way)."""
    if kind not in KINDS:
        raise TrashError(f"kind must be one of {', '.join(KINDS)}")
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    if kind == "corpus":
        _refuse_sides(conn, ids)
    if kind == "project":
        _delete_project_corpora(conn, f"{_TRASHED_PROJECTS} AND id IN ({marks})", ids)
    return conn.execute(f"DELETE FROM {_TABLE[kind]} WHERE deleted_at IS NOT NULL AND id IN ({marks})", ids).rowcount


def empty(conn: sqlite3.Connection) -> dict[str, int]:
    _delete_project_corpora(conn, _TRASHED_PROJECTS)
    return {kind: conn.execute(f"DELETE FROM {_TABLE[kind]} WHERE deleted_at IS NOT NULL").rowcount
            for kind in KINDS}


def corpora_removed_with(conn: sqlite3.Connection, kind: str | None, ids: list[int] | tuple = ()) -> list[int]:
    """Ids of the corpora that removing these trashed items for good takes with it (kind None = the whole Trash)."""
    if kind is None:
        sql, params = f"deleted_at IS NOT NULL OR project_id IN ({_TRASHED_PROJECTS})", []
    elif kind in ("project", "corpus") and ids:
        marks = ",".join("?" * len(ids))
        sql = (f"project_id IN ({_TRASHED_PROJECTS} AND id IN ({marks}))" if kind == "project"
               else f"deleted_at IS NOT NULL AND id IN ({marks})")
        params = list(ids)
    else:
        return []
    return [r[0] for r in conn.execute(f"SELECT id FROM corpora WHERE {sql}", params)]
