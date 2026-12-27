"""What works on this Mac: detection only, nothing is opened or recorded.

Standard library only, so `run.py --check` can ask before anything is installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from importlib.util import find_spec
from pathlib import Path
from typing import Any

_TAILSCALE = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")


def capabilities() -> dict[str, bool]:
    return {
        "click and read in apps": False,  # the Mac desktop control has neither
        "microphone": any(
            "coreaudio_device_input" in device
            for group in _profile("SPAudioDataType")
            for device in group.get("_items") or []
        ),
        "camera": bool(_profile("SPCameraDataType")),
        "ffprobe": _ffprobe(),
        "tailscale": shutil.which("tailscale") is not None or _TAILSCALE.is_file(),
        "telegram calls": _calls(),
    }


def _profile(kind: str) -> list[dict[str, Any]]:
    """One section of the system's own hardware report."""
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command
            ["/usr/sbin/system_profiler", kind, "-json"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        found = json.loads(done.stdout)[kind]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return []
    return found if isinstance(found, list) else []


def _ffprobe() -> bool:
    folders = (Path("/usr/local/bin"), Path("/opt/homebrew/bin"))
    found = shutil.which("ffprobe") is not None
    return found or any((folder / "ffprobe").is_file() for folder in folders)


def _calls() -> bool:
    """Here, or through the small Linux system `scripts/mac/setup.sh` makes (see `calls.py`)."""
    if find_spec("pytgcalls") is not None:
        return True
    lima = shutil.which("limactl") or str(Path.home() / ".local" / "bin" / "limactl")
    return Path(lima).is_file() and (Path.home() / ".lima" / "calls").is_dir()
