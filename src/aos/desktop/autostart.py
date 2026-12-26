"""Install and remove the desktop app: open at login, a desktop icon and a menu entry.

How each system does it is in its own folder (`aos.platforms.<os>.app_install`); this decides
what is installed and removed. Every path comes from a `Places` value, so tests write into a
temporary home. The name shown is the configured assistant name; nothing here knows what that
name is. An install also removes what the old separate voice app and the browser window opener
left behind. `system` is a `sys.platform` value ("win32", "linux", "darwin").
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from aos.platforms import part
from aos.platforms.app_files import Launch, Places, Runner, run_quietly, slug

__all__ = ["Launch", "Places", "Runner", "install", "places_for", "slug", "uninstall"]


def places_for(
    system: str, home: Path, env: Mapping[str, str], desktop: Path | None = None
) -> Places:
    found: Places = part("app_install", system).places(home, env, desktop)
    return found


def real_places() -> Places:
    """This computer's own folders."""
    desktop = part("app_install").real_desktop()
    return places_for(sys.platform, Path.home(), os.environ, desktop)


def paths_of(system: str, launch: Launch, places: Places, *, autostart_only: bool) -> list[Path]:
    """Every file an install writes (and an uninstall removes)."""
    found: list[Path] = part("app_install", system).paths(
        launch, places, autostart_only=autostart_only
    )
    return found


def install(
    system: str,
    launch: Launch,
    places: Places,
    run: Runner = run_quietly,
    *,
    autostart_only: bool = False,
) -> list[Path]:
    paths = paths_of(system, launch, places, autostart_only=autostart_only)
    part("app_install", system).install(launch, places, paths, run)
    return paths


def uninstall(
    system: str, launch: Launch, places: Places, *, autostart_only: bool = False
) -> list[Path]:
    """Remove what install wrote; returns what was there."""
    return _remove(paths_of(system, launch, places, autostart_only=autostart_only))


def remove_legacy(system: str, launch: Launch, places: Places) -> list[Path]:
    """What the old voice app and the browser window opener installed; returns what was there."""
    voice = replace(launch, label="Voice")
    old = paths_of(system, voice, places, autostart_only=False)
    return _remove(old + part("app_install", system).legacy(voice, places))


def _remove(paths: list[Path]) -> list[Path]:
    removed = []
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
            removed.append(path)
        elif path.exists():
            with contextlib.suppress(OSError):
                path.unlink()
                removed.append(path)
    return removed


def installed_shortcuts(title: str) -> list[Path]:
    """The shortcuts an install made for `title` that exist right now."""
    launch = Launch(Path(), Path(), title, Path())
    found = paths_of(sys.platform, launch, real_places(), autostart_only=False)
    return [p for p in found if p.suffix == ".lnk" and p.is_file()]
