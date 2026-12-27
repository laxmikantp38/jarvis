"""The browser.* tools. Each reads the page back before it says done."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote_plus, urlsplit

from aos.adapters.browser.base import (
    DONE,
    UNVERIFIED,
    BrowserTool,
    address_of,
    answer,
    fail,
)
from aos.adapters.browser.controls import ClickTool, FillTool
from aos.adapters.browser.page_scripts import BODY_TEXT, SCROLL, SCROLL_Y
from aos.adapters.browser.reading import check_walls, settle
from aos.app.execution.browser_guard import Refused
from aos.ports.execution import Tool, ToolResult

READ_LIMIT = 8_000
ENGINES = {
    "duckduckgo": "https://duckduckgo.com/?q={}",
    "google": "https://www.google.com/search?q={}",
    "bing": "https://www.bing.com/search?q={}",
}


def full_url(text: str) -> str:
    """A bare "site.com/page" means https; a scheme he typed is kept and judged as it is."""
    text = text.strip()
    scheme = urlsplit(text).scheme.lower()
    # "example.com:8080" parses as a scheme; a real one has no dot in it.
    return text if scheme and "." not in scheme else f"https://{text}"


def visit(browsing: Any, url: str) -> ToolResult:
    page = browsing.page
    response = page.goto(url, wait_until="domcontentloaded")
    note = settle(page)
    status = getattr(response, "status", None)
    if status is not None and status >= 400:  # noqa: PLR2004 - HTTP errors
        return fail(f"the site answered {status}", "http", url=address_of(page))
    title, at = page.title(), address_of(page)
    return answer(DONE, f"opened {at}", title=title, url=at, note=note)


@dataclass(frozen=True)
class OpenTool(BrowserTool):
    name = "browser.open"
    opens = True

    def check(self, inputs: Mapping[str, str]) -> ToolResult | None:
        url = inputs.get("url", "").strip()
        if not url:
            return fail("no address given", "inputs")
        try:
            self.guard.check_url(full_url(url))
        except Refused as why:
            return fail(str(why), "address")
        return None

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        return visit(browsing, full_url(inputs["url"]))


@dataclass(frozen=True)
class SearchTool(BrowserTool):
    engine: str = "duckduckgo"

    name = "browser.search"
    opens = True

    def check(self, inputs: Mapping[str, str]) -> ToolResult | None:
        if not inputs.get("query", "").strip():
            return fail("nothing to search for", "inputs")
        if (inputs.get("engine", "").strip().lower() or self.engine) not in ENGINES:
            return fail(f"engine must be one of {', '.join(ENGINES)}", "inputs")
        return None

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        engine = inputs.get("engine", "").strip().lower() or self.engine
        return visit(browsing, ENGINES[engine].format(quote_plus(inputs["query"].strip())))


@dataclass(frozen=True)
class ReadTool(BrowserTool):
    name = "browser.read"

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        page = browsing.page
        check_walls(page)
        text = str(page.evaluate(BODY_TEXT, READ_LIMIT))
        return answer(
            DONE, title=page.title(), url=address_of(page), text=text or "(no readable text)"
        )


@dataclass(frozen=True)
class TabsTool(BrowserTool):
    name = "browser.tabs"

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        action = inputs.get("action", "").strip().lower() or "list"
        pages = browsing.pages
        if action == "list":
            current = browsing.page
            rows = [
                f"{n}. {'* ' if p is current else ''}{p.title()} - {address_of(p)}"
                for n, p in enumerate(pages, 1)
            ]
            return answer(DONE, tabs="\n".join(rows))
        if action not in ("switch", "close"):
            return fail("action must be list, switch or close", "inputs")
        wanted = inputs.get("tab", "").strip()
        if wanted and not (wanted.isdigit() and 1 <= int(wanted) <= len(pages)):
            return fail(f"tab is a number from 1 to {len(pages)}", "inputs")
        if action == "switch" and not wanted:
            return fail("which tab? give its number", "inputs")
        page = pages[int(wanted) - 1] if wanted else browsing.page
        if action == "switch":
            page.bring_to_front()
            browsing.select(page)
            return answer(DONE, "switched tab", title=page.title(), url=address_of(page))
        if len(pages) == 1:
            return fail("that is the only tab; use browser.close to close the browser", "last_tab")
        page.close()
        left = len(browsing.pages)
        status = DONE if left == len(pages) - 1 else UNVERIFIED
        return answer(status, "closed a tab", tabs_open=str(left))


@dataclass(frozen=True)
class GoTool(BrowserTool):
    name = "browser.go"

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        action = inputs.get("action", "").strip().lower()
        page = browsing.page
        before = str(page.url)
        if action == "reload":
            response = page.reload(wait_until="domcontentloaded")
        elif action in ("back", "forward"):
            move = page.go_back if action == "back" else page.go_forward
            response = move(wait_until="domcontentloaded")
        else:
            return fail("action must be back, forward or reload", "inputs")
        moved = str(page.url) != before
        if response is None and not moved:
            return fail(f"there is nothing to go {action} to", "no_history")
        check_walls(page)
        status = DONE if (action == "reload" or moved) else UNVERIFIED
        return answer(status, f"went {action}", title=page.title(), url=address_of(page))


@dataclass(frozen=True)
class ScrollTool(BrowserTool):
    name = "browser.scroll"

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        direction = inputs.get("direction", "").strip().lower() or "down"
        if direction not in ("down", "up", "top", "bottom"):
            return fail("direction must be down, up, top or bottom", "inputs")
        page = browsing.page
        before = page.evaluate(SCROLL, direction)
        page.wait_for_timeout(400)
        after = page.evaluate(SCROLL_Y)
        if after != before:
            return answer(DONE, f"scrolled {direction}", position=str(after))
        return answer(UNVERIFIED, note="the page did not move; it may already be at the end")


@dataclass(frozen=True)
class CloseTool(BrowserTool):
    name = "browser.close"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        with suppress(Exception):
            was_open = self.session.close_window()
            if not was_open:
                return answer(DONE, note="the browser was not open")
            return answer(DONE, "closed the browser")
        return fail("the browser did not close in time", "timeout")


def browser_tools(
    session: Any, guard: Any, *, enabled: bool = True, engine: str = "duckduckgo"
) -> list[Tool]:
    kinds = (OpenTool, ReadTool, TabsTool, GoTool, ScrollTool, ClickTool, FillTool, CloseTool)
    found: list[Tool] = [kind(session, guard, enabled) for kind in kinds]
    return [*found, SearchTool(session, guard, enabled, engine)]
