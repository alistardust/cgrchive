"""End-to-end integration test: full pipeline on a tiny synthetic dataset."""
from pathlib import Path

import pytest

from src.lib.db import create_schema, get_connection, insert_subforum, insert_thread, insert_post, insert_user, insert_snapshot
from src.lib.manifest import Manifest, ManifestEntry
from src.parser import parse_all
from src.deduplicator import deduplicate
from src.generator import generate


SAMPLE_HTML = """<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Integration Thread - CGR Forums</title>
</head><body>
<table class="tborder">
  <tr>
    <td class="thead"><a name="post9001"></a>06-01-2006, 09:00 AM &nbsp; #1</td>
  </tr>
  <tr>
    <td class="alt2"><div id="postmenu_9001"><a class="bigusername" href="member.php?u=1">integration_user</a></div></td>
    <td class="alt1">Integration test post content</td>
  </tr>
  <tr>
    <td class="alt2" colspan="2">&nbsp;</td>
  </tr>
</table>
</body></html>"""


@pytest.fixture
def pipeline_workspace(tmp_path: Path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    html_file = raw_dir / "thread_9001.html"
    html_file.write_text(SAMPLE_HTML)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=9001",
        timestamp="20060601", status="success", local_path=str(html_file),
    ))
    m.save()

    return {"manifest": manifest_path, "db": tmp_path / "cgr.db",
            "site": tmp_path / "site", "tmp": tmp_path}


def test_full_pipeline(pipeline_workspace):
    ws = pipeline_workspace

    # Phase 2: parse
    parse_all(manifest_path=ws["manifest"], db_path=ws["db"],
              error_log_path=ws["tmp"] / "parse_errors.log")

    with get_connection(ws["db"]) as conn:
        post_count = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    assert post_count >= 1

    # Phase 3: dedup
    with get_connection(ws["db"]) as conn:
        deduplicate(conn=conn, decision_log_path=ws["tmp"] / "dedup.log")

    # Phase 4: generate
    generate(db_path=ws["db"], output_dir=ws["site"], target="local")

    assert (ws["site"] / "index.html").exists()
    assert (ws["site"] / "search.html").exists()


def test_full_pipeline_with_subforum(pipeline_workspace):
    """End-to-end test with a pre-seeded subforum so generator creates thread pages."""
    ws = pipeline_workspace

    parse_all(manifest_path=ws["manifest"], db_path=ws["db"],
              error_log_path=ws["tmp"] / "parse_errors.log")

    with get_connection(ws["db"]) as conn:
        sf_id = insert_subforum(conn, "CPF", canonical_id=1)
        conn.execute("UPDATE threads SET subforum_id=? WHERE subforum_id IS NULL", (sf_id,))
        deduplicate(conn=conn, decision_log_path=ws["tmp"] / "dedup.log")

    generate(db_path=ws["db"], output_dir=ws["site"], target="local")

    subforum_dirs = list((ws["site"] / "subforums").iterdir())
    assert len(subforum_dirs) >= 1

    thread_files = list(subforum_dirs[0].glob("threads/*.html"))
    assert len(thread_files) >= 1

    thread_html = thread_files[0].read_text()
    assert "integration_user" in thread_html
    assert "Integration test post content" in thread_html
    assert "data-pagefind-body" in thread_html
