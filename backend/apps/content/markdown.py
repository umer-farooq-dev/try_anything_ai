"""Safe markdown for staff-written pages and emails (ADR-026, docs/09 §2): raw HTML is never passed through and
links/images may only be http(s), mailto or site-relative — anything else stays inert text."""

from urllib.parse import urlsplit

from markdown_it import MarkdownIt

_SCHEMES = {"http", "https", "mailto"}


def _safe_link(url: str) -> bool:
    url = url.strip()
    if url.startswith("//"):  # protocol-relative: another host without saying which scheme
        return False
    scheme = urlsplit(url).scheme.lower()
    return scheme in _SCHEMES or (not scheme and ":" not in url.split("/")[0])


_md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table")
_md.validateLink = _safe_link  # type: ignore[method-assign]


def render(text: str) -> str:
    return _md.render(text or "")


_SPECIAL = "\\`*_{}[]()#+-.!<>|"


def escape(value: str) -> str:
    """Escape a value inserted into markdown (e.g. a user's name) so it cannot add links or formatting."""
    return "".join(f"\\{char}" if char in _SPECIAL else char for char in str(value))


if __name__ == "__main__":
    assert "<script>" not in render("<script>alert(1)</script>")
    assert "href" not in render("[x](javascript:alert(1))")  # left as inert text, never a link
    assert '<a href="https://example.com">x</a>' in render("[x](https://example.com)")
    assert "<a" not in render(escape("[click](https://evil.example)"))
    assert "href" not in render("[x](ftp://example.com) [y](data:text/html,x) [z](tel:1)")
    assert 'href="/pages/terms/"' in render("[t](/pages/terms/)") and "mailto:" in render("[m](mailto:a@b.c)")
