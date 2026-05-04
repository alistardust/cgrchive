"""Phase 2: Parser — parse raw HTML snapshots into the SQLite database."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import click
from rich.console import Console
from rich.progress import track

from src.lib.db import (
    create_schema, get_connection,
    insert_snapshot, insert_user, insert_thread, insert_post,
)
from src.lib.extractors import extract_page
from src.lib.manifest import Manifest

MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")
DB_PATH = Path("/data/cgr-archive/cgr.db")
ERROR_LOG_PATH = Path("/data/cgr-archive/parse_errors.log")

COMMIT_INTERVAL = 500

_SKIP_URL_PATTERNS: tuple[str, ...] = (
    "forumdisplay", "memberlist", "usercp", "calendar", "search.php", "faq.php",
)

log = logging.getLogger(__name__)
console = Console()


def parse_all(
    manifest_path: Path = MANIFEST_PATH,
    db_path: Path = DB_PATH,
    error_log_path: Path = ERROR_LOG_PATH,
    workers: int = 1,
) -> dict[str, int]:
    """Parse all successfully downloaded HTML files into the database.

    Returns:
        Summary dict with keys: processed, skipped, errors.
    """
    manifest = Manifest(path=manifest_path)
    entries = [e for e in manifest.all_entries() if e.status == "success" and e.local_path]
    counts = {"processed": 0, "skipped": 0, "errors": 0}
    errors: list[str] = []

    pre_filter_count = len(entries)
    entries = [
        e for e in entries
        if not any(p in e.url.lower() for p in _SKIP_URL_PATTERNS)
    ]
    counts["skipped"] += pre_filter_count - len(entries)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        create_schema(conn)

        for entry in track(entries, description="Parsing...", console=console):
            local_path = Path(entry.local_path)
            try:
                html = local_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                errors.append(f"{entry.local_path}: {exc}")
                counts["errors"] += 1
                continue

            try:
                page, platform_hint = extract_page(html, source_url=entry.url)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{entry.local_path}: extraction failed: {exc}")
                counts["errors"] += 1
                continue

            if not page.posts:
                counts["skipped"] += 1
                continue

            snap_id = insert_snapshot(
                conn,
                wayback_url=f"http://web.archive.org/web/{entry.timestamp}/{entry.url}",
                original_url=entry.url,
                crawl_timestamp=entry.timestamp,
                platform_hint=platform_hint,
            )

            # Placeholder canonical_id from URL hash; deduplicator reconciles in Phase 3
            canon_id = int(hashlib.md5(entry.url.encode()).hexdigest()[:8], 16)  # noqa: S324
            thread_id = insert_thread(
                conn, canonical_id=canon_id, title=page.thread_title,
                subforum_id=None, first_seen=entry.timestamp, last_seen=entry.timestamp,
            )

            for post in page.posts:
                user_id = insert_user(conn, post.username)
                insert_post(conn, thread_id=thread_id, user_id=user_id,
                            body_html=post.body_html, body_text=post.body_text,
                            posted_at=post.posted_at, snapshot_id=snap_id)

            counts["processed"] += 1

    if errors:
        error_log_path.parent.mkdir(parents=True, exist_ok=True)
        error_log_path.write_text("\n".join(errors) + "\n", encoding="utf-8")

    console.print(
        f"[green]Parse complete:[/green] {counts['processed']} processed, "
        f"{counts['skipped']} skipped, {counts['errors']} errors"
    )
    return counts


@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH, show_default=True)
@click.option("--db", type=click.Path(path_type=Path), default=DB_PATH, show_default=True)
@click.option("--error-log", type=click.Path(path_type=Path), default=ERROR_LOG_PATH, show_default=True)
@click.option("--workers", type=int, default=1, show_default=True,
              help="Parallel HTML parse workers (1 = serial)")
def main(manifest: Path, db: Path, error_log: Path, workers: int) -> None:
    """Phase 2: Parse raw HTML snapshots into the SQLite database."""
    logging.basicConfig(level=logging.INFO)
    parse_all(manifest_path=manifest, db_path=db, error_log_path=error_log, workers=workers)


if __name__ == "__main__":
    main()
