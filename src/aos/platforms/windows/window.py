"""The app window's native touches on Windows: its own icon, taskbar entry and page zoom."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
SAME_ZOOM = 0.01


def gui_python(here: Path) -> Path:
    """pythonw.exe, so the window opens without a console."""
    quiet = here.with_name("pythonw.exe")
    return quiet if quiet.exists() else here


def console_python(here: Path) -> Path:
    """python.exe beside pythonw.exe: the service runs in a hidden console, as at login."""
    console = here.with_name("python.exe")
    return console if console.exists() else here


def icon_for(png: Path, name: str) -> Path:
    """Windows' native window takes only an .ico, so convert the PNG once."""
    ico = Path.home() / ".aos" / f"{name.lower().replace(' ', '-')}.ico"
    if not ico.is_file():
        try:
            from PIL import Image

            ico.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(png) as image:
                image.save(ico, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
        except (OSError, ValueError):
            return Path()  # no icon rather than a window that cannot open
    return ico


def dress(window: Any, icon: Path, name: str = "") -> None:
    """Put the .ico on the native form, so the title bar and taskbar show it, not Python's.

    pywebview's Windows backend takes no icon option; the form underneath does.
    """
    try:
        import clr  # type: ignore[import-untyped,import-not-found,unused-ignore]  # pythonnet, which pywebview's backend uses

        clr.AddReference("System.Drawing")
        from System.Drawing import Icon  # type: ignore[import-not-found,unused-ignore]

        form = window.native
        loaded = Icon(str(icon))

        def apply() -> None:
            form.Icon = loaded

        if form.InvokeRequired:
            from System import Action  # type: ignore[import-not-found,unused-ignore]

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
        from win32com.propsys import propsys, pscon  # type: ignore[import-untyped,unused-ignore]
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


def zoom(window: Any, factor: float) -> None:
    """The web engine's own zoom factor, not CSS (which leaves full-height layouts half empty)."""
    try:
        form = window.native
        control = form.browser.webview  # the WebView2 WinForms control under pywebview

        def apply() -> None:
            if abs(float(control.ZoomFactor) - factor) >= SAME_ZOOM:
                control.ZoomFactor = factor

        if form.InvokeRequired:
            from System import Action

            form.Invoke(Action(apply))
        else:
            apply()
    except Exception:  # the control may not be ready yet; the next tick tries again
        log.debug("could not zoom the page", exc_info=True)


def own_entry(name: str, shortcuts: list[Path]) -> None:
    """Give the window its own taskbar entry and icon instead of Python's."""
    import ctypes

    app_id = app_user_model_id(name)
    _stamp_shortcuts(app_id, shortcuts)
    windll: Any = getattr(ctypes, "windll", None)
    try:
        windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):  # an older Windows: the window still opens
        return


def _stamp_shortcuts(app_id: str, shortcuts: list[Path]) -> None:
    """Give the installed shortcuts the window's app id, so pins and Start group with it."""
    try:
        import pythoncom  # type: ignore[import-untyped,unused-ignore]
        from win32com.propsys import propsys, pscon  # type: ignore[import-untyped,unused-ignore]
        from win32com.shell import shell  # type: ignore[import-untyped,unused-ignore]
    except ImportError:
        return
    for link in shortcuts:
        try:
            item = pythoncom.CoCreateInstance(
                shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
            )
            item.QueryInterface(pythoncom.IID_IPersistFile).Load(str(link), 2)
            store = item.QueryInterface(propsys.IID_IPropertyStore)
            store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_id))
            store.Commit()
            item.QueryInterface(pythoncom.IID_IPersistFile).Save(str(link), True)
        except Exception:  # a shortcut that cannot be stamped keeps working as it is
            log.debug("could not stamp %s", link, exc_info=True)
