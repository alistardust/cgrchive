# Parser Fixes, Parallelization, and CDX Improvements Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix vbulletin_early title extraction, eliminate login-wall junk from the DB, parallelize HTML parsing with ProcessPoolExecutor, add parser `--incremental` mode, fix CDX URL encoding, add CDX date-range CLI args, filter CDX to showthread.php, and migrate the existing manifest.

**Architecture:** Seven surgical fixes across three files (`src/lib/extractors/vbulletin_early.py`, `src/parser.py`, `src/cdx_scout.py`) plus one new migration script. Parser gains a module-level worker function for multiprocessing picklability; the parse loop switches between a plain `map()` (workers=1) and `ProcessPoolExecutor` (workers>1), always with a single serial DB-write thread. All changes are TDD with atomic commits.

**Tech Stack:** Python 3.14, BeautifulSoup4/lxml, SQLite (WAL already enabled in schema), concurrent.futures.ProcessPoolExecutor, click, pytest, responses (mock HTTP).

**Working directory for all commands:** `.worktrees/pipeline` (branch `feature/pipeline-implementation`)

---

## Chunk 1: Bug Fixes and CDX Improvements

### Task 1: Fix vbulletin_early Title Extraction

**Files:**
- Modify: `src/lib/extractors/vbulletin_early.py:22–27`
- Test: `tests/test_extractor_vbulletin_early.py`

- [ ] **Step 1: Write the failing test**

Add this test at the end of `tests/test_extractor_vbulletin_early.py`:

```python
def test_title_uses_title_tag_not_thead_date():
    """When thead contains a date string, title should come from the <title> tag."""
    html = """<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>CGR: Announcement: Forum open for trades - CGR Community</title>
</head><body>
<table><tr><td class="thead">03-25-2005, 02:53 PM</td></tr></table>
<table>
  <tr><td><div id="postmenu_1"><a href="member.php?u=1">user1</a></div></td>
      <td><div id="post_message_1">post body here</div></td></tr>
</table>
</body></html>"""
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    assert page.thread_title == "CGR: Announcement: Forum open for trades"
    assert "2005" not in page.thread_title
    assert "02:53" not in page.thread_title
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
python -m pytest tests/test_extractor_vbulletin_early.py::test_title_uses_title_tag_not_thead_date -v
```

Expected: FAIL — `thread_title` will be `"03-25-2005, 02:53 PM"` (the thead date).

- [ ] **Step 3: Fix the extractor**

In `src/lib/extractors/vbulletin_early.py`, replace lines 22–27:

```python
# REMOVE these lines:
title = ""
thead = soup.find(class_="thead")
if thead:
    title = _text(thead)
if not title:
    title = _text(soup.find("title"))
```

with:

```python
title = _text(soup.find("title")).split(" - ")[0].strip()
```

The `<title>` tag on real thread pages contains `"CGR: Thread Title - CGR Community"`. Splitting on `" - "` and taking the first segment gives the clean title. This is the same pattern `vbulletin_late.py` already uses.

- [ ] **Step 4: Run all vbulletin_early tests**

```bash
python -m pytest tests/test_extractor_vbulletin_early.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/extractors/vbulletin_early.py tests/test_extractor_vbulletin_early.py
git commit -m "fix(extractor): use <title> tag for vbulletin_early thread titles

The class_='thead' element contains a date string on live pages, not
the thread title. Use the same <title>-tag approach as vbulletin_late.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 2: Fix Parser Zero-Post Junk Filter

**Files:**
- Modify: `src/parser.py:62`
- Test: `tests/test_parser.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_parser.py` (the `_write_early_html` helper is already defined there):

```python
def test_parse_all_skips_zero_post_page(tmp_path: Path):
    """Pages with a title but no extractable posts (login walls) must be skipped."""
    html_file = tmp_path / "loginwall.html"
    html_file.write_text("""<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>CGR Community</title>
</head><body>
<form id="login"><input name="username"/><input name="password"/></form>
</body></html>""")

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=1",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    db_path = tmp_path / "test.db"
    counts = parse_all(manifest_path=manifest_path, db_path=db_path)

    assert counts["skipped"] == 1
    assert counts["processed"] == 0
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM threads").fetchone()[0] == 0
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
python -m pytest tests/test_parser.py::test_parse_all_skips_zero_post_page -v
```

Expected: FAIL — `counts["processed"] == 1`, thread is stored.

- [ ] **Step 3: Fix the parser condition**

In `src/parser.py`, change line 62:

```python
# BEFORE:
if not page.thread_title and not page.posts:

