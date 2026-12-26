"""The dashboard in its own native window (pywebview), not a browser tab.

pywebview uses the system's web engine: Edge WebView2 on Windows, WKWebView on macOS, GTK or
Qt on Linux. It is imported only when the window opens, so nothing else needs it. The window
loads the running service; while the service is not up yet it shows a small "Starting…" page
and tries again every two seconds, and starts the service if nothing is starting it (see
`aos.desktop.start`). Closing the window ends this process only: the service, its voice,
Telegram and the scheduled work carry on. Quit (in the page, or by voice) stops the service
and closes the window too: the page calls `window.pywebview.api.quit()`, and the quit flag
appearing closes it as well. One window at a time: a second launch nudges the first to the
front and exits.
"""

from __future__ import annotations

import html
import logging
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aos.desktop.instance import SingleInstance

log = logging.getLogger(__name__)
SAME_ZOOM = 0.01
GUI_PYTHON = "pythonw.exe"

RETRY_S = 2.0
ENSURE_S = 20.0
"""How often a window still waiting checks that something is starting the service."""
NUDGE_CHECK_S = 1.0
PROBE_TIMEOUT_S = 1.5
MIN_SIZE = (900, 600)
WEBVIEW_HINT = "The app window needs pywebview: .venv python -m pip install pywebview"
EXTERNAL_ALLOWED = ("https://accounts.google.com/o/oauth2/",)
"""What the page may open in the system browser: Google's sign-in, nothing else."""


@dataclass(frozen=True, slots=True)
class WindowSpec:
    title: str
    url: str
    width: int
    height: int
    icon: Path
    storage: Path
    """Where the window keeps its cookies and local storage between launches."""
    zoom: float = 1.0
    """Page zoom; 0.75 matches a browser at 75%."""
    quit_flag: Path | None = None
    """Written by a quit; when it appears the window closes."""


class Bridge:
    """What the page may call as `window.pywebview.api`: quit (close this window), and open
    Google's sign-in in the system browser (a sign-in inside the window would not be his
    browser, and Google refuses embedded views)."""

    def __init__(
        self, close: Callable[[], None], opener: Callable[[str], object] = webbrowser.open
    ) -> None:
        self._close = close  # private: pywebview does not expose names starting with _
        self._open = opener

    def quit(self) -> None:
        self._close()

    def open_external(self, url: str) -> bool:
        """Open a Google sign-in URL in the system browser; anything else is refused."""
        if not isinstance(url, str) or not url.startswith(EXTERNAL_ALLOWED):
            return False
        self._open(url)
        return True


def webview_module() -> Any | None:
    """pywebview, or None when it is not installed."""
    try:
        import webview
    except ImportError:
        return None
    return webview


