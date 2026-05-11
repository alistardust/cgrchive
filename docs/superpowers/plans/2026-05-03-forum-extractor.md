# CGRchive Forum Extractor Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a five-phase Python pipeline that downloads, parses, deduplicates, and publishes ChristianGuitar.org forum archive snapshots (2004–2016) as a searchable static site deployable to GitHub Pages.

**Architecture:** Sequential phases — CDX scout writes a URL manifest, downloader fetches raw HTML from the Wayback Machine into `/data/cgr-archive/raw/`, parser extracts structured data into SQLite at `/data/cgr-archive/cgr.db`, deduplicator reconciles duplicates across platform migrations, and generator builds a static site with Pagefind full-text search written directly to `docs/`. Each phase is a standalone CLI script that can be rerun independently.

**Tech Stack:** Python 3.11+, Beautiful Soup 4 + lxml, SQLite (stdlib), Jinja2, Click, Rich, Requests; Pagefind (Node.js CLI) for search indexing; pytest + responses for tests.

---

## Notes on Directory Layout

The spec originally proposed making `docs/` a symlink to `/data/cgr-archive/site/`. This plan uses `docs/` as a **real directory** — GitHub Pages does not follow directory symlinks for deployments, and `docs/` already contains committed spec/plan files. The generator writes directly to `docs/`. A `data/` symlink to `/data/cgr-archive/` is created for convenient access to raw downloads and the database from within the repo.

```
/data/cgr-archive/
├── raw/               # raw HTML snapshots from downloader
├── cgr.db             # SQLite database — source of truth
└── manifest.json      # download progress manifest

~/CGRchive/            # this repo
├── data -> /data/cgr-archive/    # symlink (convenience)
├── docs/              # GitHub Pages root (real directory, generator writes here)
│   └── superpowers/specs/ + plans/   # design docs (already committed)
├── src/
│   ├── cdx_scout.py
│   ├── downloader.py
│   ├── parser.py
│   ├── deduplicator.py
│   ├── generator.py
│   ├── status.py
│   ├── templates/
│   │   ├── base.html
│   │   ├── index.html
│   │   ├── subforum.html
│   │   ├── thread.html
│   │   └── search.html
│   └── lib/
│       ├── __init__.py
│       ├── models.py
│       ├── db.py
│       ├── manifest.py
│       ├── platform.py
│       └── extractors/
│           ├── __init__.py      # dispatcher
│           ├── vbulletin_early.py
│           ├── vbulletin_late.py
│           └── movabletype.py
└── tests/
    ├── conftest.py
    ├── fixtures/
    │   ├── vbulletin_early/
    │   │   ├── thread_page.html
    │   │   └── thread_page_expected.json
    │   ├── vbulletin_late/
    │   │   ├── thread_page.html
    │   │   └── thread_page_expected.json
    │   └── movabletype/
    │       ├── thread_page.html
    │       └── thread_page_expected.json
    ├── test_models.py
    ├── test_db.py
    ├── test_manifest.py
    ├── test_cdx_scout.py
    ├── test_downloader.py
    ├── test_platform.py
    ├── test_extractor_vbulletin_early.py
    ├── test_extractor_vbulletin_late.py
    ├── test_extractor_movabletype.py
    ├── test_deduplicator.py
    ├── test_generator.py
    └── integration/
        ├── __init__.py
        └── test_pipeline.py
```

---

## Chunk 1: Project Scaffolding

### Task 1: pyproject.toml and dependencies

**Files:**
- Create: `pyproject.toml`

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "cgrchive"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "requests>=2.31",
    "beautifulsoup4>=4.12",
    "lxml>=5.0",
    "jinja2>=3.1",
    "click>=8.1",
    "rich>=13.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
    "responses>=0.25",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--cov=src --cov-report=term-missing"

[tool.ruff.lint]
select = ["E", "W", "F", "I", "N", "B", "C4", "UP"]
```

- [ ] **Step 2: Install dependencies**

```bash
pip install -e ".[dev]"
```

Expected: clean install. Verify: `python -c "import bs4, jinja2, click, rich, requests"` exits 0.

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "chore: add pyproject.toml with runtime and dev dependencies"
```

---

### Task 2: Directory structure, symlinks, gitignore, and test config

**Files:**
- Create: `src/__init__.py`
- Create: `src/lib/__init__.py`
- Create: `src/lib/extractors/__init__.py` (empty placeholder — replaced in Chunk 5)
- Create: `tests/__init__.py`
- Create: `tests/integration/__init__.py`
- Create: `tests/conftest.py`
- Modify: `.gitignore`
- Create: `data` symlink → `/data/cgr-archive/`

- [ ] **Step 1: Create directory structure**

```bash
mkdir -p src/lib/extractors src/templates
mkdir -p tests/fixtures/vbulletin_early tests/fixtures/vbulletin_late tests/fixtures/movabletype
mkdir -p tests/integration
touch src/__init__.py src/lib/__init__.py src/lib/extractors/__init__.py
touch tests/__init__.py tests/integration/__init__.py
```

- [ ] **Step 2: Create `data/` symlink**

```bash
ln -sf /data/cgr-archive data
```

- [ ] **Step 3: Write `.gitignore`**

```
# Python
__pycache__/
*.py[cod]
*.egg-info/
.venv/
dist/
.coverage
htmlcov/

# Local data partition (too large to commit)
/data
```

- [ ] **Step 4: Create `tests/conftest.py`**

```python
"""Shared pytest fixtures for CGRchive tests."""
from pathlib import Path

import pytest

from src.lib.db import create_schema, get_connection


@pytest.fixture
def tmp_db(tmp_path: Path):
    """Open SQLite connection with CGR schema applied, closed after test."""
    db_path = tmp_path / "test.db"
    with get_connection(db_path) as conn:
        create_schema(conn)
        yield conn


@pytest.fixture
def fixture_dir() -> Path:
    return Path(__file__).parent / "fixtures"
```

- [ ] **Step 5: Verify test runner collects with no errors**

```bash
pytest --co -q 2>&1 | head -5
```

Expected: `no tests ran` or collection output. No import errors.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: scaffold project structure, symlinks, and test infrastructure"
```

---

## Chunk 2: Shared Library — Models, DB, Manifest

### Task 3: Data models

**Files:**
- Create: `src/lib/models.py`
- Create: `tests/test_models.py`

- [ ] **Step 1: Write failing tests — create `tests/test_models.py`**

```python
"""Tests for CGRchive data models."""
from src.lib.models import (
    Snapshot, Subforum, Thread, Post, User, Attachment, UrlAlias,
    ExtractedPost, ExtractedPage,
)


def test_snapshot_defaults():
    s = Snapshot(wayback_url="http://web.archive.org/web/20060101/http://example.com",
                 original_url="http://example.com", crawl_timestamp="20060101")
    assert s.id is None
    assert s.platform_hint is None


def test_post_defaults():
    p = Post(thread_id=1, user_id=1, body_html="<p>hi</p>", body_text="hi")
    assert p.id is None
    assert p.is_duplicate is False


def test_url_alias_reason():
    alias = UrlAlias(raw_url="http://old-url", reason="migration")
    assert alias.reason == "migration"


def test_extracted_page_defaults():
    page = ExtractedPage(thread_title="My Thread")
    assert page.posts == []
    assert page.subforum_name is None
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_models.py -v
```

Expected: `ImportError: cannot import name 'Snapshot' from 'src.lib.models'`

- [ ] **Step 3: Implement `src/lib/models.py`**

```python
"""Data models for the CGRchive pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PlatformHint = Literal["vbulletin_early", "vbulletin_late", "movabletype", "unknown"]
UrlAliasReason = Literal["migration", "cpf_recreation", "manual_override"]


@dataclass
class Snapshot:
    wayback_url: str
    original_url: str
    crawl_timestamp: str
    platform_hint: PlatformHint | None = None
    id: int | None = None


@dataclass
class Subforum:
    name: str
    canonical_id: int
    notes: str | None = None
    id: int | None = None


@dataclass
class Thread:
    canonical_id: int
    title: str
    subforum_id: int | None = None
    first_seen: str | None = None
    last_seen: str | None = None
    id: int | None = None


@dataclass
class Post:
    thread_id: int
    user_id: int
    body_html: str
    body_text: str
    posted_at: str | None = None
    snapshot_id: int | None = None
    is_duplicate: bool = False
    id: int | None = None


@dataclass
class User:
    username: str
    id: int | None = None


@dataclass
class Attachment:
    post_id: int
    original_url: str | None = None
    local_path: str | None = None
    mime_type: str | None = None
    id: int | None = None


@dataclass
class UrlAlias:
    raw_url: str
    canonical_thread_id: int | None = None
    reason: UrlAliasReason | None = None
    id: int | None = None


@dataclass
class ExtractedPost:
    username: str
    body_html: str
    body_text: str
    posted_at: str | None = None


@dataclass
class ExtractedPage:
    thread_title: str
    posts: list[ExtractedPost] = field(default_factory=list)
    subforum_name: str | None = None
```

- [ ] **Step 4: Run — confirm 4 tests PASS**

```bash
pytest tests/test_models.py -v
```

- [ ] **Step 5: Commit**

```bash
git add src/lib/models.py tests/test_models.py
git commit -m "feat: add data models for pipeline entities"
```

---

### Task 4: Database layer

**Files:**
- Create: `src/lib/db.py`
- Create: `tests/test_db.py`

- [ ] **Step 1: Write failing tests — create `tests/test_db.py`**

```python
"""Tests for the SQLite database layer."""
import sqlite3
from pathlib import Path

from src.lib.db import (
    create_schema, get_connection,
    insert_user, insert_subforum, insert_thread, insert_post, insert_snapshot,
)


def test_create_schema_creates_all_tables(tmp_path: Path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    create_schema(conn)
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = {row[0] for row in cursor.fetchall()}
    conn.close()
    assert {"snapshots", "subforums", "threads", "posts", "users", "attachments", "url_aliases"} == tables


def test_insert_user_returns_id(tmp_db):
    uid = insert_user(tmp_db, "alice")
    assert isinstance(uid, int) and uid > 0


def test_insert_user_deduplicates(tmp_db):
    assert insert_user(tmp_db, "alice") == insert_user(tmp_db, "alice")


def test_insert_subforum_and_thread(tmp_db):
    sf_id = insert_subforum(tmp_db, "Cheap Post Forum", canonical_id=1)
    t_id = insert_thread(tmp_db, canonical_id=100, title="First thread", subforum_id=sf_id)
    row = tmp_db.execute("SELECT title FROM threads WHERE id=?", (t_id,)).fetchone()
    assert row["title"] == "First thread"


def test_insert_post(tmp_db):
    sf_id = insert_subforum(tmp_db, "CPF", canonical_id=1)
    t_id = insert_thread(tmp_db, canonical_id=100, title="Thread", subforum_id=sf_id)
    u_id = insert_user(tmp_db, "alice")
    s_id = insert_snapshot(tmp_db,
                           wayback_url="http://web.archive.org/web/20060101/http://cgr.org/t1",
                           original_url="http://cgr.org/t1", crawl_timestamp="20060101")
    p_id = insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                       body_html="<p>hi</p>", body_text="hi", snapshot_id=s_id)
    assert isinstance(p_id, int)


def test_get_connection_context_manager(tmp_path: Path):
    db_path = tmp_path / "ctx.db"
    with get_connection(db_path) as conn:
        create_schema(conn)
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert len(rows) >= 7
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_db.py -v
```

- [ ] **Step 3: Implement `src/lib/db.py`**

```python
"""SQLite database layer for the CGRchive pipeline."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

_SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS snapshots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    wayback_url      TEXT NOT NULL UNIQUE,
    original_url     TEXT NOT NULL,
    crawl_timestamp  TEXT NOT NULL,
    platform_hint    TEXT
);

CREATE TABLE IF NOT EXISTS subforums (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    canonical_id INTEGER NOT NULL,
    notes        TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS threads (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id INTEGER NOT NULL,
    subforum_id  INTEGER REFERENCES subforums(id),
    title        TEXT NOT NULL,
    first_seen   TEXT,
    last_seen    TEXT
);

CREATE TABLE IF NOT EXISTS posts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id    INTEGER REFERENCES threads(id),
    user_id      INTEGER REFERENCES users(id),
    body_html    TEXT,
    body_text    TEXT,
    posted_at    TEXT,
    snapshot_id  INTEGER REFERENCES snapshots(id),
    is_duplicate INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attachments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id      INTEGER REFERENCES posts(id),
    original_url TEXT,
    local_path   TEXT,
    mime_type    TEXT
);

CREATE TABLE IF NOT EXISTS url_aliases (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_url             TEXT NOT NULL UNIQUE,
    canonical_thread_id INTEGER REFERENCES threads(id),
    reason              TEXT
);
"""


def create_schema(conn: sqlite3.Connection) -> None:
    """Apply the CGR schema to an open connection."""
    conn.executescript(_SCHEMA_SQL)
    conn.commit()


@contextmanager
def get_connection(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    """Yield a configured SQLite connection; commit on clean exit, rollback on error."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def insert_user(conn: sqlite3.Connection, username: str) -> int:
    conn.execute("INSERT OR IGNORE INTO users (username) VALUES (?)", (username,))
    return conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()["id"]


def insert_subforum(conn: sqlite3.Connection, name: str, canonical_id: int,
                    notes: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO subforums (name, canonical_id, notes) VALUES (?, ?, ?)",
        (name, canonical_id, notes),
    )
    return cur.lastrowid


def insert_thread(conn: sqlite3.Connection, canonical_id: int, title: str,
                  subforum_id: int | None = None, first_seen: str | None = None,
                  last_seen: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO threads (canonical_id, title, subforum_id, first_seen, last_seen) VALUES (?,?,?,?,?)",
        (canonical_id, title, subforum_id, first_seen, last_seen),
    )
    return cur.lastrowid


def insert_snapshot(conn: sqlite3.Connection, wayback_url: str, original_url: str,
                    crawl_timestamp: str, platform_hint: str | None = None) -> int:
    conn.execute(
        "INSERT OR IGNORE INTO snapshots (wayback_url, original_url, crawl_timestamp, platform_hint) VALUES (?,?,?,?)",
        (wayback_url, original_url, crawl_timestamp, platform_hint),
    )
    return conn.execute("SELECT id FROM snapshots WHERE wayback_url=?", (wayback_url,)).fetchone()["id"]


def insert_post(conn: sqlite3.Connection, thread_id: int, user_id: int,
                body_html: str, body_text: str, posted_at: str | None = None,
                snapshot_id: int | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO posts (thread_id, user_id, body_html, body_text, posted_at, snapshot_id) VALUES (?,?,?,?,?,?)",
        (thread_id, user_id, body_html, body_text, posted_at, snapshot_id),
    )
    return cur.lastrowid
```

- [ ] **Step 4: Run — confirm 6 tests PASS**

```bash
pytest tests/test_db.py -v
```

- [ ] **Step 5: Commit**

```bash
git add src/lib/db.py tests/test_db.py
git commit -m "feat: add SQLite schema and insert helpers"
```

---

### Task 5: URL manifest

**Files:**
- Create: `src/lib/manifest.py`
- Create: `tests/test_manifest.py`

- [ ] **Step 1: Write failing tests — create `tests/test_manifest.py`**

```python
"""Tests for the URL manifest."""
from pathlib import Path

from src.lib.manifest import Manifest, ManifestEntry


