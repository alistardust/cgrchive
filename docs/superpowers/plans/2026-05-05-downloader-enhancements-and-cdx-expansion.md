# Downloader Enhancements and CDX Expansion Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `--delay` and `--retry-failed` flags to the downloader, then expand the CDX manifest to cover all forum years from 2000 through 2016.

**Architecture:** The `Manifest` class gains a `reset_failed()` method; the `download_pending` function gains `delay` and `retry_failed` parameters wired to new CLI flags. CDX expansion is an operational procedure run after the code changes are merged.

**Tech Stack:** Python 3.14, Click, requests, pytest, existing `src/downloader.py` + `src/lib/manifest.py` + `tests/test_downloader.py` + `tests/test_manifest.py`

---

## Chunk 1: Manifest and Downloader Enhancements

### Task 1: Add `Manifest.reset_failed()` method

**Files:**
- Modify: `src/lib/manifest.py`
- Modify: `tests/test_manifest.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_manifest.py`:

```python
def test_reset_failed_requeues_failed_entries(tmp_path: Path):
    m = Manifest(path=tmp_path / "manifest.json")
    m.add(ManifestEntry(url="http://cgr.org/t?t=1", timestamp="20060101",
                        status="failed", attempts=3, error="timeout"))
    m.add(ManifestEntry(url="http://cgr.org/t?t=2", timestamp="20060101",
                        status="success"))
    m.add(ManifestEntry(url="http://cgr.org/t?t=3", timestamp="20060101",
                        status="pending"))

    reset_count = m.reset_failed()

    assert reset_count == 1
    assert m.get("http://cgr.org/t?t=1").status == "pending"
    assert m.get("http://cgr.org/t?t=1").error is None
    assert m.get("http://cgr.org/t?t=1").attempts == 0
    assert m.get("http://cgr.org/t?t=2").status == "success"  # unchanged
    assert m.get("http://cgr.org/t?t=3").status == "pending"  # unchanged
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /home/alice/CGRchive/.worktrees/pipeline
pytest tests/test_manifest.py::test_reset_failed_requeues_failed_entries -v
```

Expected: `FAILED` — `AttributeError: 'Manifest' object has no attribute 'reset_failed'`

- [ ] **Step 3: Implement `reset_failed()` in `src/lib/manifest.py`**

Add after the `failed()` method:

```python
def reset_failed(self) -> int:
    """Reset all failed entries to pending for retry.

    Returns:
        Number of entries reset.
    """
    count = 0
    for entry in self._entries.values():
        if entry.status == "failed":
            entry.status = "pending"
            entry.error = None
            entry.attempts = 0
            count += 1
    return count
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_manifest.py::test_reset_failed_requeues_failed_entries -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full test suite to confirm no regressions**

```bash
pytest tests/test_manifest.py -v
```

Expected: All existing manifest tests pass.

- [ ] **Step 6: Commit**

```bash
git add src/lib/manifest.py tests/test_manifest.py
git commit -m "feat(manifest): add reset_failed() method to requeue failed entries"
```

---

### Task 2: Add `--delay` flag to downloader

**Files:**
- Modify: `src/downloader.py`
- Modify: `tests/test_downloader.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_downloader.py`:

```python
@resp_mock.activate
def test_custom_delay_is_used(tmp_path: Path, monkeypatch):
    sleep_calls: list[float] = []
    monkeypatch.setattr("src.downloader.time.sleep", lambda s: sleep_calls.append(s))

    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=10",
        timestamp="20060315", status="pending",
    ))
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=10",
        body=b"<html>ok</html>", status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, delay=2.5)

    assert any(s == 2.5 for s in sleep_calls)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_downloader.py::test_custom_delay_is_used -v
```

Expected: `FAILED` — `TypeError: download_pending() got an unexpected keyword argument 'delay'`

- [ ] **Step 3: Add `delay` parameter to `_fetch_one` and `download_pending`**

In `src/downloader.py`, change `_fetch_one` signature and body:

```python
def _fetch_one(
    entry: ManifestEntry, raw_dir: Path, session: requests.Session, delay: float = RATE_LIMIT_DELAY
) -> ManifestEntry:
    """Fetch a single snapshot, retrying on transient errors."""
    wayback_url = f"http://web.archive.org/web/{entry.timestamp}/{entry.url}"
    local_path = _local_path_for(wayback_url, raw_dir)

    if local_path.exists() and local_path.stat().st_size > 0:
        entry.status = "success"
        entry.local_path = str(local_path)
        return entry

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            time.sleep(delay)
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
```

Change `download_pending` signature and the `executor.submit` call:

```python
def download_pending(
    manifest_path: Path = MANIFEST_PATH,
    raw_dir: Path = RAW_DIR,
    failed_log_path: Path = FAILED_LOG_PATH,
    max_workers: int = 3,
    delay: float = RATE_LIMIT_DELAY,
) -> Manifest:
    """Download all pending manifest entries.

    Args:
        manifest_path: Path to the manifest JSON.
        raw_dir: Root directory for raw HTML files.
        failed_log_path: Path to write failed URL log.
        max_workers: Concurrent download threads.
        delay: Seconds to sleep between requests per worker.

    Returns:
        Updated Manifest instance.
    """
