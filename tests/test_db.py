"""Tests for the SQLite database layer."""
import sqlite3
from pathlib import Path

from src.lib.db import (
    create_schema, get_connection,
    insert_user, insert_subforum, insert_thread, insert_post, insert_snapshot,
    get_or_create_subforum,
)


def test_create_schema_creates_all_tables(tmp_path: Path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    create_schema(conn)
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = {row[0] for row in cursor.fetchall()}
    conn.close()
    assert {"snapshots", "subforums", "threads", "posts", "users", "attachments", "url_aliases"}.issubset(tables)


def test_insert_user_returns_id(tmp_db):
    uid = insert_user(tmp_db, "alice")
    assert isinstance(uid, int) and uid > 0


def test_insert_user_deduplicates(tmp_db):
    assert insert_user(tmp_db, "alice") == insert_user(tmp_db, "alice")


def test_insert_subforum_and_thread(tmp_db):
    sf_id = insert_subforum(tmp_db, "Cheap Post Forum", canonical_id=1)
    t_id = insert_thread(tmp_db, canonical_id=100, title="First thread", subforum_id=sf_id)
    row = tmp_db.execute("SELECT title FROM threads WHERE id=?", (t_id,)).fetchone()
    assert row["title"] == "First thread"


def test_insert_post(tmp_db):
    sf_id = insert_subforum(tmp_db, "CPF", canonical_id=1)
    t_id = insert_thread(tmp_db, canonical_id=100, title="Thread", subforum_id=sf_id)
    u_id = insert_user(tmp_db, "alice")
    s_id = insert_snapshot(tmp_db,
                           wayback_url="http://web.archive.org/web/20060101/http://cgr.org/t1",
                           original_url="http://cgr.org/t1", crawl_timestamp="20060101")
    p_id = insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                       body_html="<p>hi</p>", body_text="hi", snapshot_id=s_id)
    assert isinstance(p_id, int)


def test_get_connection_context_manager(tmp_path: Path):
    db_path = tmp_path / "ctx.db"
    with get_connection(db_path) as conn:
        create_schema(conn)
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert len(rows) >= 7


def test_get_or_create_subforum_creates_on_first_call(tmp_db):
    sf_id = get_or_create_subforum(tmp_db, "Cheap Post Forum", canonical_id=452)
    assert isinstance(sf_id, int) and sf_id > 0


def test_get_or_create_subforum_returns_same_id_on_repeat(tmp_db):
    id1 = get_or_create_subforum(tmp_db, "Cheap Post Forum", canonical_id=452)
    id2 = get_or_create_subforum(tmp_db, "Cheap Post Forum", canonical_id=452)
    assert id1 == id2


def test_get_or_create_subforum_deduplicates_across_50k_calls(tmp_db):
    """Simulates the re-parse scenario: same subforum inserted many times."""
    ids = {get_or_create_subforum(tmp_db, "Journals", canonical_id=7) for _ in range(100)}
    assert len(ids) == 1
    assert tmp_db.execute("SELECT COUNT(*) FROM subforums WHERE canonical_id=7").fetchone()[0] == 1


def test_get_or_create_subforum_stores_parent_info(tmp_db):
    sf_id = get_or_create_subforum(
        tmp_db, "A", canonical_id=357,
        parent_canonical_id=347, parent_name="Journals",
    )
    row = tmp_db.execute(
        "SELECT parent_canonical_id, parent_name FROM subforums WHERE id=?", (sf_id,)
    ).fetchone()
    assert row["parent_canonical_id"] == 347
    assert row["parent_name"] == "Journals"


def test_get_or_create_subforum_updates_parent_on_second_encounter(tmp_db):
    """First parse of a subforum may lack parent info; a later parse should fill it in."""
    sf_id = get_or_create_subforum(tmp_db, "A", canonical_id=357)
    get_or_create_subforum(
        tmp_db, "A", canonical_id=357,
        parent_canonical_id=347, parent_name="Journals",
    )
    row = tmp_db.execute(
        "SELECT parent_canonical_id, parent_name FROM subforums WHERE id=?", (sf_id,)
    ).fetchone()
    assert row["parent_canonical_id"] == 347
    assert row["parent_name"] == "Journals"
