"""Pipeline health dashboard — summarizes progress across all phases."""
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from src.lib.db import get_connection
from src.lib.manifest import Manifest

MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")
DB_PATH = Path("/data/cgr-archive/cgr.db")
console = Console()


@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH, show_default=True)
@click.option("--db", type=click.Path(path_type=Path), default=DB_PATH, show_default=True)
def main(manifest: Path, db: Path) -> None:
    """Show pipeline health across all phases."""
    table = Table(title="CGRchive Pipeline Status", show_header=True)
    table.add_column("Phase", style="bold")
    table.add_column("Metric")
    table.add_column("Value", justify="right")

    # Phase 0/1: manifest stats
    if manifest.exists():
        m = Manifest(path=manifest)
        stats = m.stats()
        for status, count in stats.items():
            table.add_row("Phase 0/1 Manifest", status, str(count))
    else:
        table.add_row("Phase 0/1 Manifest", "status", "not found")

    # Phase 2/3: DB stats
    if db.exists():
        with get_connection(db) as conn:
            for label, query in [
                ("threads", "SELECT COUNT(*) FROM threads"),
                ("posts (total)", "SELECT COUNT(*) FROM posts"),
                ("posts (unique)", "SELECT COUNT(*) FROM posts WHERE is_duplicate=0"),
                ("users", "SELECT COUNT(*) FROM users"),
                ("subforums", "SELECT COUNT(*) FROM subforums"),
            ]:
                count = conn.execute(query).fetchone()[0]
                table.add_row("Phase 2/3 DB", label, str(count))
    else:
        table.add_row("Phase 2/3 DB", "status", "not found")

    console.print(table)


if __name__ == "__main__":
    main()
