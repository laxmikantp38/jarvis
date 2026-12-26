"""The desktop app on Windows: shortcuts in the Startup folder, on the Desktop and in the Start
menu (made by one PowerShell WScript.Shell call), with an .ico converted from the PNG icon."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from aos.platforms.app_files import MODULE, Launch, Places, Runner, convert_icon

BROWSER_OPENER = "PersonalAgentOS-App.vbs"
"""The old Startup script that opened the dashboard in a browser window."""


def places(home: Path, env: Mapping[str, str], desktop: Path | None) -> Places:
    appdata = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    programs = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return Places(desktop or home / "Desktop", programs / "Startup", programs, home / ".aos")


def real_desktop() -> Path | None:
    """The real Desktop folder, which OneDrive often moves; None off Windows."""
    try:
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as found:
            value, _ = winreg.QueryValueEx(found, "Desktop")
        return Path(os.path.expandvars(str(value)))
    except (ImportError, OSError):
        return None


def paths(launch: Launch, places: Places, *, autostart_only: bool) -> list[Path]:
    found = [places.startup / f"{launch.title}.lnk"]
    if not autostart_only:
        found.append(places.desktop / f"{launch.title}.lnk")
        if places.menu is not None:
            found.append(places.menu / f"{launch.title}.lnk")
        found.append(places.icons / f"{launch.slug}.ico")
    return found


def legacy(old: Launch, places: Places) -> list[Path]:
    return [
        places.startup / BROWSER_OPENER,
        places.icons.parent / ".aos-voice" / f"{old.slug}.ico",
    ]


def _ps(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def shortcut_script(launch: Launch, links: list[Path], icon: Path | None) -> str:
    """One PowerShell call making every Windows shortcut."""
    steps = ["$shell = New-Object -ComObject WScript.Shell"]
    for link in links:
        steps += [
            f"$s = $shell.CreateShortcut({_ps(str(link))})",
            f"$s.TargetPath = {_ps(str(launch.python))}",
            f"$s.Arguments = {_ps('-m ' + MODULE)}",
            f"$s.WorkingDirectory = {_ps(str(launch.root))}",
            f"$s.Description = {_ps(launch.title)}",
        ]
        if icon is not None:
            steps.append(f"$s.IconLocation = {_ps(str(icon) + ',0')}")
        steps.append("$s.Save()")
    return "; ".join(steps)


def install(launch: Launch, places: Places, paths: list[Path], run: Runner) -> None:
    links = [p for p in paths if p.suffix == ".lnk"]
    icon = None
    if len(links) > 1:
        icon = convert_icon(launch.icon_png, places.icons / f"{launch.slug}.ico", "ico")
    for link in links:
        link.parent.mkdir(parents=True, exist_ok=True)
    script = shortcut_script(launch, links, icon)
    run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
