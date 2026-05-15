"""Tests for the extractor dispatcher: _extract_subforum and extract_page."""
from bs4 import BeautifulSoup

from src.lib.extractors import _extract_subforum, extract_page
from src.parser import _canonical_id_from_url

# ---------------------------------------------------------------------------
# _extract_subforum
# ---------------------------------------------------------------------------

_BREADCRUMB_HTML = """<!DOCTYPE html><html><body>
<div id="breadcrumb">
  <a href="forumdisplay.php?f=1">CGR Forums</a> &raquo;
  <a href="forumdisplay.php?f=12">Music</a> &raquo;
  <a href="forumdisplay.php?f=452">Cheap Post Forum</a>
  <a href="forumdisplay.php?f=452&amp;markr=1">Mark Forums Read</a>
</div>
</body></html>"""

_NESTED_HTML = """<!DOCTYPE html><html><body>
<div id="breadcrumb">
  <a href="forumdisplay.php?f=1">CGR Forums</a> &raquo;
  <a href="forumdisplay.php?f=12">Music</a> &raquo;
  <a href="forumdisplay.php?f=30">Individual Artists</a> &raquo;
  <a href="forumdisplay.php?f=77">Relient K</a>
</div>
</body></html>"""

_NO_BREADCRUMB_HTML = """<!DOCTYPE html><html><body>
<p>No nav here</p>
</body></html>"""


def test_extract_subforum_returns_most_specific():
    soup = BeautifulSoup(_BREADCRUMB_HTML, "lxml")
    name, fid, parent_name, parent_fid = _extract_subforum(soup)
    assert name == "Cheap Post Forum"
    assert fid == 452


def test_extract_subforum_excludes_markr_links():
    """The markr link should never be returned as the subforum."""
    soup = BeautifulSoup(_BREADCRUMB_HTML, "lxml")
    name, fid, _parent_name, _parent_fid = _extract_subforum(soup)
    assert fid == 452  # not the markr link


def test_extract_subforum_nested_returns_deepest():
    soup = BeautifulSoup(_NESTED_HTML, "lxml")
    name, fid, parent_name, parent_fid = _extract_subforum(soup)
    assert name == "Relient K"
    assert fid == 77
    assert parent_name == "Individual Artists"
    assert parent_fid == 30


def test_extract_subforum_no_breadcrumb_returns_none():
    soup = BeautifulSoup(_NO_BREADCRUMB_HTML, "lxml")
    name, fid, parent_name, parent_fid = _extract_subforum(soup)
    assert name is None
    assert fid is None
    assert parent_name is None
    assert parent_fid is None


# ---------------------------------------------------------------------------
# _canonical_id_from_url
# ---------------------------------------------------------------------------

def test_canonical_id_extracts_t_param():
    assert _canonical_id_from_url("http://cgr.org/showthread.php?t=12345") == 12345


def test_canonical_id_extracts_t_param_with_amp():
    assert _canonical_id_from_url("http://cgr.org/showthread.php?s=abc&t=99") == 99


def test_canonical_id_fallback_for_p_only_url():
    url = "http://cgr.org/showthread.php?p=5555"
    result = _canonical_id_from_url(url)
    assert isinstance(result, int)
    # Fallback is MD5-derived — verify determinism
    assert result == _canonical_id_from_url(url)


def test_canonical_id_fallback_is_deterministic():
    url = "http://cgr.org/showthread.php"
    assert _canonical_id_from_url(url) == _canonical_id_from_url(url)


# ---------------------------------------------------------------------------
# extract_page integration: subforum fields populated end-to-end
# ---------------------------------------------------------------------------

_FULL_THREAD_HTML = """<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Great Tab Thread - CGR Community</title>
</head><body>
<div id="breadcrumb">
  <a href="forumdisplay.php?f=1">CGR Forums</a> &raquo;
  <a href="forumdisplay.php?f=452">Cheap Post Forum</a>
</div>
<table>
  <tr><td class="thead">01-15-2007, 03:00 PM</td></tr>
  <tr>
    <td class="alt2"><div id="postmenu_100"><a href="member.php?u=5">guitarist</a></div></td>
    <td class="alt1">Here is a cool tab!</td>
  </tr>
</table>
</body></html>"""


def test_extract_page_populates_subforum_fields():
    page, platform = extract_page(_FULL_THREAD_HTML, source_url="http://cgr.org/showthread.php?t=42")
    assert page.subforum_name == "Cheap Post Forum"
    assert page.subforum_canonical_id == 452


def test_extract_page_subforum_none_when_no_breadcrumb():
    html = """<!DOCTYPE html><html><head>
<meta name="generator" content="vBulletin 3.0.7">
<title>Plain Thread - CGR Community</title>
</head><body>
<table>
  <tr><td class="thead">01-15-2007, 03:00 PM</td></tr>
  <tr>
    <td class="alt2"><div id="postmenu_1"><a href="member.php?u=1">user</a></div></td>
    <td class="alt1">body text</td>
  </tr>
</table>
</body></html>"""
    page, _ = extract_page(html, source_url="http://cgr.org/showthread.php?t=1")
    assert page.subforum_name is None
    assert page.subforum_canonical_id is None
