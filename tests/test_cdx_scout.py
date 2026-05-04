"""Tests for the CDX scout phase."""
import json
from pathlib import Path

import responses as resp_mock

from src.cdx_scout import scout, CDX_BASE_URL
from src.lib.manifest import Manifest, ManifestEntry


@resp_mock.activate
def test_scout_populates_manifest(tmp_path: Path):
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
            ["http://www.christianguitar.org/forums/forumdisplay.php?f=5", "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 2
    assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1").status == "pending"


@resp_mock.activate
def test_scout_skips_irrelevant_urls(tmp_path: Path):
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/member.php?u=123", "20060315", "200", "text/html"],
            ["http://www.christianguitar.org/forums/showthread.php?t=99", "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 1


@resp_mock.activate
def test_scout_preserves_existing_success_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=1",
                        timestamp="20060315", status="success"))
    m.save()
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=manifest_path, dry_run=False)
    assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1").status == "success"


@resp_mock.activate
def test_scout_dry_run_does_not_write(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
        ],
    )
    scout(manifest_path=manifest_path, dry_run=True)
    assert not manifest_path.exists()


@resp_mock.activate
def test_scout_unescapes_amp_in_urls(tmp_path: Path):
    """URLs containing &amp; from CDX API must be stored with literal & in the manifest."""
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1&amp;page=2",
             "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    entries = manifest.all_entries()
    assert len(entries) == 1
    assert "&amp;" not in entries[0].url
    assert "&page=2" in entries[0].url


@resp_mock.activate
def test_scout_passes_date_range_to_api(tmp_path: Path):
    """scout() should forward date_from/date_to to the CDX API request params."""
    captured = {}

    def cdx_callback(request):
        import urllib.parse
        params = urllib.parse.parse_qs(urllib.parse.urlparse(request.url).query)
        captured["from"] = params.get("from", [None])[0]
        captured["to"] = params.get("to", [None])[0]
        return (200, {}, json.dumps([
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1",
             "20080501", "200", "text/html"],
        ]))

    resp_mock.add_callback(resp_mock.GET, CDX_BASE_URL, cdx_callback)
    scout(manifest_path=tmp_path / "manifest.json", date_from="20080101", date_to="20091231")
    assert captured["from"] == "20080101"
    assert captured["to"] == "20091231"
