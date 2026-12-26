"""The app window's native touches on a Mac: its name and icon in the Dock, and page zoom."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
SAME_ZOOM = 0.01


def icon_for(png: Path, name: str) -> Path:
    del name
    return png


def _on_main(work: Any) -> None:
    """The window belongs to the main thread; the helper thread asks it to do the work."""
    from PyObjCTools import AppHelper  # type: ignore[import-untyped,import-not-found,unused-ignore]

    AppHelper.callAfter(work)


def dress(window: Any, icon: Path, name: str) -> None:
    """The assistant's icon and name in the Dock and the menu bar, not Python's."""
    del window
    try:
        from AppKit import (  # type: ignore[import-untyped,import-not-found,unused-ignore]
            NSApplication,
            NSImage,
        )

        def apply() -> None:
            image = NSImage.alloc().initWithContentsOfFile_(str(icon))
            if image is not None:
                NSApplication.sharedApplication().setApplicationIconImage_(image)

        _on_main(apply)
    except Exception:  # a missing icon must never break the window
        log.debug("could not set the %s icon", name, exc_info=True)


def zoom(window: Any, factor: float) -> None:
    """The web view's own zoom, not CSS (which leaves viewport-sized layouts half empty)."""
    try:
        from webview.platforms.cocoa import BrowserView

        view = BrowserView.instances[window.uid].webview

        def apply() -> None:
            if abs(float(view.pageZoom()) - factor) >= SAME_ZOOM:
                view.setPageZoom_(factor)

        _on_main(apply)
    except Exception:  # the view may not be ready yet; the next tick tries again
        log.debug("could not zoom the page", exc_info=True)


def own_entry(name: str, shortcuts: list[Path]) -> None:
    """Python's own bundle names the app "Python"; use the assistant's name instead."""
    del shortcuts
    try:
        from Foundation import (  # type: ignore[import-untyped,import-not-found,unused-ignore]
            NSBundle,
        )

        info = (
            NSBundle.mainBundle().localizedInfoDictionary()
            or NSBundle.mainBundle().infoDictionary()
        )
        if info is not None:
            info["CFBundleName"] = name
    except Exception:  # only the name in the menu bar is at stake
        log.debug("could not name the app", exc_info=True)


def gui_python(here: Path) -> Path:
    return here


def console_python(here: Path) -> Path:
    return here
