"""Tests for CGRchive data models."""
from src.lib.models import (
    Snapshot, Subforum, Thread, Post, User, Attachment, UrlAlias,
    ExtractedPost, ExtractedPage,
)


def test_snapshot_defaults():
    s = Snapshot(wayback_url="http://web.archive.org/web/20060101/http://example.com",
                 original_url="http://example.com", crawl_timestamp="20060101")
    assert s.id is None
    assert s.platform_hint is None


def test_post_defaults():
    p = Post(thread_id=1, user_id=1, body_html="<p>hi</p>", body_text="hi")
    assert p.id is None
    assert p.is_duplicate is False


def test_url_alias_reason():
    alias = UrlAlias(raw_url="http://old-url", reason="migration")
    assert alias.reason == "migration"


def test_extracted_page_defaults():
    page = ExtractedPage(thread_title="My Thread")
    assert page.posts == []
    assert page.subforum_name is None
