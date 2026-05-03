# CGRchive — Forum Extractor Design

**Date:** 2026-05-03
**Source:** christianguitar.org/forums/
**Scope:** Wayback Machine snapshots, 2004–2016

---

## Overview

A five-phase Python pipeline that downloads archived snapshots of the defunct
ChristianGuitar.org forums from the Wayback Machine, parses them into a
structured SQLite database, deduplicates content across platform migrations,
and generates a static browseable site with full-text search deployable to
GitHub Pages or served locally.

---

## Priority Subforums

The following subforums are treated as first-class: their thread listing pages
are pinned to the top of the landing page and are the first targets for the
CDX scout and download phases.

- Cheap Post Forum (CPF) — highest priority
- Journals
- Theology
- Prayer Requests
- Testimonies/Sharing
- Philosophy
- Current Events

All other subforums are captured but treated as secondary.

---

## Known Complications

- **Hack/revert:** The site was hacked at least once and reverted to a prior
  snapshot, causing some posts to be lost and some URLs to shift.
- **CPF deletion:** The CPF was deleted and recreated at least once. The two
  incarnations are treated as distinct subforums with separate `canonical_id`s
  but are linked in the schema.
- **Platform migrations:** The site ran on multiple platforms (vBulletin
  versions and MoveableType) across the archive window, producing different
  HTML structures. Each platform era has its own parser.
- **URL changes:** Thread and post URLs changed across migrations. All raw URLs
  are preserved in `url_aliases` and mapped to a `canonical_thread_id`.

---

## Architecture

Five sequential phases, each a standalone Python script under `src/`. Each
reads from the prior phase's output and writes to a well-defined location.
Any phase can be rerun independently without rerunning earlier phases.

```
Phase 0 — cdx_scout.py      CDX API → URL manifest + stats
Phase 1 — downloader.py     Manifest → raw HTML snapshots on disk
Phase 2 — parser.py         Raw HTML → SQLite database
Phase 3 — deduplicator.py   SQLite → reconciled canonical threads/posts
Phase 4 — generator.py      SQLite → static HTML + Pagefind index
```

---

## Directory Layout

```
/data/cgr-archive/
├── raw/          # raw snapshots from wayback-machine-downloader
├── cgr.db        # SQLite — source of truth
└── site/         # generated static site

~/CGRchive/       # this repo
├── docs/         # symlink → /data/cgr-archive/site  (GitHub Pages root)
├── data/         # symlink → /data/cgr-archive
└── src/          # phase scripts + shared library
```

---

## Database Schema

```sql
CREATE TABLE snapshots (
    id               INTEGER PRIMARY KEY,
    wayback_url      TEXT NOT NULL,
    original_url     TEXT NOT NULL,
    crawl_timestamp  TEXT NOT NULL,
    platform_hint    TEXT            -- 'vbulletin_early', 'vbulletin_late', 'movabletype', 'unknown'
);

CREATE TABLE subforums (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    canonical_id INTEGER NOT NULL,
    notes        TEXT
);

CREATE TABLE threads (
    id           INTEGER PRIMARY KEY,
    canonical_id INTEGER NOT NULL,
    subforum_id  INTEGER REFERENCES subforums(id),
    title        TEXT NOT NULL,
    first_seen   TEXT,
    last_seen    TEXT
);

CREATE TABLE posts (
    id          INTEGER PRIMARY KEY,
    thread_id   INTEGER REFERENCES threads(id),
    user_id     INTEGER REFERENCES users(id),
    body_html   TEXT,
    body_text   TEXT,
    posted_at   TEXT,
    snapshot_id INTEGER REFERENCES snapshots(id)
);

CREATE TABLE users (
    id       INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE
);

CREATE TABLE attachments (
    id           INTEGER PRIMARY KEY,
    post_id      INTEGER REFERENCES posts(id),
    original_url TEXT,
    local_path   TEXT,
    mime_type    TEXT
);

CREATE TABLE url_aliases (
    id                 INTEGER PRIMARY KEY,
    raw_url            TEXT NOT NULL,
    canonical_thread_id INTEGER REFERENCES threads(id),
    reason             TEXT   -- 'migration', 'cpf_recreation', 'manual_override'
);
```

---

## Parsing Strategy

The parser detects the platform that generated each page (via CSS class
signatures, meta tags, or structural markers) and routes to the appropriate
extractor function. The parser is a dispatcher — adding support for a new
layout means adding one new extractor, not modifying existing ones.

Duplicate detection runs on a hash of
`(thread_title, subforum_name, post_author, body_text_whitespace_normalized)`. Matches are
marked as duplicates in the DB and excluded from site generation, but never
deleted. Where two snapshots contain genuinely different versions of the same
post (pre/post hack), both are retained and flagged on the thread page.

---

## Static Site Structure

```
site/
├── index.html                        # landing page — subforum directory
├── search.html                       # full-text search (Pagefind)
├── subforums/
│   ├── cheap-post-forum/
│   │   ├── index.html                # thread listing (paginated)
│   │   └── threads/
│   │       └── {canonical_id}.html  # full thread with all posts
│   ├── journals/
│   └── ...
└── pagefind/                         # auto-generated Pagefind index
```

Each thread page carries `data-pagefind-filter="subforum:<Name>"` so Pagefind
can filter search results by subforum without a backend. Priority subforums
are pinned to the top of the landing page.

The generator always writes to `/data/cgr-archive/site/` (accessible as `data/site/`
via the repo symlink, and as `docs/` for GitHub Pages). A flag at generation time
controls how internal links are constructed:
- `--target github-pages` → root-relative paths (`/subforums/...`)
- `--target local` → relative paths (`../subforums/...`), serve with `python -m http.server`

---

## Error Handling & Resilience

**Download phase:**
- Rate limiting flags passed to `wayback-machine-downloader` to avoid blocks
- A JSON manifest tracks every URL: `pending | success | failed | skipped`
- Failed URLs are retried up to 3 times with exponential backoff, then written
  to `failed_urls.log`
- Rerunning skips already-successful URLs via the manifest

**Parse phase:**
- Each file is parsed in isolation; failures are caught, logged to
  `parse_errors.log` with file path and exception, and skipped without
  aborting the run
- Low-confidence platform detections are flagged for review

**Deduplication phase:**
- All decisions logged with reason (`url_alias`, `content_hash_match`,
  `manual_override`)
- Duplicates are marked, never deleted

**General:**
- Every phase emits a completion summary: records processed / skipped / failed
- `src/status.py` reads all logs and prints a pipeline health dashboard

---

## Testing

**Parser tests:** A fixture library of saved HTML pages, one per platform
variant. Each fixture has a corresponding expected-output JSON. Tests assert
the correct extractor produces the correct structured data.

**Deduplication tests:** Unit tests over synthetic data covering known tricky
cases: same thread at two URLs, CPF pre/post deletion, whitespace-only
differences, genuine pre/post-hack divergence.

**Integration test:** A small real subset (one subforum, a handful of threads)
runs all five phases end-to-end. Asserts generated HTML exists, Pagefind
completes, and a known thread appears in the search index.

**Not tested:** The download phase (thin wrapper over an external tool) and
visual site output (reviewed manually).
