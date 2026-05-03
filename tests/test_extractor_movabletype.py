"""Tests for the MoveableType extractor."""
import json
from pathlib import Path

from src.lib.extractors.movabletype import extract


def test_extracts_title(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "movabletype" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/archives/1.html")
    assert exp["thread_title_contains"].lower() in page.thread_title.lower()


def test_extracts_post_count(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "movabletype" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/archives/1.html")
    assert len(page.posts) == exp["post_count"]


def test_extracts_usernames(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "movabletype" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/archives/1.html")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].username == ep["username"]


def test_extracts_body_text(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "movabletype" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/archives/1.html")
    for i, ep in enumerate(exp["posts"]):
        assert ep["body_text_contains"] in page.posts[i].body_text


def test_extracts_posted_at(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "movabletype" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/archives/1.html")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].posted_at == ep["posted_at"]