```

Update the `executor.submit` line:

```python
futures = {executor.submit(_fetch_one, e, raw_dir, session, delay): e for e in pending}
```

Wire the CLI flag in `main`:

```python
@click.option("--delay", type=float, default=RATE_LIMIT_DELAY, show_default=True,
              help="Seconds between requests per worker (increase to avoid rate limiting)")
def main(manifest: Path, raw_dir: Path, workers: int, delay: float) -> None:
    """Phase 1: Download Wayback Machine snapshots from the manifest."""
    logging.basicConfig(level=logging.INFO)
    download_pending(manifest_path=manifest, raw_dir=raw_dir, max_workers=workers, delay=delay)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
pytest tests/test_downloader.py::test_custom_delay_is_used -v
```

Expected: `PASSED`

- [ ] **Step 5: Run full downloader test suite**

```bash
pytest tests/test_downloader.py -v
```

Expected: All 6 tests pass.

- [ ] **Step 6: Commit**

```bash
git add src/downloader.py tests/test_downloader.py
git commit -m "feat(downloader): add --delay flag for configurable rate limiting"
```

---

### Task 3: Add `--retry-failed` flag to downloader

**Files:**
- Modify: `src/downloader.py`
- Modify: `tests/test_downloader.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_downloader.py`:

```python
@resp_mock.activate
def test_retry_failed_requeues_and_downloads(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=20",
        timestamp="20060315", status="failed", attempts=3, error="timeout",
    ))
    m.save()

    resp_mock.add(
        resp_mock.GET,
        "http://web.archive.org/web/20060315/http://www.christianguitar.org/forums/showthread.php?t=20",
        body=b"<html>recovered</html>", status=200,
    )

    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, retry_failed=True)

    entry = Manifest(path=manifest_path).get(
        "http://www.christianguitar.org/forums/showthread.php?t=20"
    )
    assert entry.status == "success"


def test_retry_failed_false_leaves_failed_entries(tmp_path: Path):
    manifest_path = tmp_path / "manifest.json"
    m = Manifest(path=manifest_path)
    m.add(ManifestEntry(
        url="http://www.christianguitar.org/forums/showthread.php?t=21",
        timestamp="20060315", status="failed", attempts=3,
    ))
    m.save()

    # No HTTP mock — would raise if a request were attempted
    download_pending(manifest_path=manifest_path, raw_dir=tmp_path / "raw",
                     max_workers=1, retry_failed=False)

    entry = Manifest(path=manifest_path).get(
        "http://www.christianguitar.org/forums/showthread.php?t=21"
    )
    assert entry.status == "failed"  # untouched
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_downloader.py::test_retry_failed_requeues_and_downloads tests/test_downloader.py::test_retry_failed_false_leaves_failed_entries -v
```

Expected: `FAILED` — `TypeError: download_pending() got an unexpected keyword argument 'retry_failed'`

- [ ] **Step 3: Add `retry_failed` parameter to `download_pending` and wire CLI flag**

Add `retry_failed: bool = False` to `download_pending` signature and docstring:

```python
def download_pending(
    manifest_path: Path = MANIFEST_PATH,
    raw_dir: Path = RAW_DIR,
    failed_log_path: Path = FAILED_LOG_PATH,
    max_workers: int = 3,
    delay: float = RATE_LIMIT_DELAY,
    retry_failed: bool = False,
) -> Manifest:
    """Download all pending manifest entries.

    Args:
        manifest_path: Path to the manifest JSON.
        raw_dir: Root directory for raw HTML files.
        failed_log_path: Path to write failed URL log.
        max_workers: Concurrent download threads.
        delay: Seconds to sleep between requests per worker.
        retry_failed: If True, reset failed entries to pending before downloading.

    Returns:
        Updated Manifest instance.
    """
    manifest = Manifest(path=manifest_path)

    if retry_failed:
        reset_count = manifest.reset_failed()
        if reset_count:
            console.print(f"[cyan]Retrying {reset_count} previously failed URLs.[/cyan]")

    pending = manifest.pending()

    if not pending:
        console.print("[yellow]No pending URLs to download.[/yellow]")
        return manifest

    session = requests.Session()
    session.headers["User-Agent"] = "CGRchive-research-bot/0.1"

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_fetch_one, e, raw_dir, session, delay): e for e in pending}
        completed = 0
        for future in track(as_completed(futures), description="Downloading...", total=len(futures)):
            manifest.add(future.result())
            completed += 1
            if completed % SAVE_INTERVAL == 0:
                manifest.save()
                log.info("Checkpoint: saved manifest at %d completed", completed)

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
```

Add the CLI flag in `main`:

```python
@click.option("--retry-failed", is_flag=True, default=False,
              help="Reset previously failed entries to pending and retry them")
