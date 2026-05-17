"""Phase 4: Generator — build static HTML site from the SQLite database."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Literal

import click
from jinja2 import Environment, FileSystemLoader
from rich.console import Console
from rich.progress import track

from src.lib.db import create_schema, get_connection

DB_PATH = Path("/data/cgr-archive/cgr.db")
OUTPUT_DIR = Path(__file__).parent.parent / "docs"
TEMPLATES_DIR = Path(__file__).parent / "templates"
THREADS_PER_PAGE = 50

PRIORITY_SUBFORUM_NAMES = {
    "cheap post forum", "cpf", "journals", "theology",
    "prayer requests", "testimonies/sharing", "testimonies",
    "philosophy", "current events",
}

_WAYBACK_HREF_RE = re.compile(r'(href|src)="/web/')

console = Console()


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _fix_wayback_links(html: str) -> str:
    """Prepend the Wayback Machine origin to site-relative /web/ links in post bodies."""
    return _WAYBACK_HREF_RE.sub(r'\1="https://web.archive.org/web/', html)


def generate(
    db_path: Path = DB_PATH,
    output_dir: Path = OUTPUT_DIR,
    target: Literal["github-pages", "local"] = "github-pages",
    base_path: str = "/",
) -> None:
    """Generate the full static site from the SQLite database.

    Args:
        db_path: Path to the SQLite database.
        output_dir: Root directory to write the site into.
        target: 'github-pages' uses root-relative paths; 'local' uses relative paths.
        base_path: Root path prefix for all internal links (e.g. '/cgrchive/' for
            a GitHub Pages project page). Must start and end with '/'.
    """
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
    env.filters["fix_wayback"] = _fix_wayback_links
    root = base_path if target == "github-pages" else ""

    with get_connection(db_path) as conn:
        create_schema(conn)
        _generate_all(conn, env, output_dir, root)

    console.print(f"[green]Site generated:[/green] {output_dir}")


def _generate_all(conn: sqlite3.Connection, env: Environment, output_dir: Path, root: str) -> None:
    subforums = conn.execute("""
        SELECT sf.id, sf.name, sf.canonical_id, sf.parent_canonical_id, sf.parent_name,
               COUNT(DISTINCT t.id) AS thread_count
        FROM subforums sf
        LEFT JOIN threads t ON t.subforum_id = sf.id
        GROUP BY sf.id
        ORDER BY sf.name
    """).fetchall()

    # Detect slug collisions so we can nest only the subforums that need it.
    slug_groups: dict[str, int] = {}
    for sf in subforums:
        slug = _slugify(sf["name"])
        slug_groups[slug] = slug_groups.get(slug, 0) + 1

    def _full_slug(sf) -> str:
        slug = _slugify(sf["name"])
        if slug_groups[slug] > 1:
            if sf["parent_name"]:
                return f"{_slugify(sf['parent_name'])}/{slug}"
            return f"{slug}-{sf['canonical_id']}"
        return slug

    priority = [sf for sf in subforums if sf["name"].lower() in PRIORITY_SUBFORUM_NAMES]
    other = [sf for sf in subforums if sf["name"].lower() not in PRIORITY_SUBFORUM_NAMES]

    def _sf_ctx(sf) -> dict:
        return {
            "name": sf["name"],
            "slug": _full_slug(sf),
            "parent_name": sf["parent_name"],
            "thread_count": sf["thread_count"],
        }

    priority_ctx = [_sf_ctx(sf) for sf in priority]
    other_ctx = [_sf_ctx(sf) for sf in other]

    # index.html
    tmpl = env.get_template("index.html")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(
        tmpl.render(priority_subforums=priority_ctx, other_subforums=other_ctx, root_path=root),
        encoding="utf-8",
    )

    # search.html
    tmpl = env.get_template("search.html")
    (output_dir / "search.html").write_text(
        tmpl.render(root_path=root), encoding="utf-8",
    )

    # Per-subforum pages
    for sf in track(subforums, description="Generating subforums...", console=console):
        _generate_subforum(conn, env, output_dir, root, sf, _full_slug(sf))


def _generate_subforum(conn: sqlite3.Connection, env: Environment, output_dir: Path,
                        root: str, sf, full_slug: str) -> None:
    sf_dir = output_dir / "subforums" / Path(full_slug)
    threads_dir = sf_dir / "threads"
    threads_dir.mkdir(parents=True, exist_ok=True)

    threads = conn.execute("""
        SELECT t.id, t.canonical_id, t.title, t.first_seen,
               COUNT(p.id) AS post_count
        FROM threads t
        LEFT JOIN posts p ON p.thread_id = t.id AND p.is_duplicate = 0
        WHERE t.subforum_id = ?
        GROUP BY t.id
        ORDER BY t.first_seen DESC
    """, (sf["id"],)).fetchall()

    # Paginated subforum index
    total_pages = max(1, (len(threads) + THREADS_PER_PAGE - 1) // THREADS_PER_PAGE)
    tmpl = env.get_template("subforum.html")
    for page_num in range(1, total_pages + 1):
        page_threads = threads[(page_num - 1) * THREADS_PER_PAGE: page_num * THREADS_PER_PAGE]
        ctx = [{"canonical_id": t["canonical_id"], "title": t["title"],
                "first_seen": t["first_seen"], "post_count": t["post_count"]}
               for t in page_threads]
        filename = "index.html" if page_num == 1 else f"index-{page_num}.html"
        (sf_dir / filename).write_text(
            tmpl.render(subforum_name=sf["name"], subforum_slug=full_slug,
                        threads=ctx, page=page_num, total_pages=total_pages,
                        root_path=root),
            encoding="utf-8",
        )

    # Per-thread pages
    thread_tmpl = env.get_template("thread.html")
    for t in threads:
        posts = conn.execute("""
            SELECT p.body_html, p.posted_at, p.is_duplicate, u.username
            FROM posts p
            JOIN users u ON p.user_id = u.id
            WHERE p.thread_id = ?
            ORDER BY p.id ASC
        """, (t["id"],)).fetchall()
        posts_ctx = [{"username": p["username"], "body_html": p["body_html"],
                      "posted_at": p["posted_at"], "is_duplicate": bool(p["is_duplicate"])}
                     for p in posts]
        (threads_dir / f"{t['canonical_id']}.html").write_text(
            thread_tmpl.render(thread_title=t["title"], subforum_name=sf["name"],
                               subforum_slug=full_slug, posts=posts_ctx, root_path=root),
            encoding="utf-8",
        )


@click.command()
@click.option("--db", type=click.Path(path_type=Path), default=DB_PATH, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=OUTPUT_DIR, show_default=True)
@click.option("--target", type=click.Choice(["github-pages", "local"]), default="github-pages", show_default=True)
@click.option("--base-path", default="/", show_default=True,
              help="Root path prefix for all internal links. Use '/repo-name/' for GitHub Pages project pages.")
def main(db: Path, output: Path, target: str, base_path: str) -> None:
    """Phase 4: Generate static site from the SQLite database."""
    generate(db_path=db, output_dir=output, target=target, base_path=base_path)


if __name__ == "__main__":
    main()
