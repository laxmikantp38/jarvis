"""Reading public pages and files over plain HTTP.

One fetcher for every adapter that needs the open web, so the timeout, size
cap and identity live in one place. A failure is a `WebError`, never an empty
string - the caller must be able to tell "nothing there" from "could not ask".
"""

from __future__ import annotations

import logging
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from aos.ports.web import WebError

log = logging.getLogger(__name__)

# A plain desktop browser string: some storefront CDNs refuse unknown agents,
# and nothing here should identify the person running it.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
TIMEOUT_SECONDS = 20
MAX_TEXT_BYTES = 5 * 1024 * 1024
CHUNK = 64 * 1024
_SKIPPED_TAGS = frozenset({"script", "style", "noscript", "template", "svg"})
_BLOCK_TAGS = frozenset({"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section"})


class UrlFetcher:
    """The `Fetcher` port over urllib."""

    def __init__(self, timeout: float = TIMEOUT_SECONDS, max_bytes: int = MAX_TEXT_BYTES) -> None:
        self._timeout = timeout
        self._max_bytes = max_bytes

    def text(self, url: str) -> str:
        _require_http(url)
        try:
            with urllib.request.urlopen(  # noqa: S310 - scheme checked by _require_http
                _request(url), timeout=self._timeout
            ) as response:
                raw: bytes = response.read(self._max_bytes + 1)
                charset = response.headers.get_content_charset() or "utf-8"
        except (urllib.error.URLError, TimeoutError, OSError) as failure:
            raise WebError(f"could not fetch {url}: {_reason(failure)}") from failure
        if len(raw) > self._max_bytes:
            raise WebError(f"{url} is larger than {self._max_bytes} bytes")
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            # A server naming a charset Python has never heard of.
            return raw.decode("utf-8", errors="replace")

    def download(self, url: str, out: Path) -> Path:
        """Save `url` to `out`. A local path (or file:// URL) is copied instead."""
        out.parent.mkdir(parents=True, exist_ok=True)
        local = _local_path(url)
        if local is not None:
            if not local.is_file():
                raise WebError(f"no such file: {local}")
            shutil.copyfile(local, out)
            return out
        _require_http(url)
        partial = out.with_name(out.name + ".part")
        try:
            with (
                urllib.request.urlopen(  # noqa: S310 - scheme checked by _require_http
                    _request(url), timeout=self._timeout
                ) as response,
                partial.open("wb") as sink,
            ):
                shutil.copyfileobj(response, sink, CHUNK)
        except (urllib.error.URLError, TimeoutError, OSError) as failure:
            partial.unlink(missing_ok=True)
            raise WebError(f"could not download {url}: {_reason(failure)}") from failure
        # Renamed only when complete, so a half file never looks like a good one.
        partial.replace(out)
        log.debug("downloaded %s -> %s", url, out)
        return out


def html_to_text(html: str, limit: int = 20000) -> str:
    """The readable words of a page, without scripts, styles or markup."""
    parser = _TextParser()
    parser.feed(html)
    parser.close()
    lines = (
        re.sub(r"[ \t\f\v\r]+", " ", line).strip() for line in "".join(parser.parts).split("\n")
    )
    text = "\n".join(line for line in lines if line)
    return text[:limit]


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skipping += 1
        else:
            self.parts.append(_separator(tag))

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self._skipping = max(self._skipping - 1, 0)
        else:
            self.parts.append(_separator(tag))

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)


def _separator(tag: str) -> str:
    # Inline tags still separate words: storefront nav links sit flush together.
    return "\n" if tag in _BLOCK_TAGS else " "


def _request(url: str) -> urllib.request.Request:
    # Every caller has passed the URL through _require_http first.
    return urllib.request.Request(  # noqa: S310
        url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"}
    )


def _require_http(url: str) -> None:
    # urlopen would happily read file:// or ftp://; only the web is in scope here.
    if urllib.parse.urlsplit(url).scheme not in {"http", "https"}:
        raise WebError(f"not an http(s) URL: {url}")


def _local_path(url: str) -> Path | None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "file":
        return Path(urllib.request.url2pathname(parts.path))
    # A one-letter scheme is a Windows drive ("C:\\..."), not a protocol.
    if parts.scheme in {"http", "https"}:
        return None
    if not parts.scheme or len(parts.scheme) == 1:
        return Path(url)
    return None


def _reason(failure: BaseException) -> str:
    if isinstance(failure, urllib.error.HTTPError):
        return f"HTTP {failure.code} {failure.reason}"
    if isinstance(failure, urllib.error.URLError):
        return str(failure.reason)
    return str(failure) or type(failure).__name__
