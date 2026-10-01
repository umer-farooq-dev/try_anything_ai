"""Safe markdown for staff-written pages and emails (ADR-026): raw HTML is never passed through, and
markdown-it's link validation drops javascript:, vbscript:, file: and non-image data: URLs."""

from markdown_it import MarkdownIt

_md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table")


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
