"""Extractor dispatcher: route HTML to the correct platform extractor."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from src.lib.models import ExtractedPage
from src.lib.platform import detect_platform_from_soup
from src.lib.extractors import vbulletin_early, vbulletin_late, movabletype

_EXTRACTORS = {
    "vbulletin_early": vbulletin_early.extract,
    "vbulletin_late": vbulletin_late.extract,
    "movabletype": movabletype.extract,
}

_FORUM_ID_RE = re.compile(r"[?&]f=(\d+)")


def _extract_subforum(soup: BeautifulSoup) -> tuple[str | None, int | None, str | None, int | None]:
    """Return (name, canonical_forum_id, parent_name, parent_forum_id) for the thread's subforum.

    Reads the breadcrumb nav — every vBulletin thread page has forumdisplay.php
    links whose text is the subforum name.  The deepest non-markr link is the
    thread's direct parent forum; the second-deepest is its parent.

    Collects unique forum IDs in breadcrumb order (first appearance), preferring
    links that carry non-empty anchor text so we can build URL slugs.
    """
    links = [
        a for a in soup.find_all("a", href=True)
        if "forumdisplay" in a.get("href", "")
        and "markr" not in a.get("href", "")
    ]

    fid_order: list[int] = []
    fid_to_name: dict[int, str | None] = {}
    for a in links:
        m = _FORUM_ID_RE.search(a.get("href", ""))
        if not m:
            continue
        fid = int(m.group(1))
        name = a.get_text(strip=True) or None
        if fid not in fid_to_name:
            fid_order.append(fid)
            fid_to_name[fid] = name
        elif name and not fid_to_name[fid]:
            fid_to_name[fid] = name

    if not fid_order:
        return None, None, None, None

    child_fid = fid_order[-1]
    child_name = fid_to_name[child_fid]

    if len(fid_order) >= 2:
        parent_fid = fid_order[-2]
        parent_name = fid_to_name[parent_fid]
    else:
        parent_fid, parent_name = None, None

    return child_name, child_fid, parent_name, parent_fid


def extract_page(html: str, source_url: str) -> tuple[ExtractedPage, str]:
    """Detect platform, extract page data, and populate subforum fields.

    Parses the HTML exactly once; passes the same soup object to both the
    platform extractor and the subforum breadcrumb extractor.

    Returns:
        (ExtractedPage, platform_hint_string)
    """
    soup = BeautifulSoup(html, "lxml")
    platform = detect_platform_from_soup(soup)
    extractor = _EXTRACTORS.get(platform)
    if extractor is None:
        return ExtractedPage(thread_title=""), platform
    page = extractor(soup, source_url)
    page.subforum_name, page.subforum_canonical_id, \
        page.parent_subforum_name, page.parent_subforum_canonical_id = _extract_subforum(soup)
    return page, platform
