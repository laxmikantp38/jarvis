"""Install and remove the desktop app: open at login, a desktop icon and a menu entry, per OS.

- Windows: shortcuts in the Startup folder, on the Desktop and in the Start menu (made by one
  PowerShell WScript.Shell call), with an .ico converted from the app's PNG icon.
- Linux: `~/.config/autostart/<slug>.desktop`, the same entry on the desktop (executable and
  marked trusted where `gio` exists) and in `~/.local/share/applications`.
- macOS: a LaunchAgent plist (runs at login) and a minimal `.app` wrapper on the Desktop and
  in `~/Applications`.

Every path comes from a `Places` value, so tests write into a temporary home. The name shown
is the configured assistant name; nothing here knows what that name is. An install also
removes what the old separate voice app and the browser window opener left behind.
"""

from __future__ import annotations

import contextlib
import logging
import os
import plistlib
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

log = logging.getLogger(__name__)

MODULE = "aos.desktop"
BROWSER_OPENER = "PersonalAgentOS-App.vbs"
"""The old Startup script that opened the dashboard in a browser window."""
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

Runner = Callable[[list[str]], None]


def run_quietly(command: list[str]) -> None:
    """Run a helper (PowerShell, gio); a failure is logged, never raised."""
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=60)  # noqa: S603
    except (OSError, subprocess.SubprocessError) as failure:
        log.warning("helper %s failed: %s", command[0], failure)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "assistant"


@dataclass(frozen=True, slots=True)
class Launch:
    python: Path
    """The interpreter that starts the window (pythonw.exe on Windows: no console)."""
    root: Path
    agent_name: str
    icon_png: Path
    label: str = ""
    """Added after the name; only the old voice app had one ("Voice")."""

    @property
    def title(self) -> str:
        return f"{self.agent_name} {self.label}".strip()

    @property
    def slug(self) -> str:
        return slug(self.title)


@dataclass(frozen=True, slots=True)
class Places:
    desktop: Path
    startup: Path
    """Windows Startup folder, Linux autostart folder, macOS LaunchAgents."""
    menu: Path | None
    """The Start menu, the Linux applications folder, or ~/Applications."""
    icons: Path
    """Where a converted icon is kept."""


def _xdg_desktop(home: Path) -> Path:
    dirs = home / ".config" / "user-dirs.dirs"
    if dirs.is_file():
        for line in dirs.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("XDG_DESKTOP_DIR="):
                value = line.split("=", 1)[1].strip().strip('"')
                return Path(value.replace("$HOME", str(home)))
    return home / "Desktop"


def places_for(
    system: str, home: Path, env: Mapping[str, str], desktop: Path | None = None
) -> Places:
    """`system` is sys.platform ("win32", "linux", "darwin")."""
    if system == "win32":
        appdata = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
        programs = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return Places(desktop or home / "Desktop", programs / "Startup", programs, home / ".aos")
    if system == "darwin":
        return Places(
            desktop or home / "Desktop",
            home / "Library" / "LaunchAgents",
            home / "Applications",
            home / ".aos",
        )
    data = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    return Places(
        desktop or _xdg_desktop(home), config / "autostart", data / "applications", data / "aos"
    )


def windows_desktop() -> Path | None:
    """The real Desktop folder, which OneDrive often moves; None off Windows."""
    try:
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as found:
            value, _ = winreg.QueryValueEx(found, "Desktop")
        return Path(os.path.expandvars(str(value)))
    except (ImportError, OSError):
        return None


# --------------------------------------------------------------------------- file contents


def desktop_entry(launch: Launch, *, autostart: bool) -> str:
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={launch.title}",
        "Comment=The dashboard, in its own window",
        f'Exec="{launch.python}" -m {MODULE}',
        f"Path={launch.root}",
        f"Icon={launch.icon_png}",
        "Terminal=false",
        "Categories=Utility;",
    ]
    if autostart:
        lines.append("X-GNOME-Autostart-enabled=true")
    return "\n".join(lines) + "\n"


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


# --------------------------------------------------------------------------- icons


