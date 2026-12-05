"""Reading a web page as text.

The model cannot use markup, and most of a modern page's bytes are scripts and
styles it would never read anyway. So the page is fetched, its visible text is
kept, and the rest is thrown away before any of it reaches a prompt.

Stdlib only, on purpose: a page that needs a browser to render is a page this
tool honestly says it could not read, rather than one it pretends to.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlparse

from aos.ports.execution import ToolResult

TIMEOUT_SECONDS = 20
MAX_TEXT_CHARS = 20_000
# Enough for any real article; a page bigger than this is mostly not text.
MAX_DOWNLOAD_BYTES = 3_000_000
# Generic on purpose: nothing in it identifies the machine or its owner.
USER_AGENT = "Mozilla/5.0 (compatible; personal-assistant-fetch/1.0)"

_HIDDEN = frozenset({"script", "style", "noscript", "svg", "template", "iframe", "head"})
_BLOCK = frozenset(
    {"p", "div", "br", "li", "ul", "ol", "tr", "section", "article", "header", "footer",
     "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote", "pre", "nav", "main"}
)  # fmt: skip


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._hidden_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag == "title":
            self._in_title = True
        elif tag in _HIDDEN:
            self._hidden_depth += 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag in _HIDDEN:
            self._hidden_depth = max(0, self._hidden_depth - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        # The title sits inside <head>, which is otherwise hidden.
        if self._in_title:
            self.title += data
        elif self._hidden_depth == 0:
            self.parts.append(data)

    def text(self) -> str:
        joined = "".join(self.parts)
        lines = (re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in joined.split("\n"))
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def readable(html: str) -> tuple[str, str]:
    """(title, visible text) of an HTML document."""
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return parser.title.strip(), parser.text()


@dataclass(frozen=True)
class WebFetch:
    @property
    def name(self) -> str:
        return "web.fetch"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        url = inputs.get("url", "").strip()
        if urlparse(url).scheme not in {"http", "https"} or not urlparse(url).netloc:
            return ToolResult(ok=False, error="only http and https URLs", stage="inputs")

        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
        try:
            # The scheme is checked above, so this cannot be turned on a local file.
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                final_url = str(response.geturl())
                kind = str(response.headers.get_content_type())
                charset = response.headers.get_content_charset() or "utf-8"
                body: bytes = response.read(MAX_DOWNLOAD_BYTES)
        except urllib.error.HTTPError as failure:
            return ToolResult(ok=False, error=f"{url} answered {failure.code}", stage="fetch")
        except (urllib.error.URLError, TimeoutError, OSError) as failure:
            return ToolResult(ok=False, error=f"could not reach {url}: {failure}", stage="fetch")

        if not kind.startswith("text/") and kind not in {
            "application/xhtml+xml",
            "application/json",
        }:
            return ToolResult(ok=False, error=f"{url} is {kind}, not a page", stage="type")
        try:
            decoded = body.decode(charset, errors="replace")
        except LookupError:  # a charset name Python does not know
            decoded = body.decode("utf-8", errors="replace")

        title, text = readable(decoded) if "html" in kind else ("", decoded)
        if len(text) > MAX_TEXT_CHARS:
            text = text[:MAX_TEXT_CHARS] + f"\n... trimmed, {len(text)} chars total"
        return ToolResult(
            ok=True,
            outputs={"url": final_url, "title": title, "text": text or "(no visible text)"},
        )
