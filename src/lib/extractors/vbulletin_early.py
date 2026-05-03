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
