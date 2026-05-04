"""One-time migration: HTML-unescape &amp; URLs in the live manifest.

Usage:
    python scripts/fix_manifest_urls.py
    python scripts/fix_manifest_urls.py --manifest /path/to/manifest.json

Safe to run multiple times — html.unescape() on a clean URL is a no-op.
Reports how many entries were changed.
"""
from __future__ import annotations

import html as html_lib
import json
from pathlib import Path

import click

DEFAULT_MANIFEST = Path("/data/cgr-archive/manifest.json")


@click.command()
@click.option(
    "--manifest",
    type=click.Path(path_type=Path),
    default=DEFAULT_MANIFEST,
    show_default=True,
    help="Path to manifest JSON to fix in-place",
)
def main(manifest: Path) -> None:
    """Fix HTML-encoded &amp; in manifest URL fields."""
    if not manifest.exists():
        raise click.ClickException(f"Manifest not found: {manifest}")

    data = json.loads(manifest.read_text(encoding="utf-8"))
    changed = 0
    for entry in data.values():
        original = entry.get("url", "")
        if not original:
            continue
        fixed = html_lib.unescape(original)
        if fixed != original:
            entry["url"] = fixed
            changed += 1

    if changed:
        manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    click.echo(f"Fixed {changed} URLs ({len(data) - changed} already clean) in {manifest}")


if __name__ == "__main__":
    main()
