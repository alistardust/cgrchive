"""Tests for platform detection."""
from pathlib import Path

from src.lib.platform import detect_platform


def test_detects_vbulletin_early(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    assert detect_platform(html) == "vbulletin_early"


def test_detects_vbulletin_late(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    assert detect_platform(html) == "vbulletin_late"


def test_detects_movabletype(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    assert detect_platform(html) == "movabletype"


def test_unknown_for_blank_html():
    assert detect_platform("<html><body><p>Nothing special.</p></body></html>") == "unknown"
