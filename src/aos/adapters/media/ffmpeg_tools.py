"""The ffmpeg binary that ships in imageio-ffmpeg, and the few ways we call it."""

from __future__ import annotations

import importlib
import re
import subprocess
from pathlib import Path

from aos.ports.media import MediaError

TIMEOUT_SECONDS = 600
DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


def binary() -> str:
    # Imported by name: the package ships no type information, and this keeps
    # the module checkable whether or not mypy is told to look away.
    try:
        return str(importlib.import_module("imageio_ffmpeg").get_ffmpeg_exe())
    except (ImportError, RuntimeError) as failure:
        msg = f"no ffmpeg binary available: {failure}"
        raise MediaError(msg) from failure


def call(command: list[str], timeout: int = TIMEOUT_SECONDS) -> subprocess.CompletedProcess[str]:
    try:
        # A list of arguments, no shell; the binary path comes from imageio-ffmpeg.
        return subprocess.run(  # noqa: S603
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as failure:
        msg = f"ffmpeg took longer than {timeout}s"
        raise MediaError(msg) from failure


def run(*args: str, timeout: int = TIMEOUT_SECONDS) -> None:
    """ffmpeg with these arguments; a failure says what ffmpeg itself said."""
    result = call([binary(), "-hide_banner", "-loglevel", "error", "-y", *args], timeout)
    if result.returncode != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-8:])
        msg = f"ffmpeg failed: {tail or f'exit {result.returncode}'}"
        raise MediaError(msg)


def duration(media: Path) -> float:
    # ffmpeg with an input and no output exits non-zero by design; only the
    # banner it prints matters here.
    result = call([binary(), "-hide_banner", "-i", str(media)])
    found = DURATION.search(result.stderr)
    if not found:
        msg = f"cannot tell how long {media.name} is"
        raise MediaError(msg)
    hours, minutes, secs = found.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(secs)


def banner(media: Path) -> str:
    """What ffmpeg prints about a file: streams, sizes, codecs."""
    return call([binary(), "-hide_banner", "-i", str(media)]).stderr
