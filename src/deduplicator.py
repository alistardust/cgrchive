"""Phase 3: Deduplicator — mark duplicate posts across snapshot versions."""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from pathlib import Path

import click
from rich.console import Console

from src.lib.db import create_schema, get_connection

DB_PATH = Path("/data/cgr-archive/cgr.db")
DECISION_LOG_PATH = Path("/data/cgr-archive/dedup_decisions.log")

log = logging.getLogger(__name__)
console = Console()


def _content_hash(thread_title: str, subforum_name: str, username: str, body_text: str) -> str:
    normalized_body = " ".join(body_text.split())
    key = "\x00".join([thread_title, subforum_name, username, normalized_body])
    return hashlib.sha256(key.encode()).hexdigest()


def deduplicate(
    conn: sqlite3.Connection,
    decision_log_path: Path = DECISION_LOG_PATH,
) -> dict[str, int]:
    """Mark duplicate posts in the database.

    Duplicates are posts with identical (thread_title, subforum_name, username,
    normalized_body_text). All but the earliest snapshot version are marked
    is_duplicate=1. Posts are never deleted.

    Returns:
        Summary dict with keys: total_posts, duplicates_marked.
    """
    rows = conn.execute("""
        SELECT p.id, p.thread_id, p.body_text, p.snapshot_id,
               t.title AS thread_title, t.canonical_id,
               u.username,
               COALESCE(sf.name, '') AS subforum_name,
               s.crawl_timestamp
        FROM posts p
        JOIN threads t ON p.thread_id = t.id
        JOIN users u ON p.user_id = u.id
        LEFT JOIN subforums sf ON t.subforum_id = sf.id
        LEFT JOIN snapshots s ON p.snapshot_id = s.id
        ORDER BY s.crawl_timestamp ASC
    """).fetchall()

    # Group by content hash; keep earliest, mark rest as duplicate
    seen: dict[str, int] = {}  # hash → first post id
    to_mark: list[int] = []
    decisions: list[str] = []

    for row in rows:
        h = _content_hash(
            thread_title=row["thread_title"],
            subforum_name=row["subforum_name"],
            username=row["username"],
            body_text=row["body_text"] or "",
        )
        if h in seen:
            to_mark.append(row["id"])
            decisions.append(
                f"DUPLICATE post_id={row['id']} "
                f"matches post_id={seen[h]} "
                f"thread={row['thread_title']!r} user={row['username']!r} "
                f"reason=content_hash_match"
            )
        else:
            seen[h] = row["id"]

    for post_id in to_mark:
        conn.execute("UPDATE posts SET is_duplicate=1 WHERE id=?", (post_id,))
    conn.commit()

    if decisions:
        decision_log_path.parent.mkdir(parents=True, exist_ok=True)
        decision_log_path.write_text("\n".join(decisions) + "\n", encoding="utf-8")

    counts = {"total_posts": len(rows), "duplicates_marked": len(to_mark)}
    console.print(
        f"[green]Dedup complete:[/green] {counts['total_posts']} posts, "
        f"{counts['duplicates_marked']} duplicates marked"
    )
    return counts


@click.command()
@click.option("--db", type=click.Path(path_type=Path), default=DB_PATH, show_default=True)
@click.option("--decision-log", type=click.Path(path_type=Path), default=DECISION_LOG_PATH, show_default=True)
def main(db: Path, decision_log: Path) -> None:
    """Phase 3: Mark duplicate posts across snapshot versions."""
    logging.basicConfig(level=logging.INFO)
    with get_connection(db) as conn:
        create_schema(conn)
        deduplicate(conn=conn, decision_log_path=decision_log)


if __name__ == "__main__":
    main()
