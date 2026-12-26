"""What installing the desktop app means on every system; each folder's `app_install` does it."""

from __future__ import annotations

import logging
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MODULE = "aos.desktop"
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


def write(path: Path, content: str | bytes, mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")
    if mode is not None:
        path.chmod(mode)
    return path
