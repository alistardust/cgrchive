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