# AFTER:
if not page.posts:
```

- [ ] **Step 4: Run all parser tests**

```bash
python -m pytest tests/test_parser.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/parser.py tests/test_parser.py
git commit -m "fix(parser): skip pages with no extractable posts

Replaces dual-condition check with a single posts-only check.
Correctly filters login-wall pages, forumdisplay index pages,
member profile pages, and any other non-thread content type.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 3: CDX HTML-Unescape URLs

**Files:**
- Modify: `src/cdx_scout.py`
- Test: `tests/test_cdx_scout.py`

- [ ] **Step 1: Write the failing test**

First, add `import json` to the module-level imports in `tests/test_cdx_scout.py` (it is not yet present). Then add the test below:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
python -m pytest tests/test_cdx_scout.py::test_scout_unescapes_amp_in_urls -v
```

Expected: FAIL — entry URL still contains `&amp;`.

- [ ] **Step 3: Fix cdx_scout.py**

Add `import html as html_lib` near the top of `src/cdx_scout.py` (after stdlib imports).

In `_fetch_cdx_rows()`, find the row-yield loop:

```python
for row in rows:
    if len(row) >= 2:
        yield row[0], row[1]
```

Change to:

```python
for row in rows:
    if len(row) >= 2:
        yield html_lib.unescape(row[0]), row[1]
```

`row[0]` is the `original` field (URL). `html.unescape()` on an already-clean URL is a no-op.

- [ ] **Step 4: Run all CDX scout tests**

```bash
python -m pytest tests/test_cdx_scout.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/cdx_scout.py tests/test_cdx_scout.py
git commit -m "fix(cdx_scout): html-unescape URLs from CDX API response

CDX API returns &amp; in URLs. Unescape at read time so manifest
stores clean URLs for correct deduplication and generator href output.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 4: CDX Date Range CLI Arguments

**Files:**
- Modify: `src/cdx_scout.py`
- Test: `tests/test_cdx_scout.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_cdx_scout.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
python -m pytest tests/test_cdx_scout.py::test_scout_passes_date_range_to_api -v
```

Expected: FAIL — `scout()` does not accept `date_from`/`date_to` parameters.

- [ ] **Step 3: Update `_fetch_cdx_rows()` to accept date params**

Change signature from:

```python
def _fetch_cdx_rows(session: requests.Session) -> Iterator[tuple[str, str]]:
```

to:

```python
def _fetch_cdx_rows(
    session: requests.Session, date_from: str, date_to: str
) -> Iterator[tuple[str, str]]:
```

Update the `params` dict inside the function:

```python
params: dict = {
    "url": FORUM_URL,
    "output": "json",
    "from": date_from,      # was: DATE_FROM
    "to": date_to,          # was: DATE_TO
    ...
}
```

- [ ] **Step 4: Update `scout()` to accept and forward date params**

Change signature from:

```python
def scout(manifest_path: Path = MANIFEST_PATH, dry_run: bool = False) -> Manifest:
```

to:

```python
def scout(
    manifest_path: Path = MANIFEST_PATH,
    dry_run: bool = False,
    date_from: str = DATE_FROM,
    date_to: str = DATE_TO,
) -> Manifest:
```

Update the call to `_fetch_cdx_rows()` inside `scout()`:

```python
for original_url, timestamp in _fetch_cdx_rows(session, date_from=date_from, date_to=date_to):
```

- [ ] **Step 5: Update the CLI `main()` to expose the new options**

Replace:

```python
@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH,
              show_default=True, help="Path to manifest JSON")
@click.option("--dry-run", is_flag=True, default=False, help="Do not write manifest to disk")
def main(manifest: Path, dry_run: bool) -> None:
    """Phase 0: Build a URL manifest from the Wayback Machine CDX API."""
    logging.basicConfig(level=logging.INFO)
    scout(manifest_path=manifest, dry_run=dry_run)
```

