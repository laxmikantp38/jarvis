"""The ffmpeg binary that ships in imageio-ffmpeg, and the few ways we call it."""

from __future__ import annotations

import contextlib
import importlib
import re
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path

from PIL import Image

from aos.common.workhold import run_heavy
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


def run(*args: str, timeout: int = TIMEOUT_SECONDS, speech: bool = False) -> None:
    """ffmpeg with these arguments; a failure says what ffmpeg itself said.

    It waits while the owner is talking, unless it is `speech`: that is the talk itself."""
    command = [binary(), "-hide_banner", "-loglevel", "error", "-y", *args]
    if speech:
        result = call(command, timeout)
    else:
        try:
            result = run_heavy(command, timeout, "working on a video")
        except subprocess.TimeoutExpired as failure:
            msg = f"ffmpeg took longer than {timeout}s"
            raise MediaError(msg) from failure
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


MEAN_VOLUME = re.compile(r"mean_volume:\s*(-?[\d.]+|-inf) dB")


def mean_volume(media: Path) -> float | None:
    """The file's mean loudness in dB (ffmpeg volumedetect); None when it has no audio at all."""
    if "Audio:" not in banner(media):
        return None
    result = call([binary(), "-hide_banner", "-i", str(media), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    found = MEAN_VOLUME.search(result.stderr)
    if found is None:
        return None
    return float("-inf") if found.group(1) == "-inf" else float(found.group(1))


def banner(media: Path) -> str:
    """What ffmpeg prints about a file: streams, sizes, codecs."""
    return call([binary(), "-hide_banner", "-i", str(media)]).stderr


def encode(frames: Iterable[Image.Image], size: tuple[int, int], fps: int, out: Path) -> int:
    """Raw RGB frames piped straight into an H.264 file with no sound; returns the frame count.

    ffmpeg's own messages go to a file rather than a pipe, so a chatty encoder can never fill
    a pipe nobody is reading and stall the frames being written.
    """
    command = [
        binary(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps),
        "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-threads", "1", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out),
    ]  # fmt: skip
    count = 0
    with tempfile.TemporaryFile() as errors:
        # A list of arguments, no shell; the binary path comes from imageio-ffmpeg.
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=errors)  # noqa: S603
        assert process.stdin is not None  # noqa: S101 - asked for just above
        try:
            for frame in frames:
                process.stdin.write(frame.convert("RGB").tobytes())
                count += 1
        except (BrokenPipeError, OSError):
            pass  # ffmpeg stopped; its own message says why
        finally:
            with contextlib.suppress(OSError):
                process.stdin.close()
        try:
            code = process.wait(timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as failure:
            process.kill()
            msg = f"ffmpeg took longer than {TIMEOUT_SECONDS}s"
            raise MediaError(msg) from failure
        if code != 0:
            errors.seek(0)
            tail = errors.read().decode("utf-8", "replace").strip().splitlines()[-8:]
            msg = f"ffmpeg failed: {chr(10).join(tail) or f'exit {code}'}"
            raise MediaError(msg)
    return count
