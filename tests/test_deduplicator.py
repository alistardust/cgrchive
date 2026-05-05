"""Tests for the deduplicator phase."""
from pathlib import Path

from src.lib.db import create_schema, get_connection, insert_user, insert_subforum, insert_thread, insert_post, insert_snapshot
from src.deduplicator import deduplicate


def _setup_duplicate_posts(conn):
    """Insert two identical posts and one unique post."""
    sf_id = insert_subforum(conn, "CPF", canonical_id=1)
    t_id = insert_thread(conn, canonical_id=100, title="Dup Thread", subforum_id=sf_id)
    u_id = insert_user(conn, "alice")
    s1 = insert_snapshot(conn, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=1",
                          original_url="http://cgr.org/t?t=1", crawl_timestamp="20060101")
    s2 = insert_snapshot(conn, wayback_url="http://wb/web/20060201/http://cgr.org/t?t=1",
                          original_url="http://cgr.org/t?t=1", crawl_timestamp="20060201")
    p1 = insert_post(conn, thread_id=t_id, user_id=u_id,
                     body_html="<p>hello</p>", body_text="hello", snapshot_id=s1)
    p2 = insert_post(conn, thread_id=t_id, user_id=u_id,
                     body_html="<p>hello</p>", body_text="hello", snapshot_id=s2)
    p3 = insert_post(conn, thread_id=t_id, user_id=u_id,
                     body_html="<p>different</p>", body_text="different", snapshot_id=s1)
    return p1, p2, p3


def test_marks_duplicate_posts(tmp_db, tmp_path: Path):
    p1, p2, p3 = _setup_duplicate_posts(tmp_db)
    deduplicate(conn=tmp_db, decision_log_path=tmp_path / "dedup.log")
    rows = {r["id"]: r["is_duplicate"] for r in tmp_db.execute("SELECT id, is_duplicate FROM posts").fetchall()}
    # Exactly one of p1/p2 should be marked duplicate
    assert rows[p1] + rows[p2] == 1
    # Unique post never marked
    assert rows[p3] == 0


def test_whitespace_normalization_catches_duplicates(tmp_db, tmp_path: Path):
    sf_id = insert_subforum(tmp_db, "Theology", canonical_id=2)
    t_id = insert_thread(tmp_db, canonical_id=200, title="Whitespace Thread", subforum_id=sf_id)
    u_id = insert_user(tmp_db, "bob")
    s1 = insert_snapshot(tmp_db, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=2",
                          original_url="http://cgr.org/t?t=2", crawl_timestamp="20060101")
    s2 = insert_snapshot(tmp_db, wayback_url="http://wb/web/20060201/http://cgr.org/t?t=2",
                          original_url="http://cgr.org/t?t=2", crawl_timestamp="20060201")
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>same</p>", body_text="same  content  here", snapshot_id=s1)
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>same</p>", body_text="same content here", snapshot_id=s2)
    deduplicate(conn=tmp_db, decision_log_path=tmp_path / "dedup.log")
    dupes = tmp_db.execute("SELECT COUNT(*) FROM posts WHERE is_duplicate=1").fetchone()[0]
    assert dupes == 1


def test_genuinely_different_posts_not_marked(tmp_db, tmp_path: Path):
    sf_id = insert_subforum(tmp_db, "Prayer", canonical_id=3)
    t_id = insert_thread(tmp_db, canonical_id=300, title="Different Thread", subforum_id=sf_id)
    u_id = insert_user(tmp_db, "carol")
    s1 = insert_snapshot(tmp_db, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=3",
                          original_url="http://cgr.org/t?t=3", crawl_timestamp="20060101")
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>pre-hack</p>", body_text="pre-hack content", snapshot_id=s1)
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>post-hack</p>", body_text="post-hack content different", snapshot_id=s1)
    deduplicate(conn=tmp_db, decision_log_path=tmp_path / "dedup.log")
    dupes = tmp_db.execute("SELECT COUNT(*) FROM posts WHERE is_duplicate=1").fetchone()[0]
    assert dupes == 0


def test_decision_log_written(tmp_db, tmp_path: Path):
    _setup_duplicate_posts(tmp_db)
    log_path = tmp_path / "dedup.log"
    deduplicate(conn=tmp_db, decision_log_path=log_path)
    assert log_path.exists()
    assert len(log_path.read_text()) > 0