def test_add_and_get(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://example.com/t/1", timestamp="20060101"))
    assert m.get("http://example.com/t/1").status == "pending"


def test_save_and_reload(tmp_path: Path):
    path = tmp_path / "manifest.json"
    m = Manifest(path=path)
    m.add(ManifestEntry(url="http://example.com/1", timestamp="20060101", status="success"))
    m.add(ManifestEntry(url="http://example.com/2", timestamp="20060201", status="failed", attempts=3))
    m.save()
    m2 = Manifest(path=path)
    assert m2.get("http://example.com/1").status == "success"
    assert m2.get("http://example.com/2").attempts == 3


def test_pending_filter(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://a.com/1", timestamp="20060101", status="pending"))
    m.add(ManifestEntry(url="http://a.com/2", timestamp="20060102", status="success"))
    assert len(m.pending()) == 1


def test_failed_filter(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://b.com/1", timestamp="20060101", status="failed", attempts=3))
    m.add(ManifestEntry(url="http://b.com/2", timestamp="20060102", status="pending"))
    assert len(m.failed()) == 1


def test_empty_for_nonexistent_path(tmp_path: Path):
    m = Manifest(path=tmp_path / "does_not_exist.json")
    assert m.all_entries() == []


def test_add_overwrites_existing_entry(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://c.com/1", timestamp="20060101", status="pending"))
    entry = m.get("http://c.com/1")
    entry.status = "success"
    entry.local_path = "/data/cgr-archive/raw/file.html"
    m.add(entry)
    assert m.get("http://c.com/1").status == "success"
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_manifest.py -v
```

- [ ] **Step 3: Implement `src/lib/manifest.py`**

```python
"""URL manifest tracking download progress per snapshot."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

ManifestStatus = Literal["pending", "success", "failed", "skipped"]


@dataclass
class ManifestEntry:
    url: str
    timestamp: str
    status: ManifestStatus = "pending"
    attempts: int = 0
    local_path: str | None = None
    error: str | None = None


class Manifest:
    """Persistent URL manifest backed by a JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._entries: dict[str, ManifestEntry] = {}
        if path.exists():
            self._load()

    def _load(self) -> None:
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        self._entries = {k: ManifestEntry(**v) for k, v in raw.items()}

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps({k: asdict(v) for k, v in self._entries.items()}, indent=2),
            encoding="utf-8",
        )

    def add(self, entry: ManifestEntry) -> None:
        self._entries[entry.url] = entry

    def get(self, url: str) -> ManifestEntry | None:
        return self._entries.get(url)

    def pending(self) -> list[ManifestEntry]:
        return [e for e in self._entries.values() if e.status == "pending"]

    def failed(self) -> list[ManifestEntry]:
        return [e for e in self._entries.values() if e.status == "failed"]

    def all_entries(self) -> list[ManifestEntry]:
        return list(self._entries.values())

    def stats(self) -> dict[str, int]:
        counts: dict[str, int] = {"pending": 0, "success": 0, "failed": 0, "skipped": 0}
        for e in self._entries.values():
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts
```

- [ ] **Step 4: Run — confirm 6 tests PASS**

```bash
pytest tests/test_manifest.py -v
```

- [ ] **Step 5: Run all tests so far**

```bash
pytest -v
```

Expected: models + db + manifest all pass (16 tests total).

- [ ] **Step 6: Commit**

```bash
git add src/lib/manifest.py tests/test_manifest.py
git commit -m "feat: add URL manifest for download progress tracking"
```

---

## Chunk 3: Phase 0 — CDX Scout

### Task 6: CDX Scout

**Files:**
- Create: `src/cdx_scout.py`
- Create: `tests/test_cdx_scout.py`

**What it does:** Queries the Wayback Machine CDX API for all snapshots of `christianguitar.org/forums/` between 2004–2016, filters to thread and subforum index pages, and writes a manifest of pending URLs.

**CDX API:** `http://web.archive.org/cdx/search/cdx`
Key params: `url=www.christianguitar.org/forums/*`, `output=json`, `from=20040101`, `to=20161231`, `fl=original,timestamp,statuscode,mimetype`, `collapse=digest`, `statuscode=200`, `limit=10000`, `showResumeKey=true`

Response format: JSON array-of-arrays; first row is headers `["original","timestamp","statuscode","mimetype"]`. When paginating, the last element may be a single-element array containing the resume key.

Relevant URL patterns (keep): `showthread.php`, `forumdisplay.php`, `/threads/`
Skip patterns: `member.php`, `memberlist.php`, `search.php`, `sendmessage.php`, `login.php`, `attachment.php`, `usercp.php`

- [ ] **Step 1: Write failing tests — create `tests/test_cdx_scout.py`**

```python
"""Tests for the CDX scout phase."""
from pathlib import Path

import responses as resp_mock

from src.cdx_scout import scout, CDX_BASE_URL
from src.lib.manifest import Manifest, ManifestEntry


@resp_mock.activate
def test_scout_populates_manifest(tmp_path: Path):
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
            ["http://www.christianguitar.org/forums/forumdisplay.php?f=5", "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 2
    assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1").status == "pending"


@resp_mock.activate
def test_scout_skips_irrelevant_urls(tmp_path: Path):
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/member.php?u=123", "20060315", "200", "text/html"],
            ["http://www.christianguitar.org/forums/showthread.php?t=99", "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=tmp_path / "manifest.json", dry_run=False)
    assert len(manifest.all_entries()) == 1


@resp_mock.activate
def test_scout_preserves_existing_success_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=1",
                        timestamp="20060315", status="success"))
    m.save()
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
        ],
    )
    manifest = scout(manifest_path=manifest_path, dry_run=False)
    assert manifest.get("http://www.christianguitar.org/forums/showthread.php?t=1").status == "success"


@resp_mock.activate
def test_scout_dry_run_does_not_write(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    resp_mock.add(
        resp_mock.GET, CDX_BASE_URL,
        json=[
            ["original", "timestamp", "statuscode", "mimetype"],
            ["http://www.christianguitar.org/forums/showthread.php?t=1", "20060315", "200", "text/html"],
        ],
    )
    scout(manifest_path=manifest_path, dry_run=True)
    assert not manifest_path.exists()
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_cdx_scout.py -v
```

- [ ] **Step 3: Implement `src/cdx_scout.py`**

```python
"""Phase 0: CDX Scout — query Wayback Machine CDX API and build URL manifest."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Iterator

import click
import requests
from rich.console import Console

from src.lib.manifest import Manifest, ManifestEntry

CDX_BASE_URL = "http://web.archive.org/cdx/search/cdx"
FORUM_URL = "www.christianguitar.org/forums/*"
DATE_FROM = "20050101"
DATE_TO = "20071231"
MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")

_KEEP_PATTERNS = ("showthread.php", "forumdisplay.php", "/threads/", "/forumdisplay/")
_SKIP_PATTERNS = (
    "member.php", "memberlist.php", "search.php", "sendmessage.php",
    "login.php", "register.php", "attachment.php", "usercp.php",
    "newreply.php", "newthread.php", "editpost.php",
)

log = logging.getLogger(__name__)
console = Console()


def _is_relevant(url: str) -> bool:
    lower = url.lower()
    if any(p in lower for p in _SKIP_PATTERNS):
        return False
    return any(p in lower for p in _KEEP_PATTERNS)


def _fetch_cdx_rows(session: requests.Session) -> Iterator[tuple[str, str]]:
    """Yield (original_url, timestamp) pairs from the CDX API with pagination."""
    params: dict = {
        "url": FORUM_URL,
        "output": "json",
        "from": DATE_FROM,
        "to": DATE_TO,
        "fl": "original,timestamp,statuscode,mimetype",
        "collapse": "digest",
        "statuscode": "200",
        "limit": 10000,
        "showResumeKey": "true",
    }
    while True:
        resp = session.get(CDX_BASE_URL, params=params, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        if not data:
            break

        # Strip header row if present
        rows = data[1:] if data and isinstance(data[0], list) and data[0][0] == "original" else data

        # Last row may be a resume key (single-element list)
        resume_key: str | None = None
        if rows and isinstance(rows[-1], list) and len(rows[-1]) == 1:
            resume_key = rows[-1][0]
            rows = rows[:-1]

        for row in rows:
            if len(row) >= 2:
                yield row[0], row[1]

        if resume_key:
            params["resumeKey"] = resume_key
        else:
            break
        time.sleep(1.0)  # be polite between pages


def scout(manifest_path: Path = MANIFEST_PATH, dry_run: bool = False) -> Manifest:
    """Query CDX API and populate the manifest with pending URLs.

    Args:
        manifest_path: Path to write/read the manifest JSON.
        dry_run: If True, do not write the manifest to disk.

    Returns:
        Populated Manifest instance.
    """
    manifest = Manifest(path=manifest_path)
    session = requests.Session()
    session.headers["User-Agent"] = "CGRchive-research-bot/0.1"

    added = skipped_irrelevant = skipped_existing = 0

    for original_url, timestamp in _fetch_cdx_rows(session):
        if not _is_relevant(original_url):
            skipped_irrelevant += 1
            continue
        existing = manifest.get(original_url)
        if existing and existing.status in ("success", "skipped"):
            skipped_existing += 1
            continue
        manifest.add(ManifestEntry(url=original_url, timestamp=timestamp, status="pending"))
        added += 1

    if not dry_run:
        manifest.save()

    console.print(
        f"[green]Scout complete:[/green] {added} added, "
        f"{skipped_irrelevant} irrelevant skipped, {skipped_existing} already done"
    )
    return manifest


@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH,
              show_default=True, help="Path to manifest JSON")
@click.option("--dry-run", is_flag=True, default=False, help="Do not write manifest to disk")
def main(manifest: Path, dry_run: bool) -> None:
    """Phase 0: Build a URL manifest from the Wayback Machine CDX API."""
    logging.basicConfig(level=logging.INFO)
    scout(manifest_path=manifest, dry_run=dry_run)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run — confirm 4 tests PASS**

```bash
pytest tests/test_cdx_scout.py -v
```

- [ ] **Step 5: Run all tests**

```bash
pytest -v
```

- [ ] **Step 6: Commit**

```bash
git add src/cdx_scout.py tests/test_cdx_scout.py
git commit -m "feat: add Phase 0 CDX scout"
```

---

## Chunk 4: Phase 1 — Downloader

### Task 7: Downloader

**Files:**
- Create: `src/downloader.py`
- Create: `tests/test_downloader.py`

**What it does:** Reads pending entries from the manifest, fetches each from the Wayback Machine via `http://web.archive.org/web/{timestamp}/{original_url}`, writes HTML to `/data/cgr-archive/raw/`, updates the manifest entry. Retries up to 3× with exponential backoff. Saves `failed_urls.log` for anything that never succeeds.

Local path scheme: `raw/{timestamp_prefix_8}/{sha256(wayback_url)[:16]}.html`

- [ ] **Step 1: Write failing tests — create `tests/test_downloader.py`**

```python
"""Tests for the downloader phase."""
from pathlib import Path

import responses as resp_mock

from src.downloader import download_pending, _local_path_for, MAX_RETRIES
from src.lib.manifest import Manifest, ManifestEntry


def test_local_path_deterministic(tmp_path: Path):
    p1 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=1", tmp_path)
    p2 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=1", tmp_path)
    assert p1 == p2 and p1.suffix == ".html"


def test_local_path_unique_per_url(tmp_path: Path):
    p1 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=1", tmp_path)
    p2 = _local_path_for("http://web.archive.org/web/20060315/http://cgr.org/t?t=2", tmp_path)
    assert p1 != p2


@resp_mock.activate
def test_successful_download_marks_success(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=1",
        timestamp="20060315", status="pending",
    ))
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=1",
        body=b"<html><body>Thread content</body></html>", status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw", max_workers=1)

    updated = Manifest(path=manifest_path)
    entry = updated.get("http://www.christianguitar.org/forums/showthread.php?t=1")
    assert entry.status == "success"
    assert entry.local_path is not None
    assert Path(entry.local_path).exists()


@resp_mock.activate
def test_failed_download_marks_failed(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=99",
        timestamp="20060315", status="pending",
    ))
    m.save()

    wayback_url = "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=99"
    for _ in range(MAX_RETRIES):
        resp_mock.add(resp_mock.GET, wayback_url, status=503)

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw", max_workers=1)

    entry = Manifest(path=manifest_path).get(
        "http://www.christianguitar.org/forums/showthread.php?t=99"
    )
    assert entry.status == "failed"
    assert entry.attempts == MAX_RETRIES


@resp_mock.activate
def test_skips_already_successful_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=5",
        timestamp="20060315", status="success", local_path="/data/some.html",
    ))
    m.save()
    # No HTTP mock registered — would raise if a request were made
    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw", max_workers=1)
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_downloader.py -v
```

- [ ] **Step 3: Implement `src/downloader.py`**

```python
"""Phase 1: Downloader — fetch Wayback Machine snapshots to disk."""
from __future__ import annotations

import hashlib
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import click
import requests
from rich.console import Console
from rich.progress import track

from src.lib.manifest import Manifest, ManifestEntry

MANIFEST_PATH = Path("/data/cgr-archive/manifest.json")
RAW_DIR = Path("/data/cgr-archive/raw")
FAILED_LOG_PATH = Path("/data/cgr-archive/failed_urls.log")
MAX_RETRIES = 3
BACKOFF_BASE = 2.0  # seconds; doubles each retry
RATE_LIMIT_DELAY = 0.5  # seconds between requests per worker

log = logging.getLogger(__name__)
console = Console()


def _local_path_for(wayback_url: str, base_dir: Path) -> Path:
    """Return a deterministic, unique local path for a given Wayback URL."""
    digest = hashlib.sha256(wayback_url.encode()).hexdigest()[:16]
    ts_prefix = wayback_url.split("/web/")[1][:8] if "/web/" in wayback_url else "unknown"
    return base_dir / ts_prefix / f"{digest}.html"


def _fetch_one(entry: ManifestEntry, raw_dir: Path, session: requests.Session) -> ManifestEntry:
    """Fetch a single snapshot, retrying on transient errors."""
    wayback_url = f"http://web.archive.org/web/{entry.timestamp}/{entry.url}"
    local_path = _local_path_for(wayback_url, raw_dir)

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            time.sleep(RATE_LIMIT_DELAY)
            resp = session.get(wayback_url, timeout=45)
            resp.raise_for_status()
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(resp.content)
            entry.status = "success"
            entry.local_path = str(local_path)
            entry.attempts = attempt
            return entry
        except requests.RequestException as exc:
            entry.attempts = attempt
            entry.error = str(exc)
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_BASE ** attempt)

    entry.status = "failed"
    log.warning("Failed after %d attempts: %s", MAX_RETRIES, entry.url)
    return entry


def download_pending(
    manifest_path: Path = MANIFEST_PATH,
    raw_dir: Path = RAW_DIR,
    failed_log_path: Path = FAILED_LOG_PATH,
    max_workers: int = 3,
) -> Manifest:
    """Download all pending manifest entries.

    Args:
        manifest_path: Path to the manifest JSON.
        raw_dir: Root directory for raw HTML files.
        failed_log_path: Path to write failed URL log.
        max_workers: Concurrent download threads.

    Returns:
        Updated Manifest instance.
    """
    manifest = Manifest(path=manifest_path)
    pending = manifest.pending()

    if not pending:
        console.print("[yellow]No pending URLs to download.[/yellow]")
        return manifest

    session = requests.Session()
    session.headers["User-Agent"] = "CGRchive-research-bot/0.1"

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_fetch_one, e, raw_dir, session): e for e in pending}
        for future in track(as_completed(futures), description="Downloading...", total=len(futures)):
            manifest.add(future.result())

    manifest.save()

    failed = manifest.failed()
    if failed:
        failed_log_path.parent.mkdir(parents=True, exist_ok=True)
        failed_log_path.write_text("\n".join(e.url for e in failed) + "\n", encoding="utf-8")

    stats = manifest.stats()
    console.print(
        f"[green]Download complete:[/green] {stats['success']} success, "
        f"{stats['failed']} failed, {stats['pending']} still pending"
    )
    return manifest


@click.command()
@click.option("--manifest", type=click.Path(path_type=Path), default=MANIFEST_PATH, show_default=True)
@click.option("--raw-dir", type=click.Path(path_type=Path), default=RAW_DIR, show_default=True)
@click.option("--workers", type=int, default=3, show_default=True)
def main(manifest: Path, raw_dir: Path, workers: int) -> None:
    """Phase 1: Download Wayback Machine snapshots from the manifest."""
    logging.basicConfig(level=logging.INFO)
    download_pending(manifest_path=manifest, raw_dir=raw_dir, max_workers=workers)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run — confirm 5 tests PASS**

```bash
pytest tests/test_downloader.py -v
```

- [ ] **Step 5: Run all tests**

```bash
pytest -v
```

- [ ] **Step 6: Commit**

```bash
git add src/downloader.py tests/test_downloader.py
git commit -m "feat: add Phase 1 downloader with retry and manifest tracking"
```

---

### Task 8: Run Phase 0 and Phase 1 for real

**This task actually runs the pipeline against the Wayback Machine.**

- [ ] **Step 1: Run the CDX scout**

```bash
cd ~/CGRchive
python src/cdx_scout.py --manifest /data/cgr-archive/manifest.json
```

Expected: rich output showing URLs added. Check count with:
```bash
python -c "
from src.lib.manifest import Manifest
from pathlib import Path
m = Manifest(Path('/data/cgr-archive/manifest.json'))
s = m.stats()
print(s)
"
```

- [ ] **Step 2: Start the downloader in the background**

```bash
nohup python src/downloader.py --manifest /data/cgr-archive/manifest.json \
    --raw-dir /data/cgr-archive/raw \
    --workers 3 \
    > /data/cgr-archive/downloader.log 2>&1 &
echo "Downloader PID: $!"
```

- [ ] **Step 3: Verify it is running and writing files**

```bash
sleep 30 && ls /data/cgr-archive/raw/ && wc -l /data/cgr-archive/downloader.log
```

Expected: subdirectories under `raw/` starting to appear.

- [ ] **Step 4: Check manifest progress**

```bash
python -c "
from src.lib.manifest import Manifest
from pathlib import Path
m = Manifest(Path('/data/cgr-archive/manifest.json'))
print(m.stats())
"
```

---

## Chunk 5: Phase 2 — Platform Detection and Extractors

### Task 9: Platform detection

**Files:**
- Create: `src/lib/platform.py`
- Create: `tests/test_platform.py`
- Create: `tests/fixtures/vbulletin_early/thread_page.html`
- Create: `tests/fixtures/vbulletin_late/thread_page.html`
- Create: `tests/fixtures/movabletype/thread_page.html`

Platform signatures:
- **vbulletin_early**: `<meta name="generator" content="vBulletin 3.0|3.5">` OR row classes `alt1`/`thead` without `<div id="posts">`
- **vbulletin_late**: `<meta name="generator" content="vBulletin 3.6|3.7|3.8">` OR `<div id="posts">` present
- **movabletype**: `<meta name="generator" content="Movable Type">` OR `.entry-content` / `.entry` classes

- [ ] **Step 1: Create fixture HTML files**

Create `tests/fixtures/vbulletin_early/thread_page.html`:
```html
<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Thread: This is a test thread - ChristianGuitar.org Forums</title>
</head><body>
<table class="tborder"><tr><td class="thead">Thread: This is a test thread</td></tr></table>
<table>
<tr class="alt1">
  <td class="alt2"><div id="postmenu_11111"><a href="member.php?u=42">alice_user</a></div></td>
  <td class="alt1">
    <div id="post_message_11111">This is the first post body.</div>
    <div class="smallfont">03-15-2006, 10:30 AM</div>
  </td>
</tr>
<tr class="alt2">
  <td class="alt2"><div id="postmenu_11112"><a href="member.php?u=99">bob_member</a></div></td>
  <td class="alt1">
    <div id="post_message_11112">This is a reply post.</div>
    <div class="smallfont">03-15-2006, 02:45 PM</div>
  </td>
</tr>
</table>
</body></html>
```

Create `tests/fixtures/vbulletin_late/thread_page.html`:
```html
<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.8.4">
<title>This is a late thread - ChristianGuitar.org Forums</title>
</head><body>
<div id="posts">
  <div id="post_22222" class="page">
    <div class="postdetails">
      <div id="postmenu_22222"><a href="member.php?u=10">carol_cgr</a></div>
    </div>
    <div class="postcontent">
      <div id="post_message_22222"><div class="content">Late vBulletin post content here.</div></div>
    </div>
    <div class="postfoot"><div class="date">04-20-2010, 08:15 AM</div></div>
  </div>
</div>
</body></html>
```

Create `tests/fixtures/movabletype/thread_page.html`:
```html
<!DOCTYPE html><html><head>
<meta name="generator" content="Movable Type 4.1">
<title>A MoveableType Post - ChristianGuitar.org</title>
</head><body>
<div class="entry">
  <h3 class="entry-header">A MoveableType Post</h3>
  <div class="entry-content">This is the main entry content.</div>
  <div class="comment">
    <div class="comment-header">
      <span class="comment-author">dave_forums</span>
      <span class="comment-date">March 15, 2005 10:00 AM</span>
    </div>
    <div class="comment-content">A comment on this entry.</div>
  </div>
</div>
</body></html>
```

- [ ] **Step 2: Write failing tests — create `tests/test_platform.py`**

```python
"""Tests for platform detection."""
from pathlib import Path

from src.lib.platform import detect_platform


def test_detects_vbulletin_early(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    assert detect_platform(html) == "vbulletin_early"


def test_detects_vbulletin_late(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_late" / "thread_page.html").read_text()
    assert detect_platform(html) == "vbulletin_late"


def test_detects_movabletype(fixture_dir: Path):
    html = (fixture_dir / "movabletype" / "thread_page.html").read_text()
    assert detect_platform(html) == "movabletype"


def test_unknown_for_blank_html():
    assert detect_platform("<html><body><p>Nothing special.</p></body></html>") == "unknown"
```

- [ ] **Step 3: Run — confirm ImportError**

```bash
pytest tests/test_platform.py -v
```

- [ ] **Step 4: Implement `src/lib/platform.py`**

```python
"""Platform detection for ChristianGuitar.org forum HTML snapshots."""
from __future__ import annotations

import re
from typing import Literal

from bs4 import BeautifulSoup

PlatformHint = Literal["vbulletin_early", "vbulletin_late", "movabletype", "unknown"]

_VB_RE = re.compile(r"vBulletin\s+([\d.]+)", re.IGNORECASE)
_MT_RE = re.compile(r"Movable Type", re.IGNORECASE)


def detect_platform(html: str) -> PlatformHint:
    """Detect which forum platform generated the given HTML.

    Priority: <meta name="generator"> → structural markers.

    Returns one of 'vbulletin_early', 'vbulletin_late', 'movabletype', or 'unknown'.
    """
    soup = BeautifulSoup(html, "lxml")
    meta = soup.find("meta", attrs={"name": "generator"})
    if meta:
        content = meta.get("content", "")
        vb_match = _VB_RE.search(content)
        if vb_match:
            try:
                major, minor = (int(x) for x in vb_match.group(1).split(".")[:2])
            except ValueError:
                major, minor = 0, 0
            return "vbulletin_early" if (major < 3 or (major == 3 and minor < 6)) else "vbulletin_late"
        if _MT_RE.search(content):
            return "movabletype"

    # Structural fallbacks
    if soup.find("div", id="posts"):
        return "vbulletin_late"
    if soup.find(class_="alt1") and soup.find(class_="thead"):
        return "vbulletin_early"
    if soup.find(class_="entry-content") or soup.find(class_="entry"):
        return "movabletype"
    return "unknown"
```

- [ ] **Step 5: Run — confirm 4 tests PASS**

```bash
pytest tests/test_platform.py -v
```

- [ ] **Step 6: Commit**

```bash
git add src/lib/platform.py tests/test_platform.py tests/fixtures/
git commit -m "feat: add platform detection with fixture HTML pages"
```

---

### Task 10: Extractors

**Files:**
- Create: `tests/fixtures/vbulletin_early/thread_page_expected.json`
- Create: `tests/fixtures/vbulletin_late/thread_page_expected.json`
- Create: `tests/fixtures/movabletype/thread_page_expected.json`
- Create: `src/lib/extractors/vbulletin_early.py`
- Create: `src/lib/extractors/vbulletin_late.py`
- Create: `src/lib/extractors/movabletype.py`
- Modify: `src/lib/extractors/__init__.py` (dispatcher)
- Create: `tests/test_extractor_vbulletin_early.py`
- Create: `tests/test_extractor_vbulletin_late.py`
- Create: `tests/test_extractor_movabletype.py`

Each extractor exports: `extract(html: str, source_url: str) -> ExtractedPage`

- [ ] **Step 1: Create expected output JSON fixtures**

`tests/fixtures/vbulletin_early/thread_page_expected.json`:
```json
{
  "thread_title_contains": "This is a test thread",
  "post_count": 2,
  "posts": [
    {"username": "alice_user", "body_text_contains": "first post body", "posted_at": "03-15-2006, 10:30 AM"},
    {"username": "bob_member", "body_text_contains": "reply post", "posted_at": "03-15-2006, 02:45 PM"}
  ]
}
```

`tests/fixtures/vbulletin_late/thread_page_expected.json`:
```json
{
  "thread_title_contains": "late thread",
  "post_count": 1,
  "posts": [
    {"username": "carol_cgr", "body_text_contains": "Late vBulletin post content", "posted_at": "04-20-2010, 08:15 AM"}
  ]
}
```

`tests/fixtures/movabletype/thread_page_expected.json`:
```json
{
  "thread_title_contains": "MoveableType Post",
  "post_count": 1,
  "posts": [
    {"username": "dave_forums", "body_text_contains": "A comment on this entry", "posted_at": "March 15, 2005 10:00 AM"}
  ]
}
```

- [ ] **Step 2: Write tests for all three extractors**

Create `tests/test_extractor_vbulletin_early.py`:
```python
"""Tests for the vBulletin early extractor."""
import json
from pathlib import Path

from src.lib.extractors.vbulletin_early import extract


def test_extracts_title(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    assert exp["thread_title_contains"].lower() in page.thread_title.lower()


def test_extracts_post_count(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    assert len(page.posts) == exp["post_count"]


def test_extracts_usernames(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].username == ep["username"]


def test_extracts_body_text(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    for i, ep in enumerate(exp["posts"]):
        assert ep["body_text_contains"] in page.posts[i].body_text


def test_extracts_posted_at(fixture_dir: Path):
    html = (fixture_dir / "vbulletin_early" / "thread_page.html").read_text()
    exp = json.loads((fixture_dir / "vbulletin_early" / "thread_page_expected.json").read_text())
    page = extract(html, source_url="http://cgr.org/showthread.php?t=1")
    for i, ep in enumerate(exp["posts"]):
        assert page.posts[i].posted_at == ep["posted_at"]
```

Create `tests/test_extractor_vbulletin_late.py` and `tests/test_extractor_movabletype.py` with identical structure, substituting `vbulletin_late` and `movabletype` fixture paths and import paths respectively.

- [ ] **Step 3: Run — confirm ImportErrors for all three**

```bash
pytest tests/test_extractor_*.py -v 2>&1 | head -20
```

- [ ] **Step 4: Implement `src/lib/extractors/vbulletin_early.py`**

```python
"""Extractor for vBulletin early (pre-3.6) HTML pages."""
from __future__ import annotations

import re
from bs4 import BeautifulSoup, Tag

from src.lib.models import ExtractedPage, ExtractedPost

_POSTMENU_RE = re.compile(r"postmenu_(\d+)")


def _text(tag: Tag | None) -> str:
    if tag is None:
        return ""
    return " ".join(tag.get_text(separator=" ").split())


def extract(html: str, source_url: str) -> ExtractedPage:
    """Extract thread data from a vBulletin early HTML page."""
    soup = BeautifulSoup(html, "lxml")

    title = ""
    thead = soup.find(class_="thead")
    if thead:
        title = _text(thead)
    if not title:
        title = _text(soup.find("title"))

    posts: list[ExtractedPost] = []
    for postmenu in soup.find_all("div", id=_POSTMENU_RE):
        m = _POSTMENU_RE.search(postmenu.get("id", ""))
        if not m:
            continue
        num = m.group(1)

        username_tag = postmenu.find("a")
        username = _text(username_tag) if username_tag else "unknown"

        body_div = soup.find("div", id=f"post_message_{num}")
        body_html = str(body_div) if body_div else ""
        body_text = _text(body_div)

        posted_at: str | None = None
        if body_div:
            parent_td = body_div.find_parent("td")
            if parent_td:
                date_div = parent_td.find(class_="smallfont")
                if date_div:
                    posted_at = _text(date_div)

        posts.append(ExtractedPost(username=username, body_html=body_html,
                                   body_text=body_text, posted_at=posted_at))

    return ExtractedPage(thread_title=title, posts=posts)
```

- [ ] **Step 5: Implement `src/lib/extractors/vbulletin_late.py`**

```python
"""Extractor for vBulletin late (3.6+) HTML pages."""
from __future__ import annotations

import re
from bs4 import BeautifulSoup, Tag

from src.lib.models import ExtractedPage, ExtractedPost

_POST_DIV_RE = re.compile(r"^post_\d+$")


def _text(tag: Tag | None) -> str:
    if tag is None:
        return ""
    return " ".join(tag.get_text(separator=" ").split())


def extract(html: str, source_url: str) -> ExtractedPage:
    """Extract thread data from a vBulletin late HTML page."""
    soup = BeautifulSoup(html, "lxml")

    title = _text(soup.find("title")).split(" - ")[0].strip()

    posts: list[ExtractedPost] = []
    container = soup.find("div", id="posts")
    if not container:
        return ExtractedPage(thread_title=title, posts=posts)

    for post_div in container.find_all("div", id=_POST_DIV_RE):
        post_id = post_div.get("id", "").replace("post_", "")

        postmenu = post_div.find("div", id=f"postmenu_{post_id}")
        username_tag = postmenu.find("a") if postmenu else None
        username = _text(username_tag) if username_tag else "unknown"

        msg_div = post_div.find("div", id=f"post_message_{post_id}")
        content = (msg_div.find(class_="content") if msg_div else None) or msg_div
        body_html = str(content) if content else ""
        body_text = _text(content)

        posted_at: str | None = None
        postfoot = post_div.find(class_="postfoot")
        if postfoot:
            date_div = postfoot.find(class_="date")
            if date_div:
                posted_at = _text(date_div)

        posts.append(ExtractedPost(username=username, body_html=body_html,
                                   body_text=body_text, posted_at=posted_at))

    return ExtractedPage(thread_title=title, posts=posts)
```

- [ ] **Step 6: Implement `src/lib/extractors/movabletype.py`**

```python
"""Extractor for MoveableType HTML pages."""
from __future__ import annotations

from bs4 import BeautifulSoup, Tag

from src.lib.models import ExtractedPage, ExtractedPost


def _text(tag: Tag | None) -> str:
    if tag is None:
        return ""
    return " ".join(tag.get_text(separator=" ").split())


def extract(html: str, source_url: str) -> ExtractedPage:
    """Extract thread/entry data from a MoveableType HTML page."""
    soup = BeautifulSoup(html, "lxml")

    title = _text(soup.find("h3", class_="entry-header"))
    if not title:
        title = _text(soup.find("title")).split(" - ")[0]

    posts: list[ExtractedPost] = []
    for comment in soup.find_all("div", class_="comment"):
        header = comment.find(class_="comment-header")
        author = _text(header.find(class_="comment-author") if header else None)
        date_tag = header.find(class_="comment-date") if header else None
        posted_at = _text(date_tag) if date_tag else None
        content = comment.find(class_="comment-content")
        posts.append(ExtractedPost(
            username=author or "unknown",
            body_html=str(content) if content else "",
            body_text=_text(content),
            posted_at=posted_at,
        ))

    return ExtractedPage(thread_title=title, posts=posts)
```

- [ ] **Step 7: Update `src/lib/extractors/__init__.py` (dispatcher)**

```python
"""Extractor dispatcher: route HTML to the correct platform extractor."""
from __future__ import annotations

from src.lib.models import ExtractedPage
from src.lib.platform import detect_platform
from src.lib.extractors import vbulletin_early, vbulletin_late, movabletype

_EXTRACTORS = {
    "vbulletin_early": vbulletin_early.extract,
    "vbulletin_late": vbulletin_late.extract,
    "movabletype": movabletype.extract,
}


def extract_page(html: str, source_url: str) -> tuple[ExtractedPage, str]:
    """Detect platform and extract page data.

    Returns:
        (ExtractedPage, platform_hint_string)
    """
    platform = detect_platform(html)
    extractor = _EXTRACTORS.get(platform)
    if extractor is None:
        return ExtractedPage(thread_title=""), platform
    return extractor(html, source_url), platform
```

- [ ] **Step 8: Run all extractor tests — confirm PASS**

```bash
pytest tests/test_extractor_*.py tests/test_platform.py -v
```

- [ ] **Step 9: Run full test suite**

```bash
pytest -v
```

- [ ] **Step 10: Commit**

```bash
git add src/lib/extractors/ tests/test_extractor_*.py tests/fixtures/
git commit -m "feat: add platform extractors for vBulletin early/late and MoveableType"
```

---

## Chunk 6: Phase 2 — Parser Orchestrator

### Task 11: Parser

**Files:**
- Create: `src/parser.py`
- Create: `tests/test_parser.py`

**What it does:** Walks all `status=success` manifest entries, reads each local HTML file, calls `extract_page()`, writes results to the SQLite DB (snapshots, threads, posts, users). Catches and logs per-file errors without aborting. Uses a URL-hash-derived `canonical_id` as a placeholder — Phase 3 deduplicator reconciles these into true canonical threads.

- [ ] **Step 1: Write failing tests — create `tests/test_parser.py`**

```python
"""Tests for the parser phase."""
from pathlib import Path

from src.lib.db import create_schema, get_connection
from src.lib.manifest import Manifest, ManifestEntry
from src.parser import parse_all


def _write_early_html(path: Path) -> None:
    path.write_text("""<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Test Thread - CGR Forums</title>
</head><body>
<table><tr class="alt1">
  <td class="alt2"><div id="postmenu_555"><a href="member.php?u=1">testuser</a></div></td>
  <td class="alt1">
    <div id="post_message_555">Hello world post body</div>
    <div class="smallfont">01-01-2006, 12:00 PM</div>
  </td>
</tr></table>
</body></html>""")


def test_parse_all_inserts_posts(tmp_path: Path):
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=555",
                        timestamp="20060101", status="success", local_path=str(html_file)))
    m.save()

    db_path = tmp_path / "test.db"
    parse_all(manifest_path=manifest_path, db_path=db_path)

    with get_connection(db_path) as conn:
        posts = conn.execute("SELECT * FROM posts").fetchall()
        users = [r["username"] for r in conn.execute("SELECT * FROM users").fetchall()]
    assert len(posts) >= 1
    assert "testuser" in users


def test_parse_all_inserts_snapshot(tmp_path: Path):
    html_file = tmp_path / "thread.html"
    _write_early_html(html_file)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=555",
                        timestamp="20060101", status="success", local_path=str(html_file)))
    m.save()

    db_path = tmp_path / "test.db"
    parse_all(manifest_path=manifest_path, db_path=db_path)

    with get_connection(db_path) as conn:
        snaps = conn.execute("SELECT * FROM snapshots").fetchall()
    assert len(snaps) >= 1


def test_parse_all_logs_missing_file(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://www.christianguitar.org/forums/showthread.php?t=404",
                        timestamp="20060101", status="success",
                        local_path=str(tmp_path / "nonexistent.html")))
    m.save()

    error_log = tmp_path / "parse_errors.log"
    parse_all(manifest_path=manifest_path, db_path=tmp_path / "test.db", error_log_path=error_log)

    assert error_log.exists()
    assert "nonexistent.html" in error_log.read_text()


def test_parse_all_skips_non_success(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(url="http://cgr.org/t?t=1", timestamp="20060101", status="pending"))
    m.add(ManifestEntry(url="http://cgr.org/t?t=2", timestamp="20060101", status="failed"))
    m.save()

    db_path = tmp_path / "test.db"
    parse_all(manifest_path=manifest_path, db_path=db_path)

    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 0
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_parser.py -v
```

- [ ] **Step 3: Implement `src/parser.py`**

```python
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

log = logging.getLogger(__name__)
console = Console()


def parse_all(
    manifest_path: Path = MANIFEST_PATH,
    db_path: Path = DB_PATH,
    error_log_path: Path = ERROR_LOG_PATH,
) -> dict[str, int]:
    """Parse all successfully downloaded HTML files into the database.

    Returns:
        Summary dict with keys: processed, skipped, errors.
    """
    manifest = Manifest(path=manifest_path)
    entries = [e for e in manifest.all_entries() if e.status == "success" and e.local_path]
    counts = {"processed": 0, "skipped": 0, "errors": 0}
    errors: list[str] = []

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

            if not page.thread_title and not page.posts:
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
def main(manifest: Path, db: Path, error_log: Path) -> None:
    """Phase 2: Parse raw HTML snapshots into the SQLite database."""
    logging.basicConfig(level=logging.INFO)
    parse_all(manifest_path=manifest, db_path=db, error_log_path=error_log)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run — confirm 4 tests PASS**

```bash
pytest tests/test_parser.py -v
```

- [ ] **Step 5: Run all tests**

```bash
pytest -v
```

- [ ] **Step 6: Commit**

```bash
git add src/parser.py tests/test_parser.py
git commit -m "feat: add Phase 2 parser orchestrator"
```

---

## Chunk 7: Phase 3 — Deduplicator

### Task 12: Deduplicator

**Files:**
- Create: `src/deduplicator.py`
- Create: `tests/test_deduplicator.py`

**What it does:** Scans all posts, computes a content hash of `(thread_title, subforum_name, post_author, whitespace_normalized_body_text)`, groups matching posts, marks all but one as `is_duplicate=1`. Where two snapshots of the same post genuinely differ (pre/post hack scenario), both are retained and both flagged for review. All decisions logged with reason.

Deduplication hash:
```python
hashlib.sha256(
    "\x00".join([thread_title, subforum_name or "", username, " ".join(body_text.split())])
    .encode()
).hexdigest()
```

- [ ] **Step 1: Write failing tests — create `tests/test_deduplicator.py`**

```python
"""Tests for the deduplicator phase."""
from pathlib import Path

from src.lib.db import create_schema, get_connection, insert_user, insert_subforum, insert_thread, insert_post, insert_snapshot
from src.deduplicator import deduplicate


def _setup_duplicate_posts(conn):
    """Insert two identical posts and one unique post."""
    sf_id = insert_subforum(conn, "CPF", canonical_id=1)
    t_id = insert_thread(conn, canonical_id=100, title="Dup Thread", subforum_id=sf_id)
    u_id = insert_user(conn, "alice")
    s1 = insert_snapshot(conn, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=1",
                          original_url="http://cgr.org/t?t=1", crawl_timestamp="20060101")
    s2 = insert_snapshot(conn, wayback_url="http://wb/web/20060201/http://cgr.org/t?t=1",
                          original_url="http://cgr.org/t?t=1", crawl_timestamp="20060201")
    p1 = insert_post(conn, thread_id=t_id, user_id=u_id,
                     body_html="<p>hello</p>", body_text="hello", snapshot_id=s1)
    p2 = insert_post(conn, thread_id=t_id, user_id=u_id,
                     body_html="<p>hello</p>", body_text="hello", snapshot_id=s2)
    p3 = insert_post(conn, thread_id=t_id, user_id=u_id,
                     body_html="<p>different</p>", body_text="different", snapshot_id=s1)
    return p1, p2, p3


def test_marks_duplicate_posts(tmp_db, tmp_path: Path):
    p1, p2, p3 = _setup_duplicate_posts(tmp_db)
    deduplicate(conn=tmp_db, decision_log_path=tmp_path / "dedup.log")
    rows = {r["id"]: r["is_duplicate"] for r in tmp_db.execute("SELECT id, is_duplicate FROM posts").fetchall()}
    # Exactly one of p1/p2 should be marked duplicate
    assert rows[p1] + rows[p2] == 1
    # Unique post never marked
    assert rows[p3] == 0


def test_whitespace_normalization_catches_duplicates(tmp_db, tmp_path: Path):
    sf_id = insert_subforum(tmp_db, "Theology", canonical_id=2)
    t_id = insert_thread(tmp_db, canonical_id=200, title="Whitespace Thread", subforum_id=sf_id)
    u_id = insert_user(tmp_db, "bob")
    s1 = insert_snapshot(tmp_db, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=2",
                          original_url="http://cgr.org/t?t=2", crawl_timestamp="20060101")
    s2 = insert_snapshot(tmp_db, wayback_url="http://wb/web/20060201/http://cgr.org/t?t=2",
                          original_url="http://cgr.org/t?t=2", crawl_timestamp="20060201")
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>same</p>", body_text="same  content  here", snapshot_id=s1)
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>same</p>", body_text="same content here", snapshot_id=s2)
    deduplicate(conn=tmp_db, decision_log_path=tmp_path / "dedup.log")
    dupes = tmp_db.execute("SELECT COUNT(*) FROM posts WHERE is_duplicate=1").fetchone()[0]
    assert dupes == 1


def test_genuinely_different_posts_not_marked(tmp_db, tmp_path: Path):
    sf_id = insert_subforum(tmp_db, "Prayer", canonical_id=3)
    t_id = insert_thread(tmp_db, canonical_id=300, title="Different Thread", subforum_id=sf_id)
    u_id = insert_user(tmp_db, "carol")
    s1 = insert_snapshot(tmp_db, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=3",
                          original_url="http://cgr.org/t?t=3", crawl_timestamp="20060101")
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>pre-hack</p>", body_text="pre-hack content", snapshot_id=s1)
    insert_post(tmp_db, thread_id=t_id, user_id=u_id,
                body_html="<p>post-hack</p>", body_text="post-hack content different", snapshot_id=s1)
    deduplicate(conn=tmp_db, decision_log_path=tmp_path / "dedup.log")
    dupes = tmp_db.execute("SELECT COUNT(*) FROM posts WHERE is_duplicate=1").fetchone()[0]
    assert dupes == 0


def test_decision_log_written(tmp_db, tmp_path: Path):
    _setup_duplicate_posts(tmp_db)
    log_path = tmp_path / "dedup.log"
    deduplicate(conn=tmp_db, decision_log_path=log_path)
    assert log_path.exists()
    assert len(log_path.read_text()) > 0
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_deduplicator.py -v
```

- [ ] **Step 3: Implement `src/deduplicator.py`**

```python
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
```

- [ ] **Step 4: Run — confirm 4 tests PASS**

```bash
pytest tests/test_deduplicator.py -v
```

- [ ] **Step 5: Run all tests**

```bash
pytest -v
```

- [ ] **Step 6: Commit**

```bash
git add src/deduplicator.py tests/test_deduplicator.py
git commit -m "feat: add Phase 3 deduplicator"
```

---

## Chunk 8: Phase 4 — Generator and Templates

### Task 13: Jinja2 templates

**Files:**
- Create: `src/templates/base.html`
- Create: `src/templates/index.html`
- Create: `src/templates/subforum.html`
- Create: `src/templates/thread.html`
- Create: `src/templates/search.html`

Priority subforums pinned to top of index: CPF, Journals, Theology, Prayer Requests, Testimonies/Sharing, Philosophy, Current Events.

Pagefind attributes needed:
- Thread pages: `<article data-pagefind-body data-pagefind-filter="subforum:{{ subforum_name }}">`
- Each post username: `<span data-pagefind-meta="author">{{ post.username }}</span>`

- [ ] **Step 1: Create `src/templates/base.html`**

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{% block title %}CGRchive{% endblock %} — ChristianGuitar.org Archive</title>
  <style>
    :root {
      --color-bg: #f5f0e8;
      --color-surface: #ffffff;
      --color-accent: #7b4f2e;
      --color-text: #2c1a0e;
      --color-muted: #8a7060;
      --radius: 6px;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: Georgia, serif; background: var(--color-bg); color: var(--color-text); line-height: 1.6; }
    a { color: var(--color-accent); }
    a:hover { text-decoration: underline; }
    header { background: var(--color-accent); color: #fff; padding: 1rem 1.5rem; }
    header h1 { font-size: 1.5rem; }
    header h1 a { color: #fff; text-decoration: none; }
    header nav a { color: #e8d5c0; margin-left: 1rem; font-size: 0.9rem; }
    main { max-width: 900px; margin: 2rem auto; padding: 0 1rem; }
    footer { text-align: center; color: var(--color-muted); font-size: 0.8rem; margin: 3rem 0 1rem; }
  </style>
  {% block head %}{% endblock %}
</head>
<body>
<header>
  <h1><a href="{{ root_path }}index.html">CGRchive</a></h1>
  <nav>
    <a href="{{ root_path }}index.html">Subforums</a>
    <a href="{{ root_path }}search.html">Search</a>
  </nav>
</header>
<main>
  {% block content %}{% endblock %}
</main>
<footer>ChristianGuitar.org archive · 2004–2016 · Built with CGRchive</footer>
</body>
</html>
```

- [ ] **Step 2: Create `src/templates/index.html`**

```html
{% extends "base.html" %}
{% block title %}Subforums{% endblock %}
{% block content %}
<h2>Subforum Directory</h2>
{% if priority_subforums %}
<h3>Priority Subforums</h3>
<ul>
  {% for sf in priority_subforums %}
  <li><a href="{{ root_path }}subforums/{{ sf.slug }}/index.html">{{ sf.name }}</a>
    <span style="color:var(--color-muted)"> — {{ sf.thread_count }} threads</span></li>
  {% endfor %}
</ul>
{% endif %}
{% if other_subforums %}
<h3>All Subforums</h3>
<ul>
  {% for sf in other_subforums %}
  <li><a href="{{ root_path }}subforums/{{ sf.slug }}/index.html">{{ sf.name }}</a>
    <span style="color:var(--color-muted)"> — {{ sf.thread_count }} threads</span></li>
  {% endfor %}
</ul>
{% endif %}
{% endblock %}
```

- [ ] **Step 3: Create `src/templates/subforum.html`**

```html
{% extends "base.html" %}
{% block title %}{{ subforum_name }}{% endblock %}
{% block content %}
<h2>{{ subforum_name }}</h2>
<p style="color:var(--color-muted)">{{ threads|length }} threads · Page {{ page }} of {{ total_pages }}</p>
<table style="width:100%;border-collapse:collapse">
  <thead><tr>
    <th style="text-align:left;padding:0.4rem">Thread</th>
    <th style="text-align:right;padding:0.4rem">Posts</th>
    <th style="text-align:right;padding:0.4rem">First seen</th>
  </tr></thead>
  <tbody>
  {% for t in threads %}
  <tr style="border-top:1px solid #ddd">
    <td style="padding:0.4rem">
      <a href="{{ root_path }}subforums/{{ subforum_slug }}/threads/{{ t.canonical_id }}.html">{{ t.title }}</a>
    </td>
    <td style="text-align:right;padding:0.4rem;color:var(--color-muted)">{{ t.post_count }}</td>
    <td style="text-align:right;padding:0.4rem;color:var(--color-muted)">{{ t.first_seen }}</td>
  </tr>
  {% endfor %}
  </tbody>
</table>
{% if total_pages > 1 %}
<div style="margin-top:1rem">
  {% if page > 1 %}<a href="{{ root_path }}subforums/{{ subforum_slug }}/index-{{ page - 1 }}.html">← Previous</a> {% endif %}
  {% if page < total_pages %}<a href="{{ root_path }}subforums/{{ subforum_slug }}/index-{{ page + 1 }}.html">Next →</a>{% endif %}
</div>
{% endif %}
{% endblock %}
```

- [ ] **Step 4: Create `src/templates/thread.html`**

```html
{% extends "base.html" %}
{% block title %}{{ thread_title }}{% endblock %}
{% block content %}
<article data-pagefind-body data-pagefind-filter="subforum:{{ subforum_name }}">
  <h2>{{ thread_title }}</h2>
  <p style="color:var(--color-muted)">
    <a href="{{ root_path }}subforums/{{ subforum_slug }}/index.html">{{ subforum_name }}</a>
    · {{ posts|length }} posts
  </p>
  {% for post in posts %}
  <div style="margin:1.5rem 0;padding:1rem;background:var(--color-surface);border-radius:var(--radius);border-left:3px solid var(--color-accent)">
    <div style="margin-bottom:0.5rem;color:var(--color-muted);font-size:0.85rem">
      <strong><span data-pagefind-meta="author">{{ post.username }}</span></strong>
      {% if post.posted_at %} · {{ post.posted_at }}{% endif %}
      {% if post.is_duplicate %} <em style="color:#999">[duplicate snapshot]</em>{% endif %}
    </div>
    <div>{{ post.body_html | safe }}</div>
  </div>
  {% endfor %}
</article>
{% endblock %}
```

- [ ] **Step 5: Create `src/templates/search.html`**

```html
{% extends "base.html" %}
{% block title %}Search{% endblock %}
{% block head %}
<link href="{{ root_path }}pagefind/pagefind-ui.css" rel="stylesheet">
{% endblock %}
{% block content %}
<h2>Search the Archive</h2>
<div id="search"></div>
<script src="{{ root_path }}pagefind/pagefind-ui.js"></script>
<script>
  new PagefindUI({
    element: "#search",
    showImages: false,
    filters: { subforum: "Subforum" }
  });
</script>
{% endblock %}
```

- [ ] **Step 6: Commit templates**

```bash
git add src/templates/
git commit -m "feat: add Jinja2 templates for static site"
```

---

### Task 14: Generator

**Files:**
- Create: `src/generator.py`
- Create: `tests/test_generator.py`

**Priority subforums** (for pinning and first-class ordering):
```python
PRIORITY_SUBFORUMS = {
    "cheap post forum", "cpf", "journals", "theology",
    "prayer requests", "testimonies/sharing", "testimonies",
    "philosophy", "current events",
}
```

Slug generation: lowercase, spaces → hyphens, strip non-alphanumeric except hyphens.

- [ ] **Step 1: Write failing tests — create `tests/test_generator.py`**

```python
"""Tests for the generator phase."""
from pathlib import Path

from src.lib.db import create_schema, get_connection, insert_subforum, insert_thread, insert_post, insert_user, insert_snapshot
from src.generator import generate


def _populate_db(conn, db_path: Path):
    sf_id = insert_subforum(conn, "Cheap Post Forum", canonical_id=1)
    t_id = insert_thread(conn, canonical_id=100, title="Hello CGR", subforum_id=sf_id,
                         first_seen="20060101")
    u_id = insert_user(conn, "testuser")
    s_id = insert_snapshot(conn, wayback_url="http://wb/web/20060101/http://cgr.org/t?t=1",
                            original_url="http://cgr.org/t?t=1", crawl_timestamp="20060101")
    insert_post(conn, thread_id=t_id, user_id=u_id,
                body_html="<p>Hello world</p>", body_text="Hello world", snapshot_id=s_id)


def test_generate_creates_index(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    assert (site_dir / "index.html").exists()


def test_generate_creates_subforum_index(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    assert (site_dir / "subforums" / "cheap-post-forum" / "index.html").exists()


def test_generate_creates_thread_page(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    thread_page = site_dir / "subforums" / "cheap-post-forum" / "threads" / "100.html"
    assert thread_page.exists()
    assert "Hello world" in thread_page.read_text()


def test_generate_creates_search_page(tmp_path: Path):
    db_path = tmp_path / "test.db"
    site_dir = tmp_path / "site"
    with get_connection(db_path) as conn:
        create_schema(conn)
        _populate_db(conn, db_path)
    generate(db_path=db_path, output_dir=site_dir, target="local")
    assert (site_dir / "search.html").exists()
```

- [ ] **Step 2: Run — confirm ImportError**

```bash
pytest tests/test_generator.py -v
```

- [ ] **Step 3: Implement `src/generator.py`**

```python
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

console = Console()


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _root_path(target: str) -> str:
    return "/" if target == "github-pages" else "../../"


def generate(
    db_path: Path = DB_PATH,
    output_dir: Path = OUTPUT_DIR,
    target: Literal["github-pages", "local"] = "github-pages",
) -> None:
    """Generate the full static site from the SQLite database.

    Args:
        db_path: Path to the SQLite database.
        output_dir: Root directory to write the site into.
        target: 'github-pages' uses root-relative paths; 'local' uses relative paths.
    """
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=True)
    root = "/" if target == "github-pages" else ""

    with get_connection(db_path) as conn:
        create_schema(conn)
        _generate_all(conn, env, output_dir, root)

    console.print(f"[green]Site generated:[/green] {output_dir}")


def _generate_all(conn: sqlite3.Connection, env: Environment, output_dir: Path, root: str) -> None:
    subforums = conn.execute("""
        SELECT sf.id, sf.name,
               COUNT(DISTINCT t.id) AS thread_count
        FROM subforums sf
        LEFT JOIN threads t ON t.subforum_id = sf.id
        GROUP BY sf.id
        ORDER BY sf.name
    """).fetchall()

    priority = [sf for sf in subforums if sf["name"].lower() in PRIORITY_SUBFORUM_NAMES]
    other = [sf for sf in subforums if sf["name"].lower() not in PRIORITY_SUBFORUM_NAMES]

    priority_ctx = [{"name": sf["name"], "slug": _slugify(sf["name"]),
                     "thread_count": sf["thread_count"]} for sf in priority]
    other_ctx = [{"name": sf["name"], "slug": _slugify(sf["name"]),
                  "thread_count": sf["thread_count"]} for sf in other]

    # index.html
    tmpl = env.get_template("index.html")
    (output_dir / "index.html").parent.mkdir(parents=True, exist_ok=True)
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
        _generate_subforum(conn, env, output_dir, root, sf)


def _generate_subforum(conn: sqlite3.Connection, env: Environment, output_dir: Path,
                        root: str, sf) -> None:
    slug = _slugify(sf["name"])
    sf_dir = output_dir / "subforums" / slug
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
            tmpl.render(subforum_name=sf["name"], subforum_slug=slug,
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
                               subforum_slug=slug, posts=posts_ctx, root_path=root),
            encoding="utf-8",
        )


@click.command()
@click.option("--db", type=click.Path(path_type=Path), default=DB_PATH, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=OUTPUT_DIR, show_default=True)
@click.option("--target", type=click.Choice(["github-pages", "local"]), default="github-pages", show_default=True)
def main(db: Path, output: Path, target: str) -> None:
    """Phase 4: Generate static site from the SQLite database."""
    generate(db_path=db, output_dir=output, target=target)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run — confirm 4 tests PASS**

```bash
pytest tests/test_generator.py -v
```

- [ ] **Step 5: Run all tests**

```bash
pytest -v
```

- [ ] **Step 6: Commit**

```bash
git add src/generator.py tests/test_generator.py
git commit -m "feat: add Phase 4 static site generator"
```

---

## Chunk 9: Status Dashboard and Integration Test

### Task 15: Status dashboard

**Files:**
- Create: `src/status.py`

- [ ] **Step 1: Implement `src/status.py`**

No tests for this — it is a read-only reporting tool that wraps the manifest and DB.

```python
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
```

- [ ] **Step 2: Verify it runs without error against the live data dir**

```bash
python src/status.py
```

- [ ] **Step 3: Commit**

```bash
git add src/status.py
git commit -m "feat: add pipeline status dashboard"
```

---

### Task 16: Integration test

**Files:**
- Create: `tests/integration/test_pipeline.py`

**What it tests:** All five phases run end-to-end on a tiny synthetic dataset (one subforum, two threads, two posts each). Asserts the generated HTML exists, contains expected content, and includes Pagefind attributes.

- [ ] **Step 1: Write integration test**

Create `tests/integration/test_pipeline.py`:

```python
"""End-to-end integration test: full pipeline on a tiny synthetic dataset."""
import shutil
from pathlib import Path

import pytest

from src.lib.db import create_schema, get_connection, insert_subforum, insert_thread, insert_post, insert_user, insert_snapshot
from src.lib.manifest import Manifest, ManifestEntry
from src.parser import parse_all
from src.deduplicator import deduplicate
from src.generator import generate


SAMPLE_HTML = """<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Integration Thread - CGR Forums</title>
</head><body>
<table><tr class="alt1">
  <td class="alt2"><div id="postmenu_9001"><a href="member.php?u=1">integration_user</a></div></td>
  <td class="alt1">
    <div id="post_message_9001">Integration test post content</div>
    <div class="smallfont">06-01-2006, 09:00 AM</div>
  </td>
</tr></table>
</body></html>"""


@pytest.fixture
def pipeline_workspace(tmp_path: Path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    html_file = raw_dir / "thread_9001.html"
    html_file.write_text(SAMPLE_HTML)

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=9001",
        timestamp="20060601", status="success", local_path=str(html_file),
    ))
    m.save()

    return {"manifest": manifest_path, "db": tmp_path / "cgr.db",
            "site": tmp_path / "site", "tmp": tmp_path}


def test_full_pipeline(pipeline_workspace):
    ws = pipeline_workspace

    # Phase 2: parse
    parse_all(manifest_path=ws["manifest"], db_path=ws["db"],
              error_log_path=ws["tmp"] / "parse_errors.log")

    with get_connection(ws["db"]) as conn:
        post_count = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    assert post_count >= 1

    # Phase 3: dedup
    with get_connection(ws["db"]) as conn:
        deduplicate(conn=conn, decision_log_path=ws["tmp"] / "dedup.log")

    # Phase 4: generate
    generate(db_path=ws["db"], output_dir=ws["site"], target="local")

    assert (ws["site"] / "index.html").exists()
    assert (ws["site"] / "search.html").exists()

    # Find the generated subforum and thread dirs
    subforum_dirs = list((ws["site"] / "subforums").iterdir())
    assert len(subforum_dirs) >= 1

    thread_files = list(subforum_dirs[0].glob("threads/*.html"))
    assert len(thread_files) >= 1

    thread_html = thread_files[0].read_text()
    assert "integration_user" in thread_html
    assert "Integration test post content" in thread_html
    assert "data-pagefind-body" in thread_html
```

- [ ] **Step 2: Run integration test**

```bash
pytest tests/integration/test_pipeline.py -v
```

Expected: PASS.

- [ ] **Step 3: Run full test suite**

```bash
pytest -v
```

Expected: all tests pass.

- [ ] **Step 4: Final commit**

```bash
git add tests/integration/test_pipeline.py
git commit -m "test: add end-to-end integration test for full pipeline"
```

---

### Task 17: Check downloader progress and run remaining phases

- [ ] **Step 1: Check how the download is going**

```bash
python src/status.py
tail -20 /data/cgr-archive/downloader.log
```

- [ ] **Step 2: Once downloads are substantially complete, run Phase 2**

```bash
python src/parser.py
```

- [ ] **Step 3: Run Phase 3**

```bash
python src/deduplicator.py
```

- [ ] **Step 4: Run Phase 4 for local preview**

```bash
python src/generator.py --target local --output /tmp/cgr-preview
cd /tmp/cgr-preview && python -m http.server 8080
# Browse to http://localhost:8080
```

- [ ] **Step 5: Run Phase 4 for GitHub Pages**

```bash
python src/generator.py --target github-pages --output ~/CGRchive/docs
git add docs/
git commit -m "feat: initial site generation from Wayback Machine archive"
git push
```

- [ ] **Step 6: Enable GitHub Pages from `docs/` folder in repo settings**

In GitHub repository settings → Pages → Source: Deploy from branch → branch: `master` → folder: `/docs`.
