"""Tests for the generator phase."""
from pathlib import Path

from src.lib.db import create_schema, get_connection, insert_subforum, insert_thread, insert_post, insert_user, insert_snapshot
from src.generator import generate


def _populate_db(conn, db_path: Path):
    sf_id = insert_subforum(conn, "Cheap Post Forum", canonical_id=1)
    t_id = insert_thread(conn, canonical_id=100, title="Hello CGR", subforum_id=sf_id,
                         first_seen="20060101")
    u_id = insert_user(conn, "testuser")
    s_id = insert_snapshot(conn, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=1",
                            original_url="http://cgr.org/t?t=1", crawl_timestamp="20060101")
    insert_post(conn, thread_id=t_id, user_id=u_id,
                body_html="<p>Hello world</p>", body_text="Hello world", snapshot_id=s_id)


def test_generate_creates_index(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    assert (site_dir / "index.html").exists()


def test_generate_creates_subforum_index(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    assert (site_dir / "subforums" / "cheap-post-forum" / "index.html").exists()


def test_generate_creates_thread_page(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    thread_page = site_dir / "subforums" / "cheap-post-forum" / "threads" / "100.html"
    assert thread_page.exists()
    assert "Hello world" in thread_page.read_text()


def test_generate_creates_search_page(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    assert (site_dir / "search.html").exists()