def main(manifest: Path, raw_dir: Path, workers: int, delay: float, retry_failed: bool) -> None:
    """Phase 1: Download Wayback Machine snapshots from the manifest."""
    logging.basicConfig(level=logging.INFO)
    download_pending(
        manifest_path=manifest, raw_dir=raw_dir, max_workers=workers,
        delay=delay, retry_failed=retry_failed,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_downloader.py::test_retry_failed_requeues_and_downloads tests/test_downloader.py::test_retry_failed_false_leaves_failed_entries -v
```

Expected: Both `PASSED`

- [ ] **Step 5: Run full test suite**

```bash
pytest -v
```

Expected: All 66+ tests pass, 0 failures.

- [ ] **Step 6: Commit**

```bash
git add src/downloader.py tests/test_downloader.py
git commit -m "feat(downloader): add --retry-failed flag to requeue and retry failed downloads"
```

---

## Chunk 2: CDX Expansion Procedure

This chunk is **operational** — no code changes. Run after Chunk 1 is merged to master.

The CDX scout already accepts `--from-date` / `--to-date` flags. Run it once per era to add new URLs to the manifest without touching already-downloaded entries.

### Task 4: Scout all missing CDX windows

**Files:**
- No code changes — operational procedure only.

- [ ] **Step 1: Verify Chunk 1 is on master and working directory is correct**

```bash
cd /home/alice/CGRchive/.worktrees/pipeline
git log --oneline -3
pytest -q
```

Expected: Chunk 1 commits visible, all tests pass.

- [ ] **Step 2: Scout 2000–2004 (pre-golden era)**

```bash
python -m src.cdx_scout --from-date 20000101 --to-date 20041231
```

Expected: Console prints new URLs added. Manifest grows. Some years may have very few snapshots (Wayback Machine coverage was sparse pre-2004).

- [ ] **Step 3: Scout 2008 (golden era extension)**

```bash
python -m src.cdx_scout --from-date 20080101 --to-date 20081231
```

- [ ] **Step 4: Scout 2009–2010 (post-hack transition)**

```bash
python -m src.cdx_scout --from-date 20090101 --to-date 20101231
```

- [ ] **Step 5: Scout 2011–2016 (later years)**

```bash
python -m src.cdx_scout --from-date 20110101 --to-date 20161231
```

- [ ] **Step 6: Verify manifest totals**

```bash
python3 -c "
import json
from pathlib import Path
from collections import Counter
m = json.loads(Path('/data/cgr-archive/manifest.json').read_text())
status = Counter(v['status'] for v in m.values())
print(f'Total: {len(m):,}')
for s, c in sorted(status.items()):
    print(f'  {s}: {c:,}')
"
```

Expected: Total significantly larger than 32,270. New entries all have `status: pending`.

- [ ] **Step 7: Start slow download run (leave running overnight)**

```bash
cd /home/alice/CGRchive/.worktrees/pipeline
nohup env PYTHONPATH=/home/alice/CGRchive/.worktrees/pipeline \
  python -m src.downloader --workers 1 --delay 2.0 --retry-failed \
  >> /data/cgr-archive/downloader.log 2>&1 &
echo "PID: $!"
```

`--delay 2.0` = 2 seconds between requests, well within archive.org's tolerance.
`--retry-failed` = picks up the existing 1,030 failed entries too.

- [ ] **Step 8: After download completes, run incremental parse**

```bash
cd /home/alice/CGRchive/.worktrees/pipeline
python -m src.parser --incremental --workers 4
```

Expected: New posts/threads added to `cgr.db` without wiping existing data.

- [ ] **Step 9: Check updated stats**

```bash
python -m src.status
```

Expected: Thread, post, and user counts higher than the baseline of 13,286 / 256,152 / 5,009.
