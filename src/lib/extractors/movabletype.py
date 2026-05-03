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
