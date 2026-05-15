"""Phase 2: Parser — parse raw HTML snapshots into the SQLite database."""
from __future__ import annotations

import hashlib
import logging
import re
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import click
from rich.console import Console
from rich.progress import track

from src.lib.db import (
    create_schema, get_connection,
    insert_snapshot, insert_user, insert_thread, insert_post,
    get_or_create_subforum,
)
from src.lib.extractors import extract_page
from src.lib.manifest import Manifest
from src.lib.models import ExtractedPage

MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")
DB_PATH = Path("/data/cgr-archive/cgr.db")
ERROR_LOG_PATH = Path("/data/cgr-archive/parse_errors.log")

COMMIT_INTERVAL = 500

_SKIP_URL_PATTERNS: tuple[str, ...] = (
    "forumdisplay", "memberlist", "usercp", "calendar", "search.php", "faq.php",
)

_THREAD_ID_RE = re.compile(r"[?&]t=(\d+)")

log = logging.getLogger(__name__)
console = Console()


def _canonical_id_from_url(url: str) -> int:
    """Extract the numeric vBulletin thread ID from a showthread URL.

    Returns the integer t= parameter when present (~71% of corpus).
    Falls back to an MD5-derived integer for ?p=NNN and garbled URLs (~29%).
    """
    m = _THREAD_ID_RE.search(url)
    if m:
        return int(m.group(1))
    return int(hashlib.md5(url.encode()).hexdigest()[:8], 16)  # noqa: S324


@dataclass
class _ParseResult:
    local_path: str
    url: str
    timestamp: str
    page: ExtractedPage
    platform_hint: str


@dataclass
class _ParseError:
    local_path: str
    url: str
    timestamp: str
    error: str


def _parse_worker(args: tuple[str, str, str]) -> "_ParseResult | _ParseError":
    """Read HTML from disk and extract page data.

    Must be a module-level function to be picklable for ProcessPoolExecutor.
    Args:
        args: (local_path, url, timestamp) — all plain strings for picklability.
    """
    local_path, url, timestamp = args
    try:
        html = Path(local_path).read_text(encoding="utf-8", errors="replace")
        page, platform_hint = extract_page(html, source_url=url)
        return _ParseResult(
            local_path=local_path, url=url, timestamp=timestamp,
            page=page, platform_hint=platform_hint,
        )
    except Exception as exc:  # noqa: BLE001
        return _ParseError(local_path=local_path, url=url, timestamp=timestamp, error=str(exc))


def _iter_results(
    args: list[tuple[str, str, str]], workers: int
) -> "Iterator[_ParseResult | _ParseError]":
    """Dispatch parse jobs serially (workers=1) or via ProcessPoolExecutor (workers>1)."""
    if workers <= 1:
        yield from map(_parse_worker, args)
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            yield from pool.map(_parse_worker, args, chunksize=5)


def parse_all(
    manifest_path: Path = MANIFEST_PATH,
    db_path: Path = DB_PATH,
    error_log_path: Path = ERROR_LOG_PATH,
    workers: int = 1,
    incremental: bool = False,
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

    if incremental and db_path.exists():
        with get_connection(db_path) as _conn:
            existing_urls = {
                r[0] for r in _conn.execute("SELECT original_url FROM snapshots").fetchall()
            }
        pre = len(entries)
        entries = [e for e in entries if e.url not in existing_urls]
        counts["skipped"] += pre - len(entries)
        log.info("Incremental: skipped %d already-parsed entries", pre - len(entries))

    args = [(e.local_path, e.url, e.timestamp) for e in entries]

    db_path.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        create_schema(conn)
        commit_counter = 0

        for result in track(
            _iter_results(args, workers),
            description=f"Parsing ({workers} worker{'s' if workers != 1 else ''})...",
            total=len(args),
            console=console,
        ):
            if isinstance(result, _ParseError):
                errors.append(f"{result.local_path}: {result.error}")
                counts["errors"] += 1
                continue

            page = result.page
            if not page.posts:
                counts["skipped"] += 1
                continue

            snap_id = insert_snapshot(
                conn,
                wayback_url=f"http://web.archive.org/web/{result.timestamp}/{result.url}",
                original_url=result.url,
                crawl_timestamp=result.timestamp,
                platform_hint=result.platform_hint,
            )
            canon_id = _canonical_id_from_url(result.url)
            subforum_id: int | None = None
            if page.subforum_name and page.subforum_canonical_id is not None:
                subforum_id = get_or_create_subforum(
                    conn, page.subforum_name, page.subforum_canonical_id,
                    parent_canonical_id=page.parent_subforum_canonical_id,
                    parent_name=page.parent_subforum_name,
                )
            thread_id = insert_thread(
                conn, canonical_id=canon_id, title=page.thread_title,
                subforum_id=subforum_id, first_seen=result.timestamp, last_seen=result.timestamp,
            )
            for post in page.posts:
                user_id = insert_user(conn, post.username)
                insert_post(
                    conn, thread_id=thread_id, user_id=user_id,
                    body_html=post.body_html, body_text=post.body_text,
                    posted_at=post.posted_at, snapshot_id=snap_id,
                )

            counts["processed"] += 1
            commit_counter += 1
            if commit_counter % COMMIT_INTERVAL == 0:
                conn.commit()
                log.info("Checkpoint commit at %d processed", commit_counter)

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
@click.option("--incremental", is_flag=True, default=False,
              help="Skip URLs already present in the database snapshots table")
def main(manifest: Path, db: Path, error_log: Path, workers: int, incremental: bool) -> None:
    """Phase 2: Parse raw HTML snapshots into the SQLite database."""
    logging.basicConfig(level=logging.INFO)
    parse_all(
        manifest_path=manifest, db_path=db, error_log_path=error_log,
        workers=workers, incremental=incremental,
    )


if __name__ == "__main__":
    main()
