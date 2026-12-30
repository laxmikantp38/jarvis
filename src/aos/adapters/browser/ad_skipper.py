"""Presses YouTube's own "Skip" in his browser: `python -m aos.adapters.browser.ad_skipper`.

    <service process id> <the player's app id> <name on the pointer>

A small program of its own that lives only while something he asked for plays. It reads the page's
buttons the way a screen reader does, and presses Skip once YouTube offers it: nothing is blocked,
and an advertisement without the button plays to its end. His mouse is never moved: the assistant
has its own pointer, drawn over the browser (`pointer`) when the browser is in front.
"""

from __future__ import annotations

import contextlib
import ctypes
import subprocess
import sys
import time
from typing import Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.adapters.browser.pointer import Pointer
from aos.adapters.browser.system_player import SystemPlayer

LOOK_S = 1.5
QUIET_S = 60.0
"""Nothing playing for this long: it is no longer needed."""
SKIP_CLASSES = ("ytp-skip-ad-button", "ytp-ad-skip-button")
"""The button's class in the page, so it is found in any language."""
SITE = "YouTube"
UIA = "{ff48dba4-60ef-4201-aa87-54103eef594e}"
OBJID_CLIENT = 0xFFFFFFFC
DEEPEST, WIDEST = 10, 40


def is_skip(css_class: str) -> bool:
    return any(name in css_class for name in SKIP_CLASSES)


class Pages:
    """The buttons of the YouTube tab in front of each browser window."""

    def __init__(self) -> None:
        import comtypes  # noqa: PLC0415 - Windows only
        import comtypes.client  # noqa: PLC0415

        begin: Any = comtypes.CoInitialize
        begin()
        comtypes.client.GetModule("UIAutomationCore.dll")
        comtypes.client.GetModule("oleacc.dll")
        from comtypes.gen import Accessibility, UIAutomationClient  # noqa: PLC0415

        self._uia, self._msaa = UIAutomationClient, Accessibility
        self._ui = comtypes.client.CreateObject(UIA, interface=UIAutomationClient.IUIAutomation)

    def windows(self) -> list[int]:
        import win32gui  # noqa: PLC0415

        found: list[int] = []

        def look(handle: int, _: object) -> bool:
            if win32gui.IsWindowVisible(handle) and SITE in win32gui.GetWindowText(handle):
                found.append(handle)
            return True

        win32gui.EnumWindows(look, None)
        return found

    def skip_button(self, window: int) -> Any:
        u = self._uia
        top = self._ui.ElementFromHandle(window)
        of_kind = self._ui.CreatePropertyCondition
        kind = u.UIA_ControlTypePropertyId
        page: Any = top.FindFirst(
            u.TreeScope_Descendants, of_kind(kind, u.UIA_DocumentControlTypeId)
        )
        if not page:
            self._wake(window)  # the browser shows its page only once somebody reads it
            return None
        buttons = page.FindAll(u.TreeScope_Descendants, of_kind(kind, u.UIA_ButtonControlTypeId))
        for n in range(buttons.Length):
            button = buttons.GetElement(n)
            if is_skip(str(button.CurrentClassName)) and not button.CurrentIsOffscreen:
                return button
        return None

    def press(self, button: Any) -> None:
        u = self._uia
        pattern = button.GetCurrentPattern(u.UIA_InvokePatternId)
        pattern.QueryInterface(u.IUIAutomationInvokePattern).Invoke()

    def _wake(self, window: int) -> None:
        wanted = self._msaa.IAccessible
        root = ctypes.POINTER(wanted)()
        ctypes.windll.oleacc.AccessibleObjectFromWindow(  # type: ignore[attr-defined,unused-ignore]
            window, OBJID_CLIENT, ctypes.byref(wanted._iid_), ctypes.byref(root)
        )

        def read(item: Any, depth: int) -> None:
            with contextlib.suppress(Exception):
                item.accName(0)
            with contextlib.suppress(Exception):
                item.accRole(0)
            if depth > DEEPEST:
                return
            count = 0
            with contextlib.suppress(Exception):
                count = min(item.accChildCount, WIDEST)
            for n in range(1, count + 1):
                with contextlib.suppress(Exception):
                    child = item.accChild(n)
                    if child:
                        read(child.QueryInterface(wanted), depth + 1)

        read(root, 0)


def skip_once(pages: Any, pointer: Any) -> bool:
    """Press Skip if it is there now."""
    for window in pages.windows():
        button = pages.skip_button(window)
        if button is None:
            continue
        place = button.CurrentBoundingRectangle
        pointer.go(window, (place.left + place.right) // 2, (place.top + place.bottom) // 2)
        pages.press(button)
        pointer.pressed()
        return True
    return False


def watch(service: int, app: str, name: str) -> None:
    pages, pointer, player = Pages(), Pointer(name), SystemPlayer()
    played = time.monotonic()
    while psutil.pid_exists(service) and time.monotonic() - played < QUIET_S:
        with contextlib.suppress(Exception):  # a page changing under the look is nothing
            if any(p.app == app and p.playing for p in player.all()):
                played = time.monotonic()
                skip_once(pages, pointer)
        time.sleep(LOOK_S)


class AdSkipper:
    """The service's side: one such program at a time."""

    def __init__(self, service: int, name: str) -> None:
        self._service, self._name = service, name
        self._running: subprocess.Popen[bytes] | None = None

    def __call__(self, app: str) -> None:
        if self._running is not None and self._running.poll() is None:
            return
        quiet = subprocess.DEVNULL
        self._running = subprocess.Popen(  # noqa: S603 - our own module
            [sys.executable, "-m", __name__, str(self._service), app, self._name],
            stdin=quiet, stdout=quiet, stderr=quiet,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip


if __name__ == "__main__":
    watch(int(sys.argv[1]), sys.argv[2], sys.argv[3])
