"""Open the app window, or install / remove its icons and autostart.

python run.py app               open the dashboard in its own window (one copy only)
python run.py app --install     desktop icon + menu / applications entry + open at login
python run.py app --uninstall   remove all of them
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from aos.adapters.system.settings import Settings, load_settings
from aos.common import paths
from aos.desktop.autostart import (
    Launch,
    install,
    installed_shortcuts,
    real_places,
    remove_legacy,
    uninstall,
)
from aos.platforms import part

ICON = Path("frontend") / "public" / "assets" / "studio" / "app-512.png"

log = logging.getLogger(__name__)


def _launch(settings: Settings) -> Launch:
    root = paths.project_root()
    python = part("window").gui_python(Path(sys.executable))
    return Launch(python, root, settings.name_plate, root / ICON)


def _install(settings: Settings) -> int:
    from aos.desktop.app import WEBVIEW_HINT, webview_module

    if webview_module() is None:  # an icon that cannot open would be worse than none
        print(f"  {WEBVIEW_HINT}", file=sys.stderr)
        return 1
    launch, places = _launch(settings), real_places()
    for path in remove_legacy(sys.platform, launch, places):
        print(f"  removed the old {path.name}")
    for path in install(sys.platform, launch, places):
        print(f"  installed {path}")
    print("  It opens at every login. Closing the window leaves the service running;")
    print("  opening it starts the service again after a quit.")
    return 0


def _uninstall(settings: Settings) -> int:
    removed = uninstall(sys.platform, _launch(settings), real_places())
    for path in removed:
        print(f"  removed {path}")
    if not removed:
        print("  nothing was installed.")
    return 0


def run_app(settings: Settings) -> int:
    from aos.desktop.app import WEBVIEW_HINT, WindowSpec, open_window, service_up, webview_module
    from aos.desktop.instance import AlreadyRunning, SingleInstance
    from aos.desktop.start import Starter, clear_quit

    window = part("window")
    window.own_entry(settings.name_plate, installed_shortcuts(settings.name_plate))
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
        start = Starter(url, root, settings.environment, part("startup").installed(), service_up)
        if clear_quit(flag):  # he had quit: opening the app starts everything again, now
            start()
        spec = WindowSpec(
            title=settings.name_plate,
            url=url,
            width=settings.app.window_width,
            height=settings.app.window_height,
            zoom=settings.app.zoom,
            icon=window.icon_for(root / ICON, settings.name_plate),
            storage=root / "data" / "desktop-app" / "webview",
            quit_flag=flag,
        )
        return open_window(spec, instance, webview, ensure=start)
    finally:
        instance.__exit__(None, None, None)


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


if __name__ == "__main__":
    raise SystemExit(main())
