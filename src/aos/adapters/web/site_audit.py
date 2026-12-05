"""Auditing a live store site over plain HTTP, politely and read-only.

GET and HEAD only, one request a second, robots.txt honoured, at most 60
requests and 3 minutes per audit, and never off the site's own host. No
browser: what is measured is what the server sends, which keeps this light on
the PC and is also what a search engine reads first.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urljoin, urlsplit

from aos.adapters.web.site_findings import findings_for
from aos.adapters.web.site_pages import Crawl, page_record, summarise
from aos.adapters.web.site_parse import parse_page, same_site
from aos.ports.web import AuditFailed, WebError

# Clear about what it is; names neither the machine's owner nor the assistant.
USER_AGENT = "Mozilla/5.0 (compatible; site-audit/1.0; read-only)"
ROBOTS_AGENT = "site-audit"
MAX_REQUESTS = 60
MAX_SECONDS = 180.0
GAP_SECONDS = 1.0
TIMEOUT_SECONDS = 15.0
MAX_HTML_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 5
MAX_LINK_CHECKS = 30
MAX_IMAGE_CHECKS_PER_PAGE = 10


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    url: str
    headers: dict[str, str]
    """Lower-case names."""
    body: bytes = b""
    seconds: float = 0.0


class Http(Protocol):
    def request(self, method: str, url: str, timeout: float) -> Reply:
        """One request, redirects not followed. Raises WebError when nothing answered."""
        ...


class OutOfBudget(RuntimeError):
    """The request cap or the time limit was reached."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        del args, kwargs  # a 3xx comes back as an HTTPError; the crawler follows it itself


