"""Phase 0: CDX Scout — query Wayback Machine CDX API and build URL manifest."""
from __future__ import annotations

import html as html_lib
import logging
import time
from pathlib import Path
from typing import Iterator

import click
import requests
from rich.console import Console

from src.lib.manifest import Manifest, ManifestEntry

CDX_BASE_URL = "http://web.archive.org/cdx/search/cdx"
# vBulletin 3 (2002–~2009) used showthread.php?t= URLs.
# vBulletin 4 (~2009–2016) switched to /threads/title.NNN/ pretty URLs.
# Both patterns are queried to ensure full coverage across eras.
_CDX_URL_PATTERNS = (
    "www.christianguitar.org/forums/showthread.php*",
    "www.christianguitar.org/forums/threads/*",
)
DATE_FROM = "20050101"
DATE_TO = "20071231"
MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")

_KEEP_PATTERNS = ("showthread.php", "/threads/")
_SKIP_PATTERNS = (
    "member.php", "memberlist.php", "search.php", "sendmessage.php",
    "login.php", "register.php", "attachment.php", "usercp.php",
    "newreply.php", "newthread.php", "editpost.php",
)

log = logging.getLogger(__name__)
console = Console()


def _is_relevant(url: str) -> bool:
    lower = url.lower()
    if any(p in lower for p in _SKIP_PATTERNS):
        return False
    return any(p in lower for p in _KEEP_PATTERNS)


def _fetch_cdx_rows(
    session: requests.Session, url_pattern: str, date_from: str, date_to: str
) -> Iterator[tuple[str, str]]:
    """Yield (original_url, timestamp) pairs from the CDX API with pagination."""
    params: dict = {
        "url": url_pattern,
        "output": "json",
        "from": date_from,
        "to": date_to,
        "fl": "original,timestamp,statuscode,mimetype",
        "collapse": "digest",
        "statuscode": "200",
        "limit": 10000,
        "showResumeKey": "true",
    }
    while True:
        # Retry loop for rate-limit handling
        for attempt in range(1, 6):
            try:
                resp = session.get(CDX_BASE_URL, params=params, timeout=60)
                if resp.status_code == 429:
                    wait = 30 * attempt
                    log.warning("CDX API rate-limited; waiting %ds before retry %d", wait, attempt)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 5:
                    raise
                time.sleep(10 * attempt)
        else:
            raise RuntimeError("CDX API rate limit exceeded after 5 attempts")

        data = resp.json()
        if not data:
            break

        # Strip header row if present
        rows = data[1:] if data and isinstance(data[0], list) and data[0][0] == "original" else data

        # Last row may be a resume key (single-element list)
        resume_key: str | None = None
        if rows and isinstance(rows[-1], list) and len(rows[-1]) == 1:
            resume_key = rows[-1][0]
            rows = rows[:-1]

        for row in rows:
            if len(row) >= 2:
                yield html_lib.unescape(row[0]), row[1]

        if resume_key:
            params["resumeKey"] = resume_key
        else:
            break
        time.sleep(2.0)  # be polite between pages


def scout(
    manifest_path: Path = MANIFEST_PATH,
    dry_run: bool = False,
    date_from: str = DATE_FROM,
    date_to: str = DATE_TO,
) -> Manifest:
    """Query CDX API and populate the manifest with pending URLs.

    Args:
        manifest_path: Path to write/read the manifest JSON.
        dry_run: If True, do not write the manifest to disk.
        date_from: CDX from date (YYYYMMDD format).
        date_to: CDX to date (YYYYMMDD format).

    Returns:
        Populated Manifest instance.
    """
    manifest = Manifest(path=manifest_path)
    session = requests.Session()
    session.headers["User-Agent"] = "CGRchive-research-bot/0.1"

    added = skipped_irrelevant = skipped_existing = 0
    new_entries: list[ManifestEntry] = []

    for url_pattern in _CDX_URL_PATTERNS:
        for original_url, timestamp in _fetch_cdx_rows(
            session, url_pattern, date_from=date_from, date_to=date_to
        ):
            if not _is_relevant(original_url):
                skipped_irrelevant += 1
                continue
            existing = manifest.get(original_url)
            if existing and existing.status in ("success", "skipped"):
                skipped_existing += 1
                continue
            new_entries.append(ManifestEntry(url=original_url, timestamp=timestamp, status="pending"))
            added += 1

    if not dry_run:
        # Reload manifest from disk immediately before writing so we don't clobber
        # concurrent downloader progress (downloader saves every N completions).
        # This reduces the race window to microseconds instead of the full scout runtime.
        fresh = Manifest(path=manifest_path)
        for entry in new_entries:
            existing = fresh.get(entry.url)
            if not existing or existing.status not in ("success", "skipped"):
                fresh.add(entry)
        fresh.save()
        manifest = fresh

    console.print(
        f"[green]Scout complete:[/green] {added} added, "
        f"{skipped_irrelevant} irrelevant skipped, {skipped_existing} already done"
    )
    return manifest


@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH,
              show_default=True, help="Path to manifest JSON")
@click.option("--dry-run", is_flag=True, default=False, help="Do not write manifest to disk")
@click.option("--from-date", "date_from", default=DATE_FROM, show_default=True,
              help="CDX from date (YYYYMMDD)")
@click.option("--to-date", "date_to", default=DATE_TO, show_default=True,
              help="CDX to date (YYYYMMDD)")
def main(manifest: Path, dry_run: bool, date_from: str, date_to: str) -> None:
    """Phase 0: Build a URL manifest from the Wayback Machine CDX API."""
    logging.basicConfig(level=logging.INFO)
    scout(manifest_path=manifest, dry_run=dry_run, date_from=date_from, date_to=date_to)


if __name__ == "__main__":
    main()
