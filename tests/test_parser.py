"""Tests for the parser phase."""
from pathlib import Path

from src.lib.db import create_schema, get_connection
from src.lib.manifest import Manifest, ManifestEntry
from src.parser import parse_all


def _write_early_html(path: Path) -> None:
    path.write_text("""<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Test Thread - CGR Forums</title>
</head><body>
<table><tr class="alt1">
  <td class="alt2"><div id="postmenu_555"><a href="member.php?u=1">testuser</a></div></td>
  <td class="alt1">
    <div id="post_message_555">Hello world post body</div>
    <div class="smallfont">01-01-2006, 12:00 PM</div>
  </td>
</tr></table>
</body></html>""")


def test_parse_all_inserts_posts(tmp_path: Path):
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=555",
                        timestamp="20060101", status="success", local_path=str(html_file)))
    m.save()

    db_path = tmp_path / "test.db"
    parse_all(manifest_path=manifest_path, db_path=db_path)

    with get_connection(db_path) as conn:
        posts = conn.execute("SELECT * FROM posts").fetchall()
        users = [r["username"] for r in conn.execute("SELECT * FROM users").fetchall()]
    assert len(posts) >= 1
    assert "testuser" in users


def test_parse_all_inserts_snapshot(tmp_path: Path):
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=555",
                        timestamp="20060101", status="success", local_path=str(html_file)))
    m.save()

    db_path = tmp_path / "test.db"
    parse_all(manifest_path=manifest_path, db_path=db_path)

    with get_connection(db_path) as conn:
        snaps = conn.execute("SELECT * FROM snapshots").fetchall()
    assert len(snaps) >= 1


def test_parse_all_logs_missing_file(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=404",
                        timestamp="20060101", status="success",
                        local_path=str(tmp_path / "nonexistent.html")))
    m.save()

    error_log = tmp_path / "parse_errors.log"
    parse_all(manifest_path=manifest_path, db_path=tmp_path / "test.db", error_log_path=error_log)

    assert error_log.exists()
    assert "nonexistent.html" in error_log.read_text()


def test_parse_all_skips_non_success(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://cgr.org/t?t=1", timestamp="20060101", status="pending"))
    m.add(ManifestEntry(url="http://cgr.org/t?t=2", timestamp="20060101", status="failed"))
    m.save()

    db_path = tmp_path / "test.db"
    parse_all(manifest_path=manifest_path, db_path=db_path)

    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 0


def test_parse_all_skips_zero_post_page(tmp_path: Path):
    """Pages with a title but no extractable posts (login walls) must be skipped."""
    html_file = tmp_path / "loginwall.html"
    html_file.write_text("""<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>CGR Community</title>
</head><body>
<form id="login"><input name="username"/><input name="password"/></form>
</body></html>""")

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=1",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    db_path = tmp_path / "test.db"
    counts = parse_all(manifest_path=manifest_path, db_path=db_path)

    assert counts["skipped"] == 1
    assert counts["processed"] == 0
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM threads").fetchone()[0] == 0


def test_parse_all_accepts_workers_param(tmp_path: Path):
    """parse_all() should accept a workers parameter without error."""
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=1",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    counts = parse_all(manifest_path=manifest_path, db_path=tmp_path / "test.db", workers=2)
    assert counts["processed"] == 1


def test_parse_all_skips_forumdisplay_url(tmp_path: Path):
    """Entries whose URL path contains 'forumdisplay' should be skipped without parsing."""
    html_file = tmp_path / "index.html"
    _write_early_html(html_file)  # file has real posts, but URL marks it as forumdisplay

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/forumdisplay.php?f=5",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    counts = parse_all(manifest_path=manifest_path, db_path=tmp_path / "test.db")
    assert counts["skipped"] == 1
    assert counts["processed"] == 0


def test_parse_all_parallel_matches_serial(tmp_path: Path):
    """parse_all with workers=2 should produce identical post counts as workers=1."""
    for i in range(1, 4):
        f = tmp_path / f"thread{i}.html"
        f.write_text(f"""<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Thread {i} - CGR Community</title>
</head><body>
<table>
  <tr><td><div id="postmenu_{i}00"><a href="member.php?u={i}">user{i}</a></div></td>
      <td><div id="post_message_{i}00">body for thread {i}</div></td></tr>
</table>
</body></html>""")

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    for i in range(1, 4):
        m.add(ManifestEntry(
            url=f"http://www.christianguitar.org/forums/showthread.php?t={i}",
            timestamp="20060101", status="success",
            local_path=str(tmp_path / f"thread{i}.html"),
        ))
    m.save()

    db_serial = tmp_path / "serial.db"
    counts_serial = parse_all(manifest_path=manifest_path, db_path=db_serial, workers=1)

    db_parallel = tmp_path / "parallel.db"
    counts_parallel = parse_all(manifest_path=manifest_path, db_path=db_parallel, workers=2)

    assert counts_serial["processed"] == counts_parallel["processed"] == 3

    with get_connection(db_serial) as s, get_connection(db_parallel) as p:
        assert (s.execute("SELECT COUNT(*) FROM posts").fetchone()[0] ==
                p.execute("SELECT COUNT(*) FROM posts").fetchone()[0])


def test_parse_all_incremental_skips_existing_urls(tmp_path: Path):
    """incremental=True should skip URLs already present in the snapshots table."""
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=555",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    db_path = tmp_path / "test.db"

    # First parse — inserts the thread
    counts1 = parse_all(manifest_path=manifest_path, db_path=db_path)
    assert counts1["processed"] == 1

    # Second parse with incremental=True — skips the already-parsed URL
    counts2 = parse_all(manifest_path=manifest_path, db_path=db_path, incremental=True)
    assert counts2["processed"] == 0
    assert counts2["skipped"] >= 1

    # DB should still have exactly 1 thread (not duplicated)
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM threads").fetchone()[0] == 1