with:

```python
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
```

- [ ] **Step 6: Run all CDX scout tests**

```bash
python -m pytest tests/test_cdx_scout.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add src/cdx_scout.py tests/test_cdx_scout.py
git commit -m "feat(cdx_scout): add --from-date/--to-date CLI arguments

Replace hardcoded DATE_FROM/DATE_TO with CLI parameters (defaults
preserved). Enables incremental archive expansion without source edits:
  python src/cdx_scout.py --from-date 20080101 --to-date 20091231

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 5: CDX showthread.php URL Filter

**Files:**
- Modify: `src/cdx_scout.py`
- Test: `tests/test_cdx_scout.py`

- [ ] **Step 1: Update `test_scout_populates_manifest` to reflect new behavior**

In `tests/test_cdx_scout.py`, find `test_scout_populates_manifest`. It currently expects 2 entries (showthread + forumdisplay). After this fix, forumdisplay URLs are filtered — update the assertion:

```python
# Change:
assert len(manifest.all_entries()) == 2
# To:
assert len(manifest.all_entries()) == 1
assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1") is not None
```

- [ ] **Step 2: Run the updated test to confirm it fails with current code**

```bash
python -m pytest tests/test_cdx_scout.py::test_scout_populates_manifest -v
```

Expected: FAIL — current code stores both entries (count=2, not 1).

- [ ] **Step 3: Update `FORUM_URL` and `_KEEP_PATTERNS` in `src/cdx_scout.py`**

```python
# Change:
FORUM_URL = "www.christianguitar.org/forums/*"
_KEEP_PATTERNS = ("showthread.php", "forumdisplay.php", "/threads/", "/forumdisplay/")

# To:
FORUM_URL = "www.christianguitar.org/forums/showthread.php*"
_KEEP_PATTERNS = ("showthread.php", "/threads/")
```

Removing `forumdisplay.php` and `/forumdisplay/` from `_KEEP_PATTERNS` since the CDX URL pattern change means the API will never return those URLs for future runs.

- [ ] **Step 4: Run all CDX scout tests**

```bash
python -m pytest tests/test_cdx_scout.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Run full test suite**

```bash
python -m pytest -v
```

Expected: all 58+ tests PASS. Note the count: this is the verification that Chunk 1 changes break nothing.

- [ ] **Step 6: Commit**

