"""What works on this Linux PC: detection only, nothing is opened or recorded.

Standard library only, so `run.py --check` can ask before anything is installed.
"""

from __future__ import annotations

import shutil
from importlib.util import find_spec
from pathlib import Path


def capabilities() -> dict[str, bool]:
    return {
        "click and read in apps": False,  # the Linux desktop control has neither
        "microphone": _capture_devices(),
        "camera": any(Path("/dev").glob("video*")),
        "ffprobe": _ffprobe(),
        "tailscale": shutil.which("tailscale") is not None,
        "telegram calls": find_spec("pytgcalls") is not None,
    }


def _capture_devices() -> bool:
    try:
        return "capture" in Path("/proc/asound/pcm").read_text(encoding="utf-8")
    except OSError:
        return False


def _ffprobe() -> bool:
    folders = (Path("/usr/local/bin"), Path("/snap/bin"))
    found = shutil.which("ffprobe") is not None
    return found or any((folder / "ffprobe").is_file() for folder in folders)
