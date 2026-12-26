"""The desktop app on a Mac: a LaunchAgent opens it at login, and a small `.app` on the Desktop
and in `~/Applications` opens it like any other application."""

from __future__ import annotations

import plistlib
from collections.abc import Mapping
from pathlib import Path

from aos.platforms.app_files import MODULE, Launch, Places, Runner, convert_icon, write


def places(home: Path, env: Mapping[str, str], desktop: Path | None) -> Places:
    del env
    return Places(
        desktop or home / "Desktop",
        home / "Library" / "LaunchAgents",
        home / "Applications",
        home / ".aos",
    )


def real_desktop() -> Path | None:
    return None


def paths(launch: Launch, places: Places, *, autostart_only: bool) -> list[Path]:
    found = [places.startup / f"local.aos.{launch.slug}.plist"]
    if not autostart_only:
        found.append(places.desktop / f"{launch.title}.app")
        if places.menu is not None:
            found.append(places.menu / f"{launch.title}.app")
    return found


def legacy(old: Launch, places: Places) -> list[Path]:
    del old, places
    return []


def launch_agent(launch: Launch) -> bytes:
    return plistlib.dumps(
        {
            "Label": f"local.aos.{launch.slug}",
            "ProgramArguments": [str(launch.python), "-m", MODULE],
            "WorkingDirectory": str(launch.root),
            "RunAtLoad": True,
            "ProcessType": "Interactive",
        }
    )


def app_info(launch: Launch) -> bytes:
    return plistlib.dumps(
        {
            "CFBundleName": launch.title,
            "CFBundleDisplayName": launch.title,
            "CFBundleIdentifier": f"local.aos.{launch.slug}",
            "CFBundleExecutable": "launcher",
            "CFBundleIconFile": "app.icns",
            "CFBundlePackageType": "APPL",
        }
    )


def app_launcher(launch: Launch) -> str:
    return f'#!/bin/sh\ncd "{launch.root}" || exit 1\nexec "{launch.python}" -m {MODULE}\n'


def install(launch: Launch, places: Places, paths: list[Path], run: Runner) -> None:
    del places, run
    write(paths[0], launch_agent(launch))
    for bundle in paths[1:]:
        contents = bundle / "Contents"
        write(contents / "Info.plist", app_info(launch))
        write(contents / "MacOS" / "launcher", app_launcher(launch), 0o755)
        convert_icon(launch.icon_png, contents / "Resources" / "app.icns", "icns")