class UrllibHttp:
    """`Http` over urllib, with redirects reported rather than followed."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect)

    def request(self, method: str, url: str, timeout: float) -> Reply:
        if urlsplit(url).scheme not in {"http", "https"}:
            raise WebError(f"not an http(s) URL: {url}")
        ask = urllib.request.Request(  # noqa: S310 - scheme checked above
            url, method=method, headers={"User-Agent": USER_AGENT, "Accept": "*/*"}
        )
        started = time.monotonic()
        try:
            with self._opener.open(ask, timeout=timeout) as response:
                body = response.read(MAX_HTML_BYTES) if method == "GET" else b""
                return Reply(response.status, url, _lower(response.headers), body, _since(started))
        except urllib.error.HTTPError as answered:
            return Reply(answered.code, url, _lower(answered.headers), b"", _since(started))
        except (urllib.error.URLError, TimeoutError, OSError) as failure:
            reason = getattr(failure, "reason", None) or failure
            raise WebError(f"{url}: {reason}") from failure


@dataclass
class Polite:
    """Spaces requests a second apart and stops at the request cap or the time limit."""

    http: Http
    max_requests: int = MAX_REQUESTS
    max_seconds: float = MAX_SECONDS
    gap: float = GAP_SECONDS
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    used: int = 0
    _started: float | None = None
    _last: float | None = None

    @property
    def remaining(self) -> int:
        return self.max_requests - self.used

    def elapsed(self) -> float:
        return 0.0 if self._started is None else self.clock() - self._started

    def ask(self, method: str, url: str) -> Reply:
        if self._started is None:
            self._started = self.clock()
        if self.used >= self.max_requests:
            raise OutOfBudget(f"request cap of {self.max_requests} reached")
        if self._last is not None and (wait := self._last + self.gap - self.clock()) > 0:
            self.sleep(wait)
        left = self.max_seconds - self.elapsed()
        if left <= 1:
            raise OutOfBudget(f"time limit of {self.max_seconds:.0f} s reached")
        self.used += 1
        try:
            return self.http.request(method, url, min(TIMEOUT_SECONDS, left))
        finally:
            self._last = self.clock()


@dataclass
class _Robots:
    present: bool | None
    parser: urllib.robotparser.RobotFileParser | None
    sitemaps: list[str] = field(default_factory=list)
    blocked_all: str = ""

    def delay(self) -> float:
        """The Crawl-delay robots.txt asks for, in seconds (0 when it asks none)."""
        found = self.parser.crawl_delay(ROBOTS_AGENT) if self.parser else None
        try:
            return float(found or 0)
        except (TypeError, ValueError):
            return 0.0

    def allows(self, url: str) -> bool:
        if self.blocked_all:
            return False
        return self.parser is None or self.parser.can_fetch(ROBOTS_AGENT, url)


class SiteAuditor:
    """The `SiteAuditor` port: crawl from the homepage and measure each page."""

    def __init__(
        self,
        http: Http | None = None,
        now: Callable[[], datetime] | None = None,
        polite: Callable[[Http], Polite] = Polite,
    ) -> None:
        self._http = http or UrllibHttp()
        self._now = now or (lambda: datetime.now().astimezone())
        self._polite = polite

    def audit(self, url: str, pages: int) -> dict[str, object]:
        start = url.strip() if "://" in url else f"https://{url.strip()}"
        parts = urlsplit(start)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise AuditFailed(f"not a site URL: {url}")
        net = self._polite(self._http)
        crawl = Crawl(start=start, host=parts.hostname, wanted=max(1, pages))
        sitemap: dict[str, object] = {"present": None, "urls": None}
        robots = _Robots(None, None)
        try:
            robots = _robots(net, f"{parts.scheme}://{parts.netloc}/robots.txt")
            if (delay := robots.delay()) > net.gap:
                net.gap = delay
            if robots.blocked_all or not robots.allows(start):
                raise AuditFailed(robots.blocked_all or f"robots.txt disallows {start}")
            home = self._page(net, crawl, robots, start, "home")
            if home.get("error") or home.get("status") != 200 or not home.get("html"):  # noqa: PLR2004
                raise AuditFailed(f"homepage not measurable: {_why(home)}")
            crawl.host = urlsplit(str(home["final_url"])).hostname or crawl.host
            sitemap = _sitemap(net, robots, start, crawl.host)
            self._crawl(net, crawl, robots)
            crawl.check_links(net, robots, MAX_LINK_CHECKS)
            crawl.check_images(net, robots, MAX_IMAGE_CHECKS_PER_PAGE)
        except OutOfBudget as stop:
            if not crawl.pages:
                raise AuditFailed(f"stopped before the homepage: {stop}") from stop
            crawl.notes.append(f"stopped early: {stop}")
        records = [page_record(p, crawl.host) for p in crawl.pages]
        summary = summarise(crawl, records, robots.present, sitemap, net.used, net.elapsed())
        summary["audited_at"] = self._now().isoformat(timespec="seconds")
        return {
            "summary": summary,
            "pages": records,
            "broken_links": crawl.broken,
            "findings": findings_for(summary, records, crawl.broken),
        }

    def _crawl(self, net: Polite, crawl: Crawl, robots: _Robots) -> None:
        while len(crawl.pages) < crawl.wanted and (picked := crawl.next_pick()):
            target, kind = picked
            if not robots.allows(target):
                crawl.skipped.append(target)
                continue
            self._page(net, crawl, robots, target, kind)

    def _page(
        self, net: Polite, crawl: Crawl, robots: _Robots, url: str, kind: str
    ) -> dict[str, object]:
        chain: list[str] = []
        current = url
        page: dict[str, object] = {"url": url, "kind": kind}
        try:
            for _ in range(MAX_REDIRECTS + 1):
                reply = net.ask("GET", current)
                if reply.status not in {301, 302, 303, 307, 308}:
                    break
                nxt = urljoin(current, reply.headers.get("location", ""))
                chain.append(nxt)
                if not same_site(urlsplit(nxt).hostname or "", crawl.host):
                    page["error"] = f"redirects off the site to {nxt}"
                    break
                if not robots.allows(nxt):
                    page["error"] = f"redirects to {nxt}, which robots.txt disallows"
                    break
                current = nxt
        except WebError as failure:
            page["error"] = str(failure)
            reply = None
        if reply is not None:
            page.update(
                final_url=current, status=reply.status, redirects=chain,
                ms=round(reply.seconds * 1000), bytes=len(reply.body),
            )  # fmt: skip
            kind_header = reply.headers.get("content-type", "")
            if reply.status == 200 and "html" in kind_header:  # noqa: PLR2004
                text = reply.body.decode(_charset(kind_header), errors="replace")
                page["html"] = True
                page["facts"] = facts = parse_page(text, current)
                crawl.learn(current, facts)
        crawl.record(page)
        return page


def _robots(net: Polite, url: str) -> _Robots:
    try:
        reply = net.ask("GET", url)
    except WebError as failure:
        return _Robots(None, None, blocked_all=f"could not reach the site ({failure})")
    if reply.status >= 500:  # noqa: PLR2004 - RFC 9309: a server error means stay out
        return _Robots(None, None, blocked_all=f"robots.txt answered {reply.status}")
    if reply.status != 200:  # noqa: PLR2004 - 4xx means no rules
        return _Robots(False, None)
    lines = reply.body.decode("utf-8", errors="replace").splitlines()
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(lines)
    sitemaps = [
        line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("sitemap:")
    ]
    return _Robots(True, parser, sitemaps)


def _sitemap(net: Polite, robots: _Robots, start: str, host: str) -> dict[str, object]:
    own = [s for s in robots.sitemaps if same_site(urlsplit(s).hostname or "", host)]
    url = own[0] if own else urljoin(start, "/sitemap.xml")
    if not robots.allows(url):
        return {"present": None, "urls": None, "url": url, "note": "robots.txt disallows it"}
    try:
        reply = net.ask("GET", url)
    except WebError as failure:
        return {"present": None, "urls": None, "url": url, "note": str(failure)}
    body = reply.body.decode("utf-8", errors="replace")
    present = reply.status == 200 and ("<urlset" in body or "<sitemapindex" in body)  # noqa: PLR2004
    return {"present": present, "urls": body.count("<loc>") if present else 0, "url": url}


def _charset(content_type: str) -> str:
    for part in content_type.split(";"):
        if part.strip().lower().startswith("charset="):
            name = part.split("=", 1)[1].strip().strip("\"'")
            try:
                "".encode(name)
            except LookupError:
                break
            return name
    return "utf-8"


def _why(page: dict[str, object]) -> str:
    if page.get("error"):
        return str(page["error"])
    if page.get("status") != 200:  # noqa: PLR2004
        return f"HTTP {page.get('status')}"
    return "not an HTML page"


def _lower(headers: object) -> dict[str, str]:
    items = getattr(headers, "items", None)
    return {str(k).lower(): str(v) for k, v in items()} if callable(items) else {}


def _since(started: float) -> float:
    return time.monotonic() - started


class FileAuditStore:
    """The `AuditStore` port: data/<env>/sites/<workspace>/<date>.json."""

    def __init__(self, root: Path, now: Callable[[], datetime] | None = None) -> None:
        self._root = root
        self._now = now or (lambda: datetime.now().astimezone())

    def save(self, workspace: str, audit: dict[str, object]) -> Path:
        folder = self._root / workspace
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{self._now():%Y-%m-%d_%H%M%S}.json"
        partial = out.with_name(out.name + ".part")
        partial.write_text(json.dumps(audit, indent=1, default=str), encoding="utf-8")
        partial.replace(out)
        return out

    def latest(self, workspace: str, count: int) -> list[tuple[Path, dict[str, object]]]:
        folder = self._root / workspace
        if not folder.is_dir():
            return []
        found: list[tuple[Path, dict[str, object]]] = []
        for path in sorted(folder.glob("*.json"), reverse=True):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                found.append((path, data))
            if len(found) >= count:
                break
        return found