def service_up(url: str, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """Whether the service answers at all (any HTTP status counts)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout):  # noqa: S310 - our own loopback
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def starting_page(name: str) -> str:
    """Shown until the service answers; Python loads the dashboard as soon as it does."""
    title = html.escape(name)
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
html,body{{height:100%;margin:0;background:#050e1c;color:#cfe8ff;
font-family:"Segoe UI",system-ui,sans-serif}}
body{{display:grid;place-items:center}}
.dot{{width:14px;height:14px;border-radius:50%;background:#00d4ff;margin:0 auto 18px;
box-shadow:0 0 18px #00d4ff;animation:p 1.4s ease-in-out infinite}}
@keyframes p{{50%{{opacity:.35;transform:scale(.8)}}}}
p{{margin:6px 0;text-align:center}} .dim{{color:#7f9bb8;font-size:13px}}
</style></head>
<body><div><div class="dot"></div><p>Starting {title}…</p>
<p class="dim">Waiting for the service; trying again every 2 seconds.</p></div></body></html>"""


def bring_forward(window: Any) -> None:
    """Restore and raise the window (a second launch asked)."""
    for step in ("restore", "show"):
        try:
            getattr(window, step)()
        except Exception:  # noqa: S112 - not every platform has every call
            continue
    try:
        window.on_top = True
        window.on_top = False
    except Exception:
        log.debug("could not raise the window", exc_info=True)


def watch(  # noqa: PLR0913 - the window's helper thread takes everything it watches
    window: Any,
    spec: WindowSpec,
    instance: SingleInstance,
    closed: threading.Event,
    up: bool,
    *,
    probe: Callable[[str], bool] = service_up,
    ensure: Callable[[], object] | None = None,
) -> None:
    """Load the dashboard once the service answers (tried every 2 s), and answer nudges.

    While it does not answer, `ensure` (start the service if nothing is) runs every 20 s.
    The quit flag appearing closes the window.
    """
    loaded, tried, ensured = up, 0.0, time.monotonic()
    dressed = False
    while not closed.is_set():
        if spec.quit_flag is not None and spec.quit_flag.exists():
            window.destroy()
            return
        if not dressed and getattr(window, "native", None) is not None:
            dressed = True
            if sys.platform == "win32" and spec.icon.is_file():
                set_windows_icon(window, spec.icon, spec.title)
        if loaded:
            apply_zoom(window, spec.zoom)
        if not loaded and time.monotonic() - tried >= RETRY_S:
            tried = time.monotonic()
            if probe(spec.url):
                window.load_url(spec.url)
                loaded = True
        if not loaded and ensure is not None and time.monotonic() - ensured >= ENSURE_S:
            ensured = time.monotonic()
            ensure()
        if instance.nudged():
            bring_forward(window)
        closed.wait(NUDGE_CHECK_S)


def open_window(
    spec: WindowSpec,
    instance: SingleInstance,
    webview: Any,
    ensure: Callable[[], object] | None = None,
) -> int:
    """Run the window until it is closed; returns the exit code."""
    up = service_up(spec.url)
    windows: list[Any] = []

    def close() -> None:
        for each in windows:
            each.destroy()

    bridge = Bridge(close)
    window = webview.create_window(
        spec.title,
        url=spec.url if up else None,
        html="" if up else starting_page(spec.title),
        width=spec.width,
        height=spec.height,
        min_size=MIN_SIZE,
        background_color="#050e1c",
        js_api=bridge,
    )
    windows.append(window)
    closed = threading.Event()
    window.events.closed += closed.set
    spec.storage.mkdir(parents=True, exist_ok=True)
    options: dict[str, Any] = {"private_mode": False, "storage_path": str(spec.storage)}
    if spec.icon.is_file():
        options["icon"] = str(spec.icon)

    def helper(*args: Any) -> None:
        watch(*args, ensure=ensure)

    args = (window, spec, instance, closed, up)
    try:
        webview.start(helper, args, **options)
    except TypeError:  # an older pywebview without the icon option
        options.pop("icon", None)
        webview.start(helper, args, **options)
    closed.set()
    return 0


def set_windows_icon(window: Any, icon: Path, name: str = "") -> None:
    """Put the .ico on the native form, so the title bar and taskbar show it, not Python's.

    pywebview's Windows backend takes no icon option; the form underneath does.
    """
    try:
        import clr  # type: ignore[import-untyped]  # pythonnet, which pywebview's backend uses

        clr.AddReference("System.Drawing")
        from System.Drawing import Icon  # type: ignore[import-not-found]

        form = window.native
        loaded = Icon(str(icon))

        def apply() -> None:
            form.Icon = loaded

        if form.InvokeRequired:
            from System import Action  # type: ignore[import-not-found]

            form.Invoke(Action(apply))
        else:
            apply()
        stamp_taskbar_identity(int(form.Handle.ToInt64()), icon, name)
    except Exception:  # a missing icon must never break the window
        log.debug("could not set the window icon", exc_info=True)


def app_user_model_id(name: str) -> str:
    """The one Windows app id the process, the window and the shortcuts share."""
    return f"local.aos.{name.lower().replace(' ', '-')}.app"


def stamp_taskbar_identity(hwnd: int, icon: Path, name: str = "") -> None:
    """Tell the taskbar what this window is: its app id and the icon to show and relaunch with.

    Without this Windows groups the window under pythonw.exe and shows Python's icon.
    Needs pywin32; without it the window keeps whatever the taskbar picks.
    """
    try:
        from win32com.propsys import propsys, pscon  # type: ignore[import-untyped]
    except ImportError:
        log.info("pywin32 is not installed; the taskbar may show Python's icon")
        return
    title = name or "app"
    store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_user_model_id(title)))
    store.SetValue(
        pscon.PKEY_AppUserModel_RelaunchIconResource, propsys.PROPVARIANTType(f"{icon},0")
    )
    store.SetValue(
        pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, propsys.PROPVARIANTType(title)
    )
    store.SetValue(
        pscon.PKEY_AppUserModel_RelaunchCommand,
        propsys.PROPVARIANTType(
            f'"{Path(sys.executable).with_name("pythonw.exe")}" -m aos.desktop'
        ),
    )
    store.Commit()


def apply_zoom(window: Any, zoom: float) -> None:
    """Zoom like a browser does: the web engine's own zoom factor, not CSS (which leaves
    viewport-sized layouts half empty). Windows (WebView2) only; elsewhere the page is 100%."""
    if abs(zoom - 1.0) < SAME_ZOOM or sys.platform != "win32":
        return
    try:
        form = window.native
        control = form.browser.webview  # the WebView2 WinForms control under pywebview

        def apply() -> None:
            if abs(float(control.ZoomFactor) - zoom) >= SAME_ZOOM:
                control.ZoomFactor = zoom

        if form.InvokeRequired:
            from System import Action

            form.Invoke(Action(apply))
        else:
            apply()
    except Exception:  # the control may not be ready yet; the next tick tries again
        log.debug("could not zoom the page", exc_info=True)
