"""Tests for the CDX scout phase."""
import json
from pathlib import Path

import responses as resp_mock

from src.cdx_scout import scout, CDX_BASE_URL, _CDX_URL_PATTERNS
from src.lib.manifest import Manifest, ManifestEntry

_EMPTY_CDX = [["original", "timestamp", "statuscode", "mimetype"]]


def _add_cdx_mocks(*payloads):
    """Register one CDX mock per URL pattern. Extra payloads override per-pattern responses;
    patterns without an explicit payload get an empty result."""
    for i, _ in enumerate(_CDX_URL_PATTERNS):
        payload = payloads[i] if i < len(payloads) else _EMPTY_CDX
        resp_mock.add(resp_mock.GET, CDX_BASE_URL, json=payload)


@resp_mock.activate
def test_scout_populates_manifest(tmp_path: Path):
    _add_cdx_mocks([
        ["original", "timestamp", "statuscode", "mimetype"],
        ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
        ["http://www.christianguitar.org/forums/forumdisplay.php?f=5", "20060315", "200", "text/html"],
    ])
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 1
    assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1") is not None


@resp_mock.activate
def test_scout_discovers_threads_urls(tmp_path: Path):
    """URLs using the vBulletin 4 /threads/ pretty-URL format must be captured."""
    _add_cdx_mocks(
        _EMPTY_CDX,  # showthread.php pattern returns nothing
        [
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/threads/some-title.12345/", "20110601", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 1
    assert manifest.get("http://www.christianguitar.org/forums/threads/some-title.12345/") is not None


@resp_mock.activate
def test_scout_skips_irrelevant_urls(tmp_path: Path):
    _add_cdx_mocks([
        ["original", "timestamp", "statuscode", "mimetype"],
        ["http://www.christianguitar.org/forums/member.php?u=123", "20060315", "200", "text/html"],
        ["http://www.christianguitar.org/forums/showthread.php?t=99", "20060315", "200", "text/html"],
    ])
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 1


@resp_mock.activate
def test_scout_preserves_existing_success_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=1",
                        timestamp="20060315", status="success"))
    m.save()
    _add_cdx_mocks([
        ["original", "timestamp", "statuscode", "mimetype"],
        ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
    ])
    manifest = scout(manifest_path=manifest_path, dry_run=False)
    assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1").status == "success"


@resp_mock.activate
def test_scout_dry_run_does_not_write(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    _add_cdx_mocks([
        ["original", "timestamp", "statuscode", "mimetype"],
        ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
    ])
    scout(manifest_path=manifest_path, dry_run=True)
    assert not manifest_path.exists()


@resp_mock.activate
def test_scout_unescapes_amp_in_urls(tmp_path: Path):
    """URLs containing &amp; from CDX API must be stored with literal & in the manifest."""
    _add_cdx_mocks([
        ["original", "timestamp", "statuscode", "mimetype"],
        ["http://www.christianguitar.org/forums/showthread.php?t=1&amp;page=2",
         "20060315", "200", "text/html"],
    ])
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    entries = manifest.all_entries()
    assert len(entries) == 1
    assert "&amp;" not in entries[0].url
    assert "&page=2" in entries[0].url


@resp_mock.activate
def test_scout_passes_date_range_to_api(tmp_path: Path):
    """scout() should forward date_from/date_to to both CDX API requests."""
    captured: list[dict] = []

    def cdx_callback(request):
        import urllib.parse
        params = urllib.parse.parse_qs(urllib.parse.urlparse(request.url).query)
        captured.append({
            "from": params.get("from", [None])[0],
            "to": params.get("to", [None])[0],
        })
        return (200, {}, json.dumps([
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1",
             "20080501", "200", "text/html"],
        ]))

    resp_mock.add_callback(resp_mock.GET, CDX_BASE_URL, cdx_callback)
    scout(manifest_path=tmp_path / "manifest.json", date_from="20080101", date_to="20091231")
    assert len(captured) == len(_CDX_URL_PATTERNS)
    for call in captured:
        assert call["from"] == "20080101"
        assert call["to"] == "20091231"