def convert_icon(png: Path, target: Path, kind: str) -> Path | None:
    """The PNG as .ico or .icns with Pillow; None when it cannot be made (no icon then)."""
    try:
        from PIL import Image

        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(png) as image:
            square = image.convert("RGBA")
            if kind == "ico":
                square.save(target, format="ICO", sizes=ICO_SIZES)
            else:
                square.resize((512, 512)).save(target, format="ICNS")
    except (OSError, ValueError, KeyError) as failure:
        log.warning("could not make the %s icon: %s", kind, failure)
        return None
    return target


# --------------------------------------------------------------------------- per OS


def _write(path: Path, content: str | bytes, mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")
    if mode is not None:
        path.chmod(mode)
    return path


def paths_of(system: str, launch: Launch, places: Places, *, autostart_only: bool) -> list[Path]:
    """Every file an install writes (and an uninstall removes)."""
    if system == "win32":
        found = [places.startup / f"{launch.title}.lnk"]
        if not autostart_only:
            found.append(places.desktop / f"{launch.title}.lnk")
            if places.menu is not None:
                found.append(places.menu / f"{launch.title}.lnk")
            found.append(places.icons / f"{launch.slug}.ico")
        return found
    if system == "darwin":
        found = [places.startup / f"local.aos.{launch.slug}.plist"]
        if not autostart_only:
            found.append(places.desktop / f"{launch.title}.app")
            if places.menu is not None:
                found.append(places.menu / f"{launch.title}.app")
        return found
    found = [places.startup / f"{launch.slug}.desktop"]
    if not autostart_only:
        found.append(places.desktop / f"{launch.slug}.desktop")
        if places.menu is not None:
            found.append(places.menu / f"{launch.slug}.desktop")
    return found


def _install_windows(launch: Launch, places: Places, links: list[Path], run: Runner) -> None:
    icon = None
    if len(links) > 1:
        icon = convert_icon(launch.icon_png, places.icons / f"{launch.slug}.ico", "ico")
    for link in links:
        link.parent.mkdir(parents=True, exist_ok=True)
    script = shortcut_script(launch, links, icon)
    run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])


def _install_linux(launch: Launch, places: Places, paths: list[Path], run: Runner) -> None:
    for path in paths:
        startup = path.parent == places.startup
        _write(path, desktop_entry(launch, autostart=startup), 0o755)
        if path.parent == places.desktop:
            run(["gio", "set", str(path), "metadata::trusted", "true"])


def _install_mac(launch: Launch, paths: list[Path]) -> None:
    _write(paths[0], launch_agent(launch))
    for bundle in paths[1:]:
        contents = bundle / "Contents"
        _write(contents / "Info.plist", app_info(launch))
        _write(contents / "MacOS" / "launcher", app_launcher(launch), 0o755)
        convert_icon(launch.icon_png, contents / "Resources" / "app.icns", "icns")


def install(
    system: str,
    launch: Launch,
    places: Places,
    run: Runner = run_quietly,
    *,
    autostart_only: bool = False,
) -> list[Path]:
    paths = paths_of(system, launch, places, autostart_only=autostart_only)
    if system == "win32":
        _install_windows(launch, places, [p for p in paths if p.suffix == ".lnk"], run)
    elif system == "darwin":
        _install_mac(launch, paths)
    else:
        _install_linux(launch, places, paths, run)
    return paths


def uninstall(
    system: str, launch: Launch, places: Places, *, autostart_only: bool = False
) -> list[Path]:
    """Remove what install wrote; returns what was there."""
    return _remove(paths_of(system, launch, places, autostart_only=autostart_only))


def remove_legacy(system: str, launch: Launch, places: Places) -> list[Path]:
    """What the old voice app and the browser window opener installed; returns what was there."""
    old = paths_of(system, replace(launch, label="Voice"), places, autostart_only=False)
    if system == "win32":
        legacy = replace(launch, label="Voice")
        old += [
            places.startup / BROWSER_OPENER,
            places.icons.parent / ".aos-voice" / f"{legacy.slug}.ico",
        ]
    return _remove(old)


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
    """The Windows shortcuts an install made for `title` that exist right now."""
    places = places_for("win32", Path.home(), os.environ, windows_desktop())
    found = [places.startup / f"{title}.lnk", places.desktop / f"{title}.lnk"]
    if places.menu is not None:
        found.append(places.menu / f"{title}.lnk")
    return [p for p in found if p.is_file()]
