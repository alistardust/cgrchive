"""Tests for the vBulletin early extractor."""
import json
from pathlib import Path

from src.lib.extractors.vbulletin_early import extract


def test_extracts_title(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    assert exp["thread_title_contains"].lower() in page.thread_title.lower()


def test_extracts_post_count(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    assert len(page.posts) == exp["post_count"]


def test_extracts_usernames(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].username == ep["username"]


def test_extracts_body_text(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    for i, ep in enumerate(exp["posts"]):
        assert ep["body_text_contains"] in page.posts[i].body_text


def test_extracts_posted_at(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].posted_at == ep["posted_at"]


def test_title_uses_title_tag_not_thead_date():
    """When thead contains a date string, title should come from the <title> tag."""
    html = """<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>CGR: Announcement: Forum open for trades - CGR Community</title>
</head><body>
<table><tr><td class="thead">03-25-2005, 02:53 PM</td></tr></table>
<table>
  <tr><td><div id="postmenu_1"><a href="member.php?u=1">user1</a></div></td>
      <td><div id="post_message_1">post body here</div></td></tr>
</table>
</body></html>"""
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    assert page.thread_title == "CGR: Announcement: Forum open for trades"
    assert "2005" not in page.thread_title
    assert "02:53" not in page.thread_title
