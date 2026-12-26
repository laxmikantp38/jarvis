"""Open the app window, or install / remove its icons and autostart.

python run.py app               open the dashboard in its own window (one copy only)
python run.py app --install     desktop icon + Start menu / applications entry + open at login
python run.py app --uninstall   remove all of them
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from aos.adapters.system.settings import Settings, load_settings
from aos.common import paths
from aos.desktop.autostart import (
    Launch,
    Places,
    install,
    places_for,
    remove_legacy,
    uninstall,
    windows_desktop,
)

ICON = Path("frontend") / "public" / "assets" / "studio" / "app-512.png"

log = logging.getLogger(__name__)


def _gui_python() -> Path:
    """pythonw.exe on Windows, so the window opens without a console."""
    here = Path(sys.executable)
    quiet = here.with_name("pythonw.exe")
    return quiet if sys.platform == "win32" and quiet.exists() else here


def _launch(settings: Settings) -> Launch:
    root = paths.project_root()
    return Launch(_gui_python(), root, settings.agent_name, root / ICON)


def _places() -> Places:
    desktop = windows_desktop() if sys.platform == "win32" else None
    return places_for(sys.platform, Path.home(), os.environ, desktop)


def _install(settings: Settings) -> int:
    from aos.desktop.app import WEBVIEW_HINT, webview_module

    if webview_module() is None:  # an icon that cannot open would be worse than none
        print(f"  {WEBVIEW_HINT}", file=sys.stderr)
        return 1
    launch, places = _launch(settings), _places()
    for path in remove_legacy(sys.platform, launch, places):
        print(f"  removed the old {path.name}")
    for path in install(sys.platform, launch, places):
        print(f"  installed {path}")
    print("  It opens at every login. Closing the window leaves the service running;")
    print("  opening it starts the service again after a quit.")
    return 0


def _uninstall(settings: Settings) -> int:
    removed = uninstall(sys.platform, _launch(settings), _places())
    for path in removed:
        print(f"  removed {path}")
    if not removed:
        print("  nothing was installed.")
    return 0


def run_app(settings: Settings) -> int:
    from aos.desktop.app import WEBVIEW_HINT, WindowSpec, open_window, service_up, webview_module
    from aos.desktop.instance import AlreadyRunning, SingleInstance
    from aos.desktop.start import Starter, clear_quit

    _own_taskbar_entry(settings.agent_name)
    instance = SingleInstance(paths.project_root() / "data" / "desktop-app")
    try:
        instance.__enter__()
    except AlreadyRunning:
        instance.nudge()
        print("  The app is already open; brought it to the front.")
        return 0
    try:
        webview = webview_module()
        if webview is None:
            print(f"  {WEBVIEW_HINT}", file=sys.stderr)
            return 1
        root = paths.project_root()
        url = f"http://127.0.0.1:{settings.server.port}/"
        flag = paths.quit_flag(settings.environment)
        start = Starter(url, root, settings.environment, _keeper(), service_up)
        if clear_quit(flag):  # he had quit: opening the app starts everything again, now
            start()
        spec = WindowSpec(
            title=settings.agent_name,
            url=url,
            width=settings.app.window_width,
            height=settings.app.window_height,
            zoom=settings.app.zoom,
            icon=_window_icon(root, settings.agent_name),
            storage=root / "data" / "desktop-app" / "webview",
            quit_flag=flag,
        )
        return open_window(spec, instance, webview, ensure=start)
    finally:
        instance.__exit__(None, None, None)


def _keeper() -> Path | None:
    """The installed Startup script that keeps the service running (Windows only)."""
    if sys.platform != "win32":
        return None
    from aos.desktop.keeper import LAUNCHER

    return _places().startup / LAUNCHER


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run.py app", description="The desktop app window.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true", help="icons + open at login")
    group.add_argument("--uninstall", action="store_true", help="remove icons and autostart")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    settings = load_settings()
    if args.install:
        return _install(settings)
    if args.uninstall:
        return _uninstall(settings)
    return run_app(settings)


def _window_icon(root: Path, name: str) -> Path:
    """The window icon: Windows' native window takes only an .ico, so convert the PNG once."""
    png = root / ICON
    if sys.platform != "win32":
        return png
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


def _own_taskbar_entry(name: str) -> None:
    """On Windows, give the window its own taskbar entry and icon instead of Python's."""
    if sys.platform != "win32":
        return
    import ctypes

    from aos.desktop.app import app_user_model_id

    app_id = app_user_model_id(name)
    _stamp_shortcuts(app_id, name)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):  # an older Windows: the window still opens
        return


def _stamp_shortcuts(app_id: str, name: str) -> None:
    """Give the installed shortcuts the window's app id, so pins and Start group with it."""
    try:
        import pythoncom  # type: ignore[import-untyped]
        from win32com.propsys import propsys, pscon  # type: ignore[import-untyped]
        from win32com.shell import shell  # type: ignore[import-untyped]
    except ImportError:
        return
    from aos.desktop.autostart import installed_shortcuts

    for link in installed_shortcuts(name):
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


if __name__ == "__main__":
    raise SystemExit(main())
