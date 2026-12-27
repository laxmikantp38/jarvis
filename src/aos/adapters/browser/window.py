"""The browser itself: Playwright over its own profile, with its filter and refusals attached.

It is never his own Chrome profile, has no debugging port, keeps Chrome's sandbox, cancels
downloads and refuses file choosers, permission prompts and addresses that are not public.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.adapters.browser.page_scripts import ANY_PLAYING, BLOCK_EXTERNAL_LINKS
from aos.adapters.browser.proxy import GuardProxy
from aos.adapters.browser.session import NoBrowser
from aos.app.execution.browser_guard import (
    AddressGuard,
    Refused,
    Unresolved,
    clean_error,
    url_for_log,
)

log = logging.getLogger(__name__)

CHANNELS: dict[str, tuple[str | None, ...]] = {
    "auto": ("chrome", "msedge", None),
    "chrome": ("chrome",),
    "msedge": ("msedge",),
    "chromium": (None,),
}
STEP_TIMEOUT_MS = 15_000
NAVIGATION_TIMEOUT_MS = 30_000
_ARGS = (
    "--autoplay-policy=no-user-gesture-required",
    "--deny-permission-prompts",  # camera, microphone, location, notifications
    "--disable-quic",  # everything goes through the filter, over TCP
    # Without these a page's WebRTC sends UDP past the filter. The first is the name current
    # browsers read; the second is the older one.
    "--webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
)
_LOCAL_SCHEMES = ("data:", "blob:", "about:")


class Browsing:
    """What a job works on: the tabs, what was refused, and what has been playing."""

    def __init__(self, context: Any, proxy_refusals: Callable[[], list[str]]) -> None:
        self.context = context
        self._proxy_refusals = proxy_refusals
        self._current: Any = None
        self.notes: list[str] = []
        self.results: list[Any] = []
        self.played: list[Any] = []
        self.media_page: Any = None

    @property
    def pages(self) -> list[Any]:
        return [p for p in self.context.pages if not p.is_closed()]

    @property
    def page(self) -> Any:
        if self._current is None or self._current.is_closed():
            open_pages = self.pages
            self._current = open_pages[-1] if open_pages else self.context.new_page()
        return self._current

    def select(self, page: Any) -> None:
        self._current = page

    def clear_notes(self) -> None:
        self.notes.clear()

    def refusals(self) -> list[str]:
        return list(dict.fromkeys([*self.notes, *self._proxy_refusals()]))


class PlaywrightWindow:
    def __init__(self, driver: Any, context: Any, proxy: GuardProxy, channel: str) -> None:
        self._driver = driver
        self._context = context
        self._proxy = proxy
        self.channel = channel
        self._closed = False
        self.browsing = Browsing(context, lambda: list(proxy.refused))
        self.profile: Path | None = None

    def kill(self) -> None:
        """Only the browser started on this profile, found among this process's children."""
        if self.profile is None:
            return
        self._closed = True
        wanted = str(self.profile)
        for child in psutil.Process().children(recursive=True):
            with suppress(psutil.Error):
                if any(wanted in arg for arg in child.cmdline()):
                    child.kill()

    def closed_by_hand(self, *_: object) -> None:
        self._closed = True

    def alive(self) -> bool:
        return not self._closed and bool(self.browsing.pages)

    def pump(self, milliseconds: int) -> None:
        self.browsing.pages[-1].wait_for_timeout(milliseconds)

    def media_playing(self) -> bool:
        for page in self.browsing.pages:
            with suppress(Exception):
                if page.evaluate(ANY_PLAYING):
                    return True
        return False

    def close(self) -> None:
        self._closed = True
        try:
            with suppress(Exception):
                self._context.close()
            with suppress(Exception):
                self._driver.stop()
        finally:
            self._proxy.stop()


def launch(
    profile: Path,
    guard: AddressGuard,
    channel: str = "auto",
    extra_args: tuple[str, ...] = (),
    *,
    headless: bool = False,
) -> PlaywrightWindow:
    """Start the first browser this computer has. `extra_args` and `headless` are for tests."""
    try:
        from playwright.sync_api import sync_playwright  # noqa: PLC0415 - loaded on first use
    except ImportError as missing:
        raise NoBrowser("Playwright is not installed (pip install playwright)") from missing
    profile.mkdir(parents=True, exist_ok=True)
    proxy = GuardProxy(guard)
    proxy.start()
    driver = None
    try:
        driver = sync_playwright().start()
        given = {
            "headless": headless,
            "args": [*_ARGS, *extra_args],
            # "<-loopback>" removes Chromium's habit of going round a proxy for this computer.
            "proxy": {"server": proxy.url, "bypass": "<-loopback>"},
        }
        context, used = _start(driver, profile, channel, given)
    except BaseException:
        if driver is not None:
            with suppress(Exception):
                driver.stop()
        proxy.stop()
        raise
    window = PlaywrightWindow(driver, context, proxy, used)
    window.profile = profile
    try:
        _guard_context(window, guard)
    except BaseException:
        window.close()
        raise
    return window


def _start(driver: Any, profile: Path, channel: str, given: dict[str, Any]) -> tuple[Any, str]:
    failures: list[str] = []
    for name in CHANNELS.get(channel, CHANNELS["auto"]):
        label = name or "chromium"
        options: dict[str, Any] = {
            **given,
            "no_viewport": True,
            "accept_downloads": False,
            "service_workers": "block",  # their requests would not pass the route handler
            "chromium_sandbox": True,
        }
        if name:
            options["channel"] = name
        try:
            return driver.chromium.launch_persistent_context(str(profile), **options), label
        except Exception as failure:
            failures.append(f"{label}: {clean_error(str(failure))}")
    raise NoBrowser("no browser could be started - " + "; ".join(failures))


def _guard_context(window: PlaywrightWindow, guard: AddressGuard) -> None:
    context, browsing = window._context, window.browsing
    context.set_default_timeout(STEP_TIMEOUT_MS)
    context.set_default_navigation_timeout(NAVIGATION_TIMEOUT_MS)

    def route(handled: Any) -> None:
        url = handled.request.url
        refused: Refused | None = None
        try:
            if not url.startswith(_LOCAL_SCHEMES):
                guard.check_url(url)
        except Refused as why:
            refused = why
            if not isinstance(why, Unresolved):
                browsing.notes.append(str(why))
                log.warning("browser request refused: %s (%s)", why, url_for_log(url))
        # An error here would surface in whatever call is running; the request's page may be gone.
        with suppress(Exception):
            if refused:
                handled.abort("blockedbyclient")
            else:
                handled.continue_()

    def watch(page: Any) -> None:
        page.on("download", refuse_download)
        page.on("filechooser", lambda _: browsing.notes.append("a file chooser was refused"))
        page.on("dialog", answer)

    def refuse_download(download: Any) -> None:
        browsing.notes.append("a download was refused")
        with suppress(Exception):
            download.cancel()

    def answer(dialog: Any) -> None:
        if dialog.type == "beforeunload":
            with suppress(Exception):
                dialog.accept()  # leaving the page is what was asked
            return
        browsing.notes.append("a pop-up question on the page was dismissed")
        with suppress(Exception):
            dialog.dismiss()

    def opened(page: Any) -> None:
        watch(page)
        browsing.select(page)  # a new tab or popup is what he now sees

    context.route("**/*", route)
    context.add_init_script(BLOCK_EXTERNAL_LINKS)
    context.on("page", opened)
    context.on("close", window.closed_by_hand)
    for page in context.pages:
        watch(page)
