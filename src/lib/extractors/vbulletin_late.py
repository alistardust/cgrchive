"""Extractor for vBulletin late (3.6+) HTML pages."""
from __future__ import annotations

import re
from datetime import datetime
from bs4 import BeautifulSoup, Tag

from src.lib.models import ExtractedPage, ExtractedPost

_POSTMENU_RE = re.compile(r"postmenu_(\d+)")
_DATE_RE = re.compile(r"\d{2}-\d{2}-\d{4},\s+\d{1,2}:\d{2}\s+[AP]M")


def _text(tag: Tag | None) -> str:
    if tag is None:
        return ""
    return " ".join(tag.get_text(separator=" ").split())


def _extract_date(td: Tag) -> str | None:
    """Extract and normalize a date from a thead td, returning ISO 8601 format."""
    if td is None:
        return None
    m = _DATE_RE.search(td.get_text())
    if not m:
        return None
    try:
        return datetime.strptime(m.group(0), "%m-%d-%Y, %I:%M %p").strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    except ValueError:
        return m.group(0)


def extract(html: str, source_url: str) -> ExtractedPage:
    """Extract thread data from a vBulletin late (3.6+) HTML page.

    Structure is the same table layout as the early format (each post in its own
    <table class="tborder"> or <tbody>), but the post body lives in
    div#post_message_NNN inside td.alt1 rather than directly in td.alt1 content.
    """
    soup = BeautifulSoup(html, "lxml")

    title = _text(soup.find("title")).split(" - ")[0].strip()

    posts: list[ExtractedPost] = []
    for postmenu in soup.find_all("div", id=_POSTMENU_RE):
        m = _POSTMENU_RE.search(postmenu.get("id", ""))
        if not m:
            continue
        post_id = m.group(1)

        username_tag = postmenu.find("a", class_="bigusername") or postmenu.find("a")
        username = _text(username_tag) if username_tag else "unknown"

        # Walk up to the row group — either a <tbody> or directly a <table>
        row_group = postmenu.find_parent(["tbody", "table"])
        if not row_group:
            continue
        rows = row_group.find_all("tr", recursive=False)

        # Date from the header row's td.thead
        posted_at: str | None = None
        if rows:
            posted_at = _extract_date(rows[0].find("td", class_="thead"))

        # Body from div#post_message_NNN, falling back to entire td.alt1
        body_html = ""
        body_text = ""
        if len(rows) > 1:
            body_td = rows[1].find("td", class_="alt1")
            if body_td:
                msg_div = body_td.find("div", id=f"post_message_{post_id}")
                content = (msg_div.find(class_="content") if msg_div else None) or msg_div
                if content is None:
                    # Fallback: strip title div and hr, use remaining td content
                    for tag in body_td.find_all("div", class_="smallfont"):
                        tag.decompose()
                    for tag in body_td.find_all("hr"):
                        tag.decompose()
                    content = body_td
                body_html = str(content)
                body_text = _text(content)

        posts.append(ExtractedPost(username=username, body_html=body_html,
                                   body_text=body_text, posted_at=posted_at))

    return ExtractedPage(thread_title=title, posts=posts)
