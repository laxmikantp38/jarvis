"""What is in the way on a page: a cookie banner, or a wall the browser must not try to pass."""

from __future__ import annotations

import re
from collections.abc import Mapping
from contextlib import suppress
from typing import Any
from urllib.parse import urlsplit

from aos.adapters.browser.page_scripts import BLOCK_FACTS

_SHORT_PAGE = 1500
_REJECT = re.compile(
    r"^\s*(reject|decline|refuse|(use |allow )?(only )?(strictly )?(necessary|essential))", re.I
)
_ACCEPT = re.compile(r"^\s*(accept|agree|i agree|allow all)", re.I)
_WALLS = (
    ("bot check", r"not a (ro)?bot|unusual traffic|are you a robot|verify (that )?you('| a)re "
                  r"(a )?human|complete the following challenge|checking your browser"),
    ("sign-in wall", r"sign in to (continue|confirm your age)|log ?in to continue"),
    ("region block", r"not available in your (country|region|location)|"
                     r"not made this video available"),
    ("access refused", r"access denied|you have been blocked"),
)  # fmt: skip
_ADVICE = {
    "captcha": "I will not try to get past it; he can solve it in the window, or try another site",
    "bot check": "I will not try to get past it; try again later or another site",
    "sign-in wall": "sign in yourself in that window, or pick something else",
    "region block": "pick something else",
    "video unavailable": "pick another one",
    "access refused": "try another site",
}


class Blocked(Exception):
    def __init__(self, kind: str) -> None:
        super().__init__(f"{kind}: the site stopped me here. {_ADVICE[kind]}")
        self.kind = kind


def wall_in(url: str, facts: Mapping[str, str]) -> str | None:
    """Which wall the page is, from its address and what it shows; None when it is just a page."""
    parts = urlsplit(url)
    if facts.get("captcha") or "/sorry/" in parts.path:
        return "captcha"
    if (parts.hostname or "") == "accounts.google.com":
        return "sign-in wall"
    error = facts.get("error", "")
    for kind, words in _WALLS:
        if error and re.search(words, error, re.I):
            return kind
    if error and re.search(r"unavailable|isn.t available|private video|removed", error, re.I):
        return "video unavailable"
    # An article may well say "captcha" or "access denied"; a wall is a short page.
    if int(facts.get("length", "0") or 0) < _SHORT_PAGE:
        shown = f"{facts.get('title', '')}\n{facts.get('text', '')}"
        for kind, words in _WALLS:
            if re.search(words, shown, re.I):
                return kind
    return None


def check_walls(page: Any) -> None:
    facts: dict[str, str] = {}
    with suppress(Exception):  # a page still navigating has nothing to say yet
        facts = page.evaluate(BLOCK_FACTS)
    if kind := wall_in(page.url, facts):
        raise Blocked(kind)


def consent(page: Any) -> str:
    """Refuse a cookie banner; accept only a wall with no other way on, and say so."""
    host = urlsplit(page.url).hostname or ""
    wall = host.startswith("consent.")
    with suppress(Exception):
        wall = wall or page.locator("ytd-consent-bump-v2-lightbox").first.is_visible()
        if not (wall or _mentions_cookies(page)):
            return ""
        if _press(page, _REJECT):
            return "cookies were rejected"
        if wall and _press(page, _ACCEPT):
            return "the only way on was to accept the cookies, so I accepted them"
    return ""


def _mentions_cookies(page: Any) -> bool:
    if "cookie" in str(page.evaluate(BLOCK_FACTS).get("text", "")).lower():
        return True
    return bool(page.locator("[id*=cookie i], [class*=cookie i]").count())


def _press(page: Any, name: re.Pattern[str]) -> bool:
    buttons = page.get_by_role("button", name=name)
    for index in range(min(buttons.count(), 5)):
        button = buttons.nth(index)
        if button.is_visible():
            button.click()
            page.wait_for_timeout(1000)
            return True
    return False


def settle(page: Any) -> str:
    """After a page loads: deal with a cookie banner, then stop if it is a wall."""
    said = consent(page)
    check_walls(page)
    return said
