# CGRchive – Copilot Instructions

CGRchive is a data-archival pipeline that recovers ChristianGuitar.org forum content from the Wayback Machine and publishes it as a static site.

## Commands

```bash
# Run full test suite (with coverage)
pytest

# Run a single test
pytest tests/test_parser.py::test_parse_all_inserts_posts

# Lint
ruff check src tests

# Install (including dev deps)
pip install -e ".[dev]"
```

## Pipeline Architecture

The pipeline runs in five sequential phases. Each phase lives in its own top-level module under `src/` and exposes a Click CLI (`main()`) plus a pure, testable core function:

| Phase | Module | Core function | Description |
|-------|--------|---------------|-------------|
| 0 | `src/cdx_scout.py` | `scout()` | Query Wayback CDX API → write `manifest.json` |
| 1 | `src/downloader.py` | `download_pending()` | Fetch raw HTML snapshots to disk |
| 2 | `src/parser.py` | `parse_all()` | Parse HTML → SQLite (`cgr.db`) |
| 3 | `src/deduplicator.py` | `deduplicate()` | Mark duplicate posts (`is_duplicate=1`) |
| 4 | `src/generator.py` | `generate()` | Render Jinja2 templates → `docs/` (GitHub Pages) |

`src/status.py` provides a Rich dashboard over all phases.

## Library Layer (`src/lib/`)

- **`models.py`** — all shared dataclasses: `Snapshot`, `Thread`, `Post`, `User`, `Subforum`, `Attachment`, `UrlAlias`, `ExtractedPage`, `ExtractedPost`. The `Extracted*` types are transient (parsing only); the rest map directly to DB tables.
- **`db.py`** — `get_connection()` context manager (commits on clean exit, rolls back on error), `create_schema()`, and one `insert_*` function per table. Always use `get_connection()` rather than opening SQLite directly.
- **`manifest.py`** — `Manifest` class backed by `manifest.json`. Tracks per-URL state: `pending → success | failed | skipped`. Use `manifest.save()` periodically; the downloader does this every 50 completions to handle interruption.
- **`platform.py`** — `detect_platform(html)` returns `"vbulletin_early" | "vbulletin_late" | "movabletype" | "unknown"`. Detection order: `<meta name="generator">` → structural CSS class fallbacks.
- **`extractors/`** — one module per platform (`vbulletin_early`, `vbulletin_late`, `movabletype`), each exporting `extract(html, source_url) -> ExtractedPage`. The `__init__.py` dispatcher (`extract_page()`) calls `detect_platform()` and routes accordingly.

## Key Conventions

**CLI vs. core function separation**  
Every phase script (`cdx_scout.py`, `downloader.py`, etc.) has a `main()` Click command that delegates to a testable core function (e.g., `parse_all()`). Tests always call the core function directly, never `click.testing.CliRunner`.

**Worker picklability**  
`parser.py` uses `ProcessPoolExecutor`. Worker functions (`_parse_worker`) must be module-level (not lambdas or closures) to be picklable. Pass only plain types (strings, ints) as arguments.

**Deduplication strategy**  
Posts are never deleted. Phase 3 hashes `(thread_title, subforum_name, username, normalized_body_text)` with SHA-256 and sets `is_duplicate=1` on all but the earliest snapshot version. All queries on the public site filter `WHERE is_duplicate = 0`.

**Placeholder `canonical_id`**  
Phase 2 assigns `canonical_id` to threads using an MD5 hash of the URL — this is explicitly temporary. Phase 3 is meant to reconcile true canonical IDs. Do not treat these hashed values as stable.

**Platform detection version boundary**  
vBulletin `< 3.6` → `vbulletin_early`; `>= 3.6` → `vbulletin_late`. The version split is in `platform.py` and the extractors have different DOM structures — keep them separate.

**Static site output**  
Generator writes to `docs/` (GitHub Pages root). The `--target github-pages` flag sets `root_path="/"` for absolute asset paths; `--target local` uses relative paths. Templates receive `root_path` and must use it consistently.

**Data paths**  
Runtime data (`manifest.json`, `cgr.db`, `raw/`) defaults to `/data/cgr-archive/`. All path constants are overridable via CLI flags. Tests use `tmp_path` fixtures and never touch the live data directory.

## Testing Conventions

- `tests/conftest.py` provides two shared fixtures:
  - `tmp_db` — in-memory SQLite connection with the full CGR schema applied
  - `fixture_dir` — `Path` to `tests/fixtures/`
- HTML fixtures live under `tests/fixtures/{platform}/` and contain minimal but structurally correct forum HTML.
- Use `responses` (from the `responses` library) to mock HTTP calls in unit tests; integration tests in `tests/integration/` may hit real URLs.
