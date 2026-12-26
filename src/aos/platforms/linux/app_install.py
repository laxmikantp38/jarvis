"""The desktop app on Linux: `.desktop` entries in the autostart folder, on the desktop
(executable, and marked trusted where `gio` exists) and in the applications menu."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from aos.platforms.app_files import MODULE, Launch, Places, Runner, write


def _xdg_desktop(home: Path) -> Path:
    dirs = home / ".config" / "user-dirs.dirs"
    if dirs.is_file():
        for line in dirs.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("XDG_DESKTOP_DIR="):
                value = line.split("=", 1)[1].strip().strip('"')
                return Path(value.replace("$HOME", str(home)))
    return home / "Desktop"


def places(home: Path, env: Mapping[str, str], desktop: Path | None) -> Places:
    data = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    return Places(
        desktop or _xdg_desktop(home), config / "autostart", data / "applications", data / "aos"
    )


def real_desktop() -> Path | None:
    return None


def paths(launch: Launch, places: Places, *, autostart_only: bool) -> list[Path]:
    found = [places.startup / f"{launch.slug}.desktop"]
    if not autostart_only:
        found.append(places.desktop / f"{launch.slug}.desktop")
        if places.menu is not None:
            found.append(places.menu / f"{launch.slug}.desktop")
    return found


def legacy(old: Launch, places: Places) -> list[Path]:
    del old, places
    return []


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


def install(launch: Launch, places: Places, paths: list[Path], run: Runner) -> None:
    for path in paths:
        startup = path.parent == places.startup
        write(path, desktop_entry(launch, autostart=startup), 0o755)
        if path.parent == places.desktop:
            run(["gio", "set", str(path), "metadata::trusted", "true"])