```bash
git add src/cdx_scout.py tests/test_cdx_scout.py
git commit -m "feat(cdx_scout): filter CDX to showthread.php URLs only

Change CDX URL pattern from /forums/* to /forums/showthread.php*.
Eliminates ~92% of non-thread URLs (forumdisplay, member profiles,
search results) from future CDX runs. Existing manifest unaffected.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

## Chunk 2: Parser Parallelization, Incremental Mode, and Migration

### Task 6: Manifest URL Migration Script

**Files:**
- Create: `scripts/__init__.py` (empty, makes scripts a package)
- Create: `scripts/fix_manifest_urls.py`

- [ ] **Step 1: Create the scripts directory and migration script**

Create `scripts/__init__.py` as an empty file.

Create `scripts/fix_manifest_urls.py`:

```python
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
        original = entry["url"]
        fixed = html_lib.unescape(original)
        if fixed != original:
            entry["url"] = fixed
            changed += 1

    manifest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    click.echo(f"Fixed {changed} URLs ({len(data) - changed} already clean) in {manifest}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify the script runs**

```bash
python scripts/fix_manifest_urls.py --help
```

Expected output: help text showing `--manifest` option.

- [ ] **Step 3: Inspect a manifest entry before migration**

```bash
python -c "
import json
from pathlib import Path
d = json.loads(Path('/data/cgr-archive/manifest.json').read_text())
entries = list(d.values())
amp_entries = [e for e in entries if '&amp;' in e['url']]
print(f'Entries with &amp;: {len(amp_entries)} of {len(entries)}')
if amp_entries:
    print('Example before:', amp_entries[0]['url'])
"
```

- [ ] **Step 4: Run the migration**

```bash
python scripts/fix_manifest_urls.py
```

Expected: `"Fixed NNN URLs (MMM already clean) in /data/cgr-archive/manifest.json"`

- [ ] **Step 5: Verify after migration**

```bash
python -c "
import json
from pathlib import Path
d = json.loads(Path('/data/cgr-archive/manifest.json').read_text())
amp_entries = [e for e in d.values() if '&amp;' in e['url']]
print(f'Remaining &amp; entries: {len(amp_entries)} (should be 0)')
"
```

Expected: `"Remaining &amp; entries: 0"`

- [ ] **Step 6: Commit**

```bash
git add scripts/__init__.py scripts/fix_manifest_urls.py
git commit -m "feat(scripts): add manifest URL unescaping migration script

One-time idempotent script to fix &amp; → & in the live manifest.
Needed so generator produces correct href attributes in the static site.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 7: Parser URL Pre-Filter and --workers Argument

**Files:**
- Modify: `src/parser.py`
- Test: `tests/test_parser.py`

This task adds the `workers` parameter and URL pre-filter to `parse_all()`. Parallelism is wired in Task 8; here `workers` is accepted but only the serial path runs.

- [ ] **Step 1: Write two failing tests**

Add to `tests/test_parser.py`:

```python
def test_parse_all_accepts_workers_param(tmp_path: Path):
    """parse_all() should accept a workers parameter without error."""
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=1",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    counts = parse_all(manifest_path=manifest_path, db_path=tmp_path / "test.db", workers=2)
    assert counts["processed"] == 1


def test_parse_all_skips_forumdisplay_url(tmp_path: Path):
    """Entries whose URL path contains 'forumdisplay' should be skipped without parsing."""
    html_file = tmp_path / "index.html"
    _write_early_html(html_file)  # file has real posts, but URL marks it as forumdisplay

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/forumdisplay.php?f=5",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    counts = parse_all(manifest_path=manifest_path, db_path=tmp_path / "test.db")
    assert counts["skipped"] == 1
    assert counts["processed"] == 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_parser.py::test_parse_all_accepts_workers_param tests/test_parser.py::test_parse_all_skips_forumdisplay_url -v
```

Expected: both FAIL.

- [ ] **Step 3: Add the constant and update parse_all() signature and entry filtering**

At the top of `src/parser.py`, after existing constants, add:

```python
COMMIT_INTERVAL = 500

_SKIP_URL_PATTERNS: tuple[str, ...] = (
    "forumdisplay", "memberlist", "usercp", "calendar", "search.php", "faq.php",
)
```

Update `parse_all()` signature:

```python
def parse_all(
    manifest_path: Path = MANIFEST_PATH,
    db_path: Path = DB_PATH,
    error_log_path: Path = ERROR_LOG_PATH,
    workers: int = 1,
) -> dict[str, int]:
```

After the URL pre-filter block, add:

```python
pre_filter_count = len(entries)
entries = [
    e for e in entries
    if not any(p in e.url.lower() for p in _SKIP_URL_PATTERNS)
]
counts["skipped"] += pre_filter_count - len(entries)
```

Update `main()` CLI to add `--workers`:

```python
@click.option("--workers", type=int, default=1, show_default=True,
              help="Parallel HTML parse workers (1 = serial)")
def main(manifest: Path, db: Path, error_log: Path, workers: int) -> None:
    """Phase 2: Parse raw HTML snapshots into the SQLite database."""
    logging.basicConfig(level=logging.INFO)
    parse_all(manifest_path=manifest, db_path=db, error_log_path=error_log, workers=workers)
```

(The `workers` param flows through to `parse_all()` but is not yet used for parallelism — that comes in Task 8.)

- [ ] **Step 4: Run all parser tests**

```bash
python -m pytest tests/test_parser.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/parser.py tests/test_parser.py
git commit -m "feat(parser): add --workers param and URL pre-filter

Wire --workers through to parse_all() (parallelism wired in next task).
Pre-filter entries by URL pattern to skip forumdisplay, memberlist,
and other non-thread page types without touching disk.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 8: ProcessPoolExecutor Parallel Parsing

**Files:**
- Modify: `src/parser.py`
- Test: `tests/test_parser.py`

- [ ] **Step 1: Write the parallel regression test**

Add to `tests/test_parser.py`:

```python
def test_parse_all_parallel_matches_serial(tmp_path: Path):
    """parse_all with workers=2 should produce identical post counts as workers=1."""
    for i in range(1, 4):
        f = tmp_path / f"thread{i}.html"
        f.write_text(f"""<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Thread {i} - CGR Community</title>
</head><body>
<table>
  <tr><td><div id="postmenu_{i}00"><a href="member.php?u={i}">user{i}</a></div></td>
      <td><div id="post_message_{i}00">body for thread {i}</div></td></tr>
</table>
</body></html>""")

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    for i in range(1, 4):
        m.add(ManifestEntry(
            url=f"http://www.christianguitar.org/forums/showthread.php?t={i}",
            timestamp="20060101", status="success",
            local_path=str(tmp_path / f"thread{i}.html"),
        ))
    m.save()

    db_serial = tmp_path / "serial.db"
    counts_serial = parse_all(manifest_path=manifest_path, db_path=db_serial, workers=1)

    db_parallel = tmp_path / "parallel.db"
    counts_parallel = parse_all(manifest_path=manifest_path, db_path=db_parallel, workers=2)

    assert counts_serial["processed"] == counts_parallel["processed"] == 3

    with get_connection(db_serial) as s, get_connection(db_parallel) as p:
        assert (s.execute("SELECT COUNT(*) FROM posts").fetchone()[0] ==
                p.execute("SELECT COUNT(*) FROM posts").fetchone()[0])
```

- [ ] **Step 2: Run test to confirm it passes with current serial impl (baseline)**

```bash
python -m pytest tests/test_parser.py::test_parse_all_parallel_matches_serial -v
```

Expected: PASS (workers param accepted, serial path runs for both, counts match).
This establishes the correctness baseline before we add the parallel path.

- [ ] **Step 3: Add imports and module-level worker function to `src/parser.py`**

Add to the imports section:

```python
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from src.lib.models import ExtractedPage
```

Add these module-level definitions **before** `parse_all()`:

```python
@dataclass
class _ParseResult:
    local_path: str
    url: str
    timestamp: str
    page: "ExtractedPage"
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
```

Add `from typing import Iterator` to the imports if not already present.

- [ ] **Step 4: Rewrite the parse loop inside `parse_all()`**

Replace the existing `for entry in track(entries, ...)` loop (lines 46–87) with:

```python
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
        canon_id = int(hashlib.md5(result.url.encode()).hexdigest()[:8], 16)  # noqa: S324
        thread_id = insert_thread(
            conn, canonical_id=canon_id, title=page.thread_title,
            subforum_id=None, first_seen=result.timestamp, last_seen=result.timestamp,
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
```

Remove the old `try/except` structure for individual file reads — error handling is now inside `_parse_worker`.

- [ ] **Step 5: Run all parser tests**

```bash
python -m pytest tests/test_parser.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 6: Run full test suite**

```bash
python -m pytest -v
```

Expected: all tests PASS. Note final count.

- [ ] **Step 7: Commit**

```bash
git add src/parser.py tests/test_parser.py
git commit -m "perf(parser): parallel HTML parsing via ProcessPoolExecutor

Workers are module-level functions (picklable). Uses serial map()
for workers=1 (test-friendly, no subprocess overhead) and
ProcessPoolExecutor for workers>1. Batch commits every 500 records.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 9: Parser --incremental Flag

**Files:**
- Modify: `src/parser.py`
- Test: `tests/test_parser.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_parser.py`:

```python
def test_parse_all_incremental_skips_existing_urls(tmp_path: Path):
    """incremental=True should skip URLs already present in the snapshots table."""
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=555",
        timestamp="20060101", status="success", local_path=str(html_file),
    ))
    m.save()

    db_path = tmp_path / "test.db"

    # First parse — inserts the thread
    counts1 = parse_all(manifest_path=manifest_path, db_path=db_path)
    assert counts1["processed"] == 1

    # Second parse with incremental=True — skips the already-parsed URL
    counts2 = parse_all(manifest_path=manifest_path, db_path=db_path, incremental=True)
    assert counts2["processed"] == 0
    assert counts2["skipped"] >= 1

    # DB should still have exactly 1 thread (not duplicated)
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM threads").fetchone()[0] == 1
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
python -m pytest tests/test_parser.py::test_parse_all_incremental_skips_existing_urls -v
```

Expected: FAIL — `counts2["processed"] == 1` (entry is re-processed).

- [ ] **Step 3: Add `incremental` parameter and preflight query**

Update `parse_all()` signature:

```python
def parse_all(
    manifest_path: Path = MANIFEST_PATH,
    db_path: Path = DB_PATH,
    error_log_path: Path = ERROR_LOG_PATH,
    workers: int = 1,
    incremental: bool = False,
) -> dict[str, int]:
```

After the URL pre-filter block, add:

```python
if incremental and db_path.exists():
    with get_connection(db_path) as _conn:
        existing_urls = {
            r[0] for r in _conn.execute("SELECT original_url FROM snapshots").fetchall()
        }
    pre = len(entries)
    entries = [e for e in entries if e.url not in existing_urls]
    counts["skipped"] += pre - len(entries)
    log.info("Incremental: skipped %d already-parsed entries", pre - len(entries))
```

Update CLI `main()`:

```python
@click.option("--incremental", is_flag=True, default=False,
              help="Skip URLs already present in the database snapshots table")
def main(manifest: Path, db: Path, error_log: Path, workers: int, incremental: bool) -> None:
    """Phase 2: Parse raw HTML snapshots into the SQLite database."""
    logging.basicConfig(level=logging.INFO)
    parse_all(
        manifest_path=manifest, db_path=db, error_log_path=error_log,
        workers=workers, incremental=incremental,
    )
```

- [ ] **Step 4: Run all parser tests**

```bash
python -m pytest tests/test_parser.py -v
```

Expected: all 8 tests PASS.

- [ ] **Step 5: Run full test suite**

```bash
python -m pytest -v
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/parser.py tests/test_parser.py
git commit -m "feat(parser): add --incremental flag

Loads existing original_url values from snapshots table at startup and
skips manifest entries already present. Enables re-running after new
downloads without reprocessing already-parsed files.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 10: Re-Parse Workflow and Verification

This task runs the fixed pipeline on live data. No code changes — execution and verification only.

- [ ] **Step 1: Confirm downloader status**

```bash
ps aux | grep downloader | grep -v grep
```

Note whether the downloader is still running. If it is, the re-parse runs on whatever is downloaded so far; a second incremental re-parse will happen after download completes.

- [ ] **Step 2: Run the manifest migration (if not already done in Task 6 Step 4)**

```bash
python scripts/fix_manifest_urls.py
```

Expected: confirms 0 remaining `&amp;` entries.

- [ ] **Step 3: Wipe the existing database**

```bash
rm /data/cgr-archive/cgr.db
```

- [ ] **Step 4: Run the fixed parser**

```bash
python src/parser.py --workers 4 2>&1 | tee /data/cgr-archive/parser_reparse.log
```

Expected output (approximate):
- `~2,400 processed` (real threads with posts)
- `~6,300 skipped` (login walls, forumdisplay pages)
- `0 errors`

- [ ] **Step 5: Verify DB contents**

```bash
python src/status.py
```

Expected: ~2,400 threads, ~43k posts, ~2k users.

- [ ] **Step 6: Spot-check thread titles**

```bash
python -c "
import sqlite3
conn = sqlite3.connect('/data/cgr-archive/cgr.db')
rows = conn.execute('SELECT title FROM threads ORDER BY RANDOM() LIMIT 10').fetchall()
for r in rows:
    print(r[0])
"
```

Expected: real thread titles (e.g. `"CGR: Announcement: Forum open for trades"`), **not** date strings like `"03-25-2005, 02:53 PM"`.

- [ ] **Step 7: After download completes, run incremental parse**

Once `ps aux | grep downloader` shows the downloader has exited:

```bash
python src/parser.py --incremental --workers 4
```

Expected: processes only newly downloaded files, skips already-parsed URLs.

- [ ] **Step 8: Final verification**

```bash
python src/status.py
```

Confirm thread count is higher than the initial ~2,400 and all titles look correct.
