"""Tests for the downloader phase."""
from pathlib import Path

import responses as resp_mock

from src.downloader import download_pending, _local_path_for, MAX_RETRIES
from src.lib.manifest import Manifest, ManifestEntry


def test_local_path_deterministic(tmp_path: Path):
    p1 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=1", tmp_path)
    p2 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=1", tmp_path)
    assert p1 == p2 and p1.suffix == ".html"


def test_local_path_unique_per_url(tmp_path: Path):
    p1 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=1", tmp_path)
    p2 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=2", tmp_path)
    assert p1 != p2


@resp_mock.activate
def test_successful_download_marks_success(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=1",
        timestamp="20060315", status="pending",
    ))
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=1",
        body=b"<html><body>Thread content</body></html>", status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw", max_workers=1)

    updated = Manifest(path=manifest_path)
    entry = updated.get("http://www.christianguitar.org/forums/showthread.php?t=1")
    assert entry.status == "success"
    assert entry.local_path is not None
    assert Path(entry.local_path).exists()


@resp_mock.activate
def test_failed_download_marks_failed(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=99",
        timestamp="20060315", status="pending",
    ))
    m.save()

    wayback_url = "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=99"
    for _ in range(MAX_RETRIES):
        resp_mock.add(resp_mock.GET, wayback_url, status=503)

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw", max_workers=1)

    entry = Manifest(path=manifest_path).get(
        "http://www.christianguitar.org/forums/showthread.php?t=99"
    )
    assert entry.status == "failed"
    assert entry.attempts == MAX_RETRIES


@resp_mock.activate
def test_skips_already_successful_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=5",
        timestamp="20060315", status="success", local_path="/data/some.html",
    ))
    m.save()
    # No HTTP mock registered — would raise if a request were made
    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw", max_workers=1)


@resp_mock.activate
def test_custom_delay_is_used(tmp_path: Path, monkeypatch):
    sleep_calls: list[float] = []
    monkeypatch.setattr("src.downloader.time.sleep", lambda s: sleep_calls.append(s))

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=10",
        timestamp="20060315", status="pending",
    ))
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=10",
        body=b"<html>ok</html>", status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, delay=2.5)

    assert sleep_calls == [2.5]


@resp_mock.activate
def test_zero_delay_produces_no_sleep(tmp_path: Path, monkeypatch) -> None:
    sleep_calls: list[float] = []
    monkeypatch.setattr("src.downloader.time.sleep", lambda s: sleep_calls.append(s))

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    entry = ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=99",
        timestamp="20060101",
    )
    m.add(entry)
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060101/http://www.christianguitar.org/forums/showthread.php?t=99",
        body=b"<html>zero delay</html>",
        status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, delay=0.0)

    assert sleep_calls == []


@resp_mock.activate
def test_retry_failed_requeues_and_downloads(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=20",
        timestamp="20060315", status="failed", attempts=3, error="timeout",
    ))
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=20",
        body=b"<html>recovered</html>", status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, retry_failed=True)

    entry = Manifest(path=manifest_path).get(
        "http://www.christianguitar.org/forums/showthread.php?t=20"
    )
    assert entry.status == "success"


def test_retry_failed_false_leaves_failed_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=21",
        timestamp="20060315", status="failed", attempts=3,
    ))
    m.save()

    # No HTTP mock — would raise if a request were attempted
    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, retry_failed=False)

    entry = Manifest(path=manifest_path).get(
        "http://www.christianguitar.org/forums/showthread.php?t=21"
    )
    assert entry.status == "failed"  # untouched
