"""What works on this Windows PC: detection only, nothing is opened or recorded.

Standard library only, so `run.py --check` can ask before anything is installed.
"""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

_CAMERAS = (
    "@(Get-CimInstance Win32_PnPEntity | "
    "Where-Object { $_.PNPClass -in 'Camera','Image' }).Count"
)
_TAILSCALE = Path(r"C:\Program Files\Tailscale\tailscale.exe")


def capabilities() -> dict[str, bool]:
    return {
        "click and read in apps": find_spec("pywinauto") is not None,
        "microphone": _microphones() > 0,
        "camera": _cameras() > 0,
        "ffprobe": _ffprobe(),
        "tailscale": shutil.which("tailscale") is not None or _TAILSCALE.is_file(),
        "telegram calls": find_spec("pytgcalls") is not None,
    }


def _microphones() -> int:
    # Counts the devices; opens none.
    return int(ctypes.windll.winmm.waveInGetNumDevs()) if sys.platform == "win32" else 0


def _cameras() -> int:
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _CAMERAS],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return int(done.stdout.strip() or 0)
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def _ffprobe() -> bool:
    packages = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    folders = [*packages.glob("*FFmpeg*/*/bin"), Path("C:/ffmpeg/bin")]
    folders.append(Path("C:/Program Files/ffmpeg/bin"))
    found = shutil.which("ffprobe") is not None
    return found or any((folder / "ffprobe.exe").is_file() for folder in folders)
