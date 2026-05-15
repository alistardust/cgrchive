"""SQLite database layer for the CGRchive pipeline."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

_SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS snapshots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    wayback_url      TEXT NOT NULL UNIQUE,
    original_url     TEXT NOT NULL,
    crawl_timestamp  TEXT NOT NULL,
    platform_hint    TEXT
);

CREATE TABLE IF NOT EXISTS subforums (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    canonical_id        INTEGER NOT NULL UNIQUE,
    parent_canonical_id INTEGER,
    parent_name         TEXT,
    notes               TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS threads (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id INTEGER NOT NULL,
    subforum_id  INTEGER REFERENCES subforums(id),
    title        TEXT NOT NULL,
    first_seen   TEXT,
    last_seen    TEXT
);

CREATE TABLE IF NOT EXISTS posts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id    INTEGER REFERENCES threads(id),
    user_id      INTEGER REFERENCES users(id),
    body_html    TEXT,
    body_text    TEXT,
    posted_at    TEXT,
    snapshot_id  INTEGER REFERENCES snapshots(id),
    is_duplicate INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attachments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id      INTEGER REFERENCES posts(id),
    original_url TEXT,
    local_path   TEXT,
    mime_type    TEXT
);

CREATE TABLE IF NOT EXISTS url_aliases (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_url             TEXT NOT NULL UNIQUE,
    canonical_thread_id INTEGER REFERENCES threads(id),
    reason              TEXT
);
"""


def create_schema(conn: sqlite3.Connection) -> None:
    """Apply the CGR schema to an open connection."""
    conn.executescript(_SCHEMA_SQL)
    conn.commit()


@contextmanager
def get_connection(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    """Yield a configured SQLite connection; commit on clean exit, rollback on error."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def insert_user(conn: sqlite3.Connection, username: str) -> int:
    conn.execute("INSERT OR IGNORE INTO users (username) VALUES (?)", (username,))
    return conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()["id"]


def insert_subforum(conn: sqlite3.Connection, name: str, canonical_id: int,
                    notes: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO subforums (name, canonical_id, notes) VALUES (?, ?, ?)",
        (name, canonical_id, notes),
    )
    return cur.lastrowid


def get_or_create_subforum(conn: sqlite3.Connection, name: str, canonical_id: int,
                            parent_canonical_id: int | None = None,
                            parent_name: str | None = None) -> int:
    """Return the subforums.id for (name, canonical_id), inserting if not present.

    If parent_canonical_id is supplied and the row was previously inserted without
    parent info, the parent fields are updated in-place.
    """
    conn.execute(
        "INSERT OR IGNORE INTO subforums (name, canonical_id, parent_canonical_id, parent_name)"
        " VALUES (?, ?, ?, ?)",
        (name, canonical_id, parent_canonical_id, parent_name),
    )
    if parent_canonical_id is not None:
        conn.execute(
            "UPDATE subforums SET parent_canonical_id=?, parent_name=?"
            " WHERE canonical_id=? AND parent_canonical_id IS NULL",
            (parent_canonical_id, parent_name, canonical_id),
        )
    return conn.execute(
        "SELECT id FROM subforums WHERE canonical_id=?", (canonical_id,)
    ).fetchone()["id"]


def insert_thread(conn: sqlite3.Connection, canonical_id: int, title: str,
                  subforum_id: int | None = None, first_seen: str | None = None,
                  last_seen: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO threads (canonical_id, title, subforum_id, first_seen, last_seen) VALUES (?,?,?,?,?)",
        (canonical_id, title, subforum_id, first_seen, last_seen),
    )
    return cur.lastrowid


def insert_snapshot(conn: sqlite3.Connection, wayback_url: str, original_url: str,
                    crawl_timestamp: str, platform_hint: str | None = None) -> int:
    conn.execute(
        "INSERT OR IGNORE INTO snapshots (wayback_url, original_url, crawl_timestamp, platform_hint) VALUES (?,?,?,?)",
        (wayback_url, original_url, crawl_timestamp, platform_hint),
    )
    return conn.execute("SELECT id FROM snapshots WHERE wayback_url=?", (wayback_url,)).fetchone()["id"]


def insert_post(conn: sqlite3.Connection, thread_id: int, user_id: int,
                body_html: str, body_text: str, posted_at: str | None = None,
                snapshot_id: int | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO posts (thread_id, user_id, body_html, body_text, posted_at, snapshot_id) VALUES (?,?,?,?,?,?)",
        (thread_id, user_id, body_html, body_text, posted_at, snapshot_id),
    )
    return cur.lastrowid
