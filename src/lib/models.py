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
    subforum_canonical_id: int | None = None
    parent_subforum_name: str | None = None
    parent_subforum_canonical_id: int | None = None
