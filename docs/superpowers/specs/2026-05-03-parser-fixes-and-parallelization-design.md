# Parser Fixes, Parallelization, and CDX Improvements Design

**Date:** 2026-05-03  
**Status:** Approved  
**Branch:** `feature/pipeline-implementation`

---

## Problem Statement

After the first live run of the CGRchive pipeline against 2005–2007 Wayback Machine archives, three data quality bugs, one performance bottleneck, and two usability gaps were identified:

1. **Wrong thread titles** — `vbulletin_early.py` extracts titles from `class_="thead"` elements, which contain date strings rather than thread titles.
2. **Login-wall junk stored** — The parser's skip condition (`if not page.thread_title and not page.posts`) does not filter pages that have a non-empty title ("CGR Community") but zero posts. Of ~8,736 parsed files, ~5,937 are useless login-wall redirects.
3. **HTML-encoded URLs** — The CDX API returns `&amp;` in URLs. These are stored as-is in the manifest. While the Wayback Machine resolves them correctly for downloading, they cause incorrect deduplication (same logical URL appears as two distinct strings) and would produce malformed `href` attributes in the generated static site.
4. **Parser performance** — BeautifulSoup parsing is CPU-bound and runs single-threaded. With ~32,000 files to process, this is unnecessarily slow.
5. **Hardcoded CDX date range** — `DATE_FROM` and `DATE_TO` are module-level constants in `cdx_scout.py`, making it impossible to run the scout for new time periods without editing source code.
6. **CDX targets all URL types** — The CDX scout captures index pages, member profiles, search results, and other non-thread pages (~92% of results), wasting download bandwidth and storage.

---

## Scope

Changes are limited to:
- `src/lib/extractors/vbulletin_early.py`
- `src/parser.py`
- `src/cdx_scout.py`
- `scripts/fix_manifest_urls.py` (one-time migration)
- Corresponding test fixtures/cases

The downloader already runs in parallel via `ThreadPoolExecutor(max_workers=3)` with a `--workers N` CLI flag — no changes needed there. The deduplicator, generator, and all other post-parse pipeline stages are not broken and require no changes.

---

## Design

### Fix 1 — vbulletin_early Title Extraction

**File:** `src/lib/extractors/vbulletin_early.py`

Replace the `class_="thead"` title extraction with the same `<title>` tag approach used by `vbulletin_late.py`:

```python
# Before
thead = soup.find(class_="thead")
if thead:
    title = _text(thead)
if not title:
    title = _text(soup.find("title"))

# After
title = _text(soup.find("title")).split(" - ")[0].strip()
```

**Rationale:** The page `<title>` tag consistently contains `"CGR: <thread title> - CGR Community"` for real thread pages. Splitting on `" - "` and taking the first segment yields the clean thread title. Login-wall pages have `"CGR Community"` as the full title — these are caught by Fix 2.

**Test impact:** Update `vbulletin_early` test fixture to assert correct title extraction from `<title>` tag rather than thead content.

---

### Fix 2 — Skip Pages With No Posts

**File:** `src/parser.py`

Change the skip condition from:

```python
if not page.thread_title and not page.posts:
    counts["skipped"] += 1
    continue
```

to:

```python
if not page.posts:
    counts["skipped"] += 1
    continue
```

**Rationale:** Any page without extractable posts has no archival value. This single condition correctly handles: login-wall redirects (no posts), `forumdisplay` index pages (no posts), member profile pages (no posts), and any other non-thread page type.

---

### Fix 3 — HTML-Unescape URLs in CDX Scout

**File:** `src/cdx_scout.py`

When reading rows from the CDX API response, apply `html.unescape()` to each URL field before writing to the manifest:

```python
import html as html_lib

# CDX rows are [original_url, timestamp, statuscode, mimetype] — URL is row[0]
url = html_lib.unescape(row[0])
```

**Rationale:** The CDX API returns HTML-encoded URLs (e.g., `showthread.php?t=1234&amp;page=2`). The downloader uses these manifest URLs as-is when constructing Wayback Machine request URLs. In practice, the Wayback Machine URL-decodes query strings before resolving, so the existing 8,736 downloaded files are correct — no remediation of the current manifest or downloaded content is needed. However, storing `&amp;`-encoded URLs causes incorrect deduplication (the same logical URL appears as two distinct strings) and produces confusing entries in the DB. The fix ensures clean URLs for all future CDX runs.

**Scope:** Only affects future CDX runs (new time periods). The existing 2005–2007 manifest is **not retroactively updated** and the already-downloaded files are considered correct.

---

### Fix 4 — CDX Scout showthread.php Filter

**File:** `src/cdx_scout.py`

Change the CDX URL pattern from:

```
www.christianguitar.org/forums/*
```

to:

```
www.christianguitar.org/forums/showthread.php*
```

**Rationale:** Forum index pages (`forumdisplay.php`), member profiles (`member.php`), search results (`search.php`), and other non-thread pages constitute ~92% of the current 32,270-URL manifest but yield zero useful data. Filtering to `showthread.php*` eliminates this waste for all future CDX runs (2008 and beyond).

**Scope:** Forward-looking only. The existing 2005–2007 manifest and ongoing download are unaffected.

---

### Fix 5 — Parser Parallelization

**File:** `src/parser.py`

Restructure the parser into two stages to enable CPU-parallel HTML parsing:

#### Stage 1: Parse (parallel)

A `ProcessPoolExecutor` pool (default: `os.cpu_count()` workers, overridable via `--workers N`) processes HTML files. Each worker:
1. URL pre-filters: skip if URL path contains any of `forumdisplay`, `memberlist`, `usercp`, `calendar`, `search.php`, `faq.php` — no disk I/O needed
2. Reads the HTML file from disk
3. Calls `extract_page(html, url)` → returns `(ManifestEntry, ExtractedPage, platform_hint)`

Workers return small picklable results (dataclasses only — no BeautifulSoup objects). `ManifestEntry` and `ExtractedPage` are pre-existing dataclasses from `src/lib/manifest.py` and `src/lib/models.py` respectively; no new types are introduced. `platform_hint` is a string (e.g., `"vbulletin_early"`) already produced by the pre-existing `extract_page(html: str, source_url: str) -> tuple[ExtractedPage, str]` dispatcher in `src/lib/extractors/__init__.py`; the return type is confirmed picklable and the signature is unchanged. The `platform_hint` string is stored in the `snapshots` table by the existing `insert_snapshot()` call.

#### Stage 2: Insert (serial)

The main thread collects results from the pool via a generator, skips zero-post results (Fix 2), and inserts to SQLite. Commits every 500 records to provide intermediate DB visibility and protect against mid-run crashes.

#### SQLite WAL Mode

Enable WAL (Write-Ahead Logging) on DB open:

```python
conn.execute("PRAGMA journal_mode=WAL")
```

This allows concurrent readers (e.g., `status.py`) while the parser writes, and improves write throughput.

#### `--incremental` Flag

When `--incremental` is passed, the parser loads all `original_url` values already present in the `snapshots` table into a set at startup, then skips any manifest entry whose URL is already in that set. This enables re-running the parser after new downloads complete without reprocessing already-parsed files.

```
python src/parser.py --incremental
```

---

## Post-Fix Workflow

1. **Wipe existing DB:** `rm /data/cgr-archive/cgr.db`
2. **Run fixed parser** on current ~8,736 downloaded files:
   ```
   python src/parser.py --workers 4
   ```
3. **Verify counts** with `python src/status.py` — expect ~2,400 real threads with correct titles, ~43k posts
4. **Leave downloader running** (unaffected)
5. **After download completes:** run incrementally:
   ```
   python src/parser.py --incremental --workers 4
   ```

---

## Error Handling

- Workers catch all exceptions per file and return a sentinel result; the main thread logs errors to `/data/cgr-archive/parse_errors.log` (same path used by the existing serial parser)
- Batch commits ensure partial progress is preserved on crash
- `--incremental` uses a read-only preflight query — safe to run concurrently with an in-progress download

---

## Testing

- **`vbulletin_early` unit test:** Update title fixture to assert `<title>`-based extraction
- **Parser unit test:** Add test that a page with zero posts is skipped
- **Parser unit test:** Add test that `--incremental` skips already-present URLs
- **Integration test:** Verify end-to-end output with parallel parser (run with `--workers 4`; result must match a serial baseline produced by `--workers 1`)
- **Fix 6 migration:** No automated test needed — it's a one-time idempotent script; verify manually by inspecting one manifest entry before/after
- **Fix 7 CDX args:** Add unit test that `scout()` passes `date_from`/`date_to` parameters through to the CDX API request params

---

### Fix 6 — Retroactive Manifest URL-Unescaping

**File:** `scripts/fix_manifest_urls.py` (new one-time migration script)

Load the existing manifest JSON, apply `html.unescape()` to the `url` field of every entry, and write it back to disk. Run once against `/data/cgr-archive/manifest.json` before the next CDX run or re-parse.

```python
import html as html_lib
import json
from pathlib import Path

manifest_path = Path("/data/cgr-archive/manifest.json")
data = json.loads(manifest_path.read_text())
for key, entry in data.items():
    entry["url"] = html_lib.unescape(entry["url"])
manifest_path.write_text(json.dumps(data, indent=2))
```

This is a safe idempotent operation — `html.unescape()` on an already-clean URL is a no-op. The already-downloaded HTML files on disk are unaffected (their content is correct; only the metadata URL string in the manifest needs fixing).

**Why this matters for the generator:** When the static site is built, thread pages will have `<a href="...?t=123&amp;page=2">` — browsers treat `&amp;` in `href` as the literal text `&amp;` rather than `&`, producing broken links. Fixing the manifest now ensures clean URLs flow through to the DB and generator.

---

### Fix 7 — CDX Scout Date Range CLI Arguments

**File:** `src/cdx_scout.py`

Replace hardcoded `DATE_FROM` and `DATE_TO` module constants with CLI arguments that default to the current 2005–2007 range:

```python
@click.command()
@click.option("--from-date", default="20050101", show_default=True, help="CDX from date (YYYYMMDD)")
@click.option("--to-date", default="20071231", show_default=True, help="CDX to date (YYYYMMDD)")
@click.option("--manifest", ...)
def main(from_date: str, to_date: str, manifest: Path, ...) -> None:
    scout(manifest_path=manifest, date_from=from_date, date_to=to_date, ...)
```

The `scout()` function receives `date_from` and `date_to` as parameters. The module-level constants become the CLI defaults only. This enables incremental expansion of the archive without editing source:

```
python src/cdx_scout.py --from-date 20080101 --to-date 20091231
```

**No change to manifest merging logic** — the manifest file is append-friendly; re-running the scout with a new date range adds new entries without overwriting existing ones (existing URL keys are preserved by the `Manifest.add()` method's skip-if-present logic).

No new testing frameworks introduced; all existing `pytest` patterns apply.

---

## Out of Scope

- Changes to deduplicator, generator, or any post-parse phase (not broken, no changes needed)
- Downloader parallelization (already parallel via `ThreadPoolExecutor`; tune with existing `--workers` flag at runtime)
