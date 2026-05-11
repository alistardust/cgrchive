"""Platform detection for ChristianGuitar.org forum HTML snapshots."""
from __future__ import annotations

import re
from typing import Literal

from bs4 import BeautifulSoup

PlatformHint = Literal["vbulletin_early", "vbulletin_late", "movabletype", "unknown"]

_VB_RE = re.compile(r"vBulletin\s+([\d.]+)", re.IGNORECASE)
_MT_RE = re.compile(r"Movable Type", re.IGNORECASE)


def detect_platform_from_soup(soup: BeautifulSoup) -> PlatformHint:
    """Detect platform from an already-parsed BeautifulSoup object.

    Avoids re-parsing when the caller has already built the soup tree.
    """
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


def detect_platform(html: str) -> PlatformHint:
    """Detect which forum platform generated the given HTML.

    Priority: <meta name="generator"> → structural markers.

    Returns one of 'vbulletin_early', 'vbulletin_late', 'movabletype', or 'unknown'.
    """
    return detect_platform_from_soup(BeautifulSoup(html, "lxml"))
