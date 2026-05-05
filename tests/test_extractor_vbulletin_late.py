"""Tests for the vBulletin late extractor."""
import json
from pathlib import Path

from src.lib.extractors.vbulletin_late import extract


def test_extracts_title(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_late" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=2")
    assert exp["thread_title_contains"].lower() in page.thread_title.lower()


def test_extracts_post_count(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_late" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=2")
    assert len(page.posts) == exp["post_count"]


def test_extracts_usernames(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_late" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=2")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].username == ep["username"]


def test_extracts_body_text(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_late" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=2")
    for i, ep in enumerate(exp["posts"]):
        assert ep["body_text_contains"] in page.posts[i].body_text


def test_extracts_posted_at(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_late" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=2")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].posted_at == ep["posted_at"]
