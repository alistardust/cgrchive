"""Phase 1: Downloader — fetch Wayback Machine snapshots to disk."""
from __future__ import annotations

import hashlib
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import click
import requests
from rich.console import Console
from rich.progress import track

from src.lib.manifest import Manifest, ManifestEntry

MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")
RAW_DIR = Path("/data/cgr-archive/raw")
FAILED_LOG_PATH = Path("/data/cgr-archive/failed_urls.log")
MAX_RETRIES = 3
BACKOFF_BASE = 2.0  # seconds; doubles each retry
RATE_LIMIT_DELAY = 0.5  # seconds between requests per worker
SAVE_INTERVAL = 50  # persist manifest to disk every N completions

log = logging.getLogger(__name__)
console = Console()


def _local_path_for(wayback_url: str, base_dir: Path) -> Path:
    """Return a deterministic, unique local path for a given Wayback URL."""
    digest = hashlib.sha256(wayback_url.encode()).hexdigest()[:16]
    ts_prefix = wayback_url.split("/web/")[1][:8] if "/web/" in wayback_url else "unknown"
    return base_dir / ts_prefix / f"{digest}.html"


def _fetch_one(
    entry: ManifestEntry, raw_dir: Path, session: requests.Session, delay: float = RATE_LIMIT_DELAY
) -> ManifestEntry:
    """Fetch a single snapshot, retrying on transient errors."""
    wayback_url = f"http://web.archive.org/web/{entry.timestamp}/{entry.url}"
    local_path = _local_path_for(wayback_url, raw_dir)

    # Resume: if file already on disk from a previous interrupted run, mark success
    if local_path.exists() and local_path.stat().st_size > 0:
        entry.status = "success"
        entry.local_path = str(local_path)
        return entry

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if delay > 0:
                time.sleep(delay)
            resp = session.get(wayback_url, timeout=45)
            resp.raise_for_status()
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(resp.content)
            entry.status = "success"
            entry.local_path = str(local_path)
            entry.attempts = attempt
            return entry
        except requests.RequestException as exc:
            entry.attempts = attempt
            entry.error = str(exc)
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_BASE ** attempt)

    entry.status = "failed"
    log.warning("Failed after %d attempts: %s", MAX_RETRIES, entry.url)
    return entry


def download_pending(
    manifest_path: Path = MANIFEST_PATH,
    raw_dir: Path = RAW_DIR,
    failed_log_path: Path = FAILED_LOG_PATH,
    max_workers: int = 3,
    delay: float = RATE_LIMIT_DELAY,
    retry_failed: bool = False,
) -> Manifest:
    """Download all pending manifest entries.

    Args:
        manifest_path: Path to the manifest JSON.
        raw_dir: Root directory for raw HTML files.
        failed_log_path: Path to write failed URL log.
        max_workers: Concurrent download threads.
        delay: Seconds to sleep between requests per worker.
        retry_failed: If True, reset failed entries to pending before downloading.

    Returns:
        Updated Manifest instance.
    """
    manifest = Manifest(path=manifest_path)

    if retry_failed:
        reset_count = manifest.reset_failed()
        if reset_count:
            manifest.save()
            console.print(f"[cyan]Retrying {reset_count} previously failed URLs.[/cyan]")

    pending = manifest.pending()

    if not pending:
        console.print("[yellow]No pending URLs to download.[/yellow]")
        return manifest

    session = requests.Session()
    session.headers["User-Agent"] = "CGRchive-research-bot/0.1"

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_fetch_one, e, raw_dir, session, delay): e for e in pending}
        completed = 0
        for future in track(as_completed(futures), description="Downloading...", total=len(futures)):
            manifest.add(future.result())
            completed += 1
            if completed % SAVE_INTERVAL == 0:
                manifest.save()
                log.info("Checkpoint: saved manifest at %d completed", completed)

    manifest.save()

    failed = manifest.failed()
    failed_log_path.parent.mkdir(parents=True, exist_ok=True)
    if failed:
        failed_log_path.write_text("\n".join(e.url for e in failed) + "\n", encoding="utf-8")
    else:
        failed_log_path.write_text("", encoding="utf-8")

    stats = manifest.stats()
    console.print(
        f"[green]Download complete:[/green] {stats['success']} success, "
        f"{stats['failed']} failed, {stats['pending']} still pending"
    )
    return manifest


@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH, show_default=True)
@click.option("--raw-dir", type=click.Path(path_type=Path), default=RAW_DIR, show_default=True)
@click.option("--workers", type=int, default=3, show_default=True)
@click.option("--delay", type=click.FloatRange(min=0.0), default=RATE_LIMIT_DELAY, show_default=True,
              help="Seconds between requests per worker (0 disables rate limiting; increase to avoid 429s)")
@click.option("--retry-failed", is_flag=True, default=False,
              help="Reset previously failed entries to pending and retry them")
def main(manifest: Path, raw_dir: Path, workers: int, delay: float, retry_failed: bool) -> None:
    """Phase 1: Download Wayback Machine snapshots from the manifest."""
    logging.basicConfig(level=logging.INFO)
    download_pending(
        manifest_path=manifest, raw_dir=raw_dir, max_workers=workers,
        delay=delay, retry_failed=retry_failed,
    )


if __name__ == "__main__":
    main()
