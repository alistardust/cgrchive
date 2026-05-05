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
