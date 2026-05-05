"""Tests for the URL manifest."""
from pathlib import Path

from src.lib.manifest import Manifest, ManifestEntry


def test_add_and_get(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://example.com/t/1", timestamp="20060101"))
    assert m.get("http://example.com/t/1").status == "pending"


def test_save_and_reload(tmp_path: Path):
    path = tmp_path / "manifest.json"
    m = Manifest(path=path)
    m.add(ManifestEntry(url="http://example.com/1", timestamp="20060101", status="success"))
    m.add(ManifestEntry(url="http://example.com/2", timestamp="20060201", status="failed", attempts=3))
    m.save()
    m2 = Manifest(path=path)
    assert m2.get("http://example.com/1").status == "success"
    assert m2.get("http://example.com/2").attempts == 3


def test_pending_filter(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://a.com/1", timestamp="20060101", status="pending"))
    m.add(ManifestEntry(url="http://a.com/2", timestamp="20060102", status="success"))
    assert len(m.pending()) == 1


def test_failed_filter(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://b.com/1", timestamp="20060101", status="failed", attempts=3))
    m.add(ManifestEntry(url="http://b.com/2", timestamp="20060102", status="pending"))
    assert len(m.failed()) == 1


def test_empty_for_nonexistent_path(tmp_path: Path):
    m = Manifest(path=tmp_path / "does_not_exist.json")
    assert m.all_entries() == []


def test_add_overwrites_existing_entry(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://c.com/1", timestamp="20060101", status="pending"))
    entry = m.get("http://c.com/1")
    entry.status = "success"
    entry.local_path = "/data/cgr-archive/raw/file.html"
    m.add(entry)
    assert m.get("http://c.com/1").status == "success"


def test_reset_failed_requeues_failed_entries(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://cgr.org/t?t=1", timestamp="20060101",
                        status="failed", attempts=3, error="timeout"))
    m.add(ManifestEntry(url="http://cgr.org/t?t=2", timestamp="20060101",
                        status="success"))
    m.add(ManifestEntry(url="http://cgr.org/t?t=3", timestamp="20060101",
                        status="pending"))

    reset_count = m.reset_failed()

    assert reset_count == 1
    assert m.get("http://cgr.org/t?t=1").status == "pending"
    assert m.get("http://cgr.org/t?t=1").error is None
    assert m.get("http://cgr.org/t?t=1").attempts == 0
    assert m.get("http://cgr.org/t?t=2").status == "success"  # unchanged
    assert m.get("http://cgr.org/t?t=3").status == "pending"  # unchanged
