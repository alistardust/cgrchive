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

    def all_entries(self) -> list[ManifestEntry]:
        return list(self._entries.values())

    def stats(self) -> dict[str, int]:
        counts: dict[str, int] = {"pending": 0, "success": 0, "failed": 0, "skipped": 0}
        for e in self._entries.values():
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts
