"""The Mac itself: scripts, power, notifications, clipboard, sounds and idle time.

Only what macOS already ships is used (osascript, pbcopy, pmset, afplay, ioreg).
"""

from __future__ import annotations

import os
import re
import ssl
import subprocess
import sys
from pathlib import Path
from typing import Any

from aos.platforms.process import SHORT_TIMEOUT_SECONDS, run_process
from aos.ports.execution import ToolResult

COMPUTER = "Mac"
SYSTEM = "macOS"
SCRIPT_LANGUAGE = "zsh shell"
SHUTDOWN_DELAY_SECONDS = 60
DETACHED: dict[str, Any] = {"start_new_session": True}
UNKILLABLE = frozenset(
    {"kernel_task", "launchd", "windowserver", "loginwindow", "securityd", "opendirectoryd",
     "configd", "coreaudiod", "syslogd", "tccd"}
)  # fmt: skip

_MARK = "aos-delayed-power"
_LOGIN = "/System/Library/PrivateFrameworks/login.framework/Versions/Current/login"


def _delayed(verb: str) -> list[str]:
    """After the delay, in the background; `cancel` finds it by the mark."""
    ask = f"/usr/bin/osascript -e 'tell application \"System Events\" to {verb}'"
    return [
        "/bin/sh",
        "-c",
        f"( : {_MARK}; sleep {SHUTDOWN_DELAY_SECONDS}; {ask} ) >/dev/null 2>&1 </dev/null &",
    ]


POWER: dict[str, list[str]] = {
    "lock": [sys.executable, "-c",
             f"import ctypes; ctypes.CDLL({_LOGIN!r}).SACLockScreenImmediate()"],
    "sleep": ["/usr/bin/pmset", "sleepnow"],
    "restart": _delayed("restart"),
    "shutdown": _delayed("shut down"),
    "cancel": ["/usr/bin/pkill", "-f", _MARK],
}  # fmt: skip
FIRE_AND_FORGET = frozenset({"lock", "sleep"})

FONT_DIRS = (
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts"),
)
FONT_NAMES = {
    "georgia.ttf": "Georgia.ttf",
    "georgiab.ttf": "Georgia Bold.ttf",
    "georgiai.ttf": "Georgia Italic.ttf",
    "times.ttf": "Times New Roman.ttf",
    "timesbd.ttf": "Times New Roman Bold.ttf",
    "timesi.ttf": "Times New Roman Italic.ttf",
    "arial.ttf": "Arial.ttf",
    "arialbd.ttf": "Arial Bold.ttf",
}
"""The shared code names fonts by their Windows files; these are the same faces here."""

TAILSCALE = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")


def ffprobe_folders() -> list[Path]:
    return [Path("/usr/local/bin"), Path("/opt/homebrew/bin")]


def prepare() -> None:
    """Python from python.org has no certificates on a Mac until they are installed, and every
    secure connection fails; use the ones that come with the project's own libraries."""
    if (
        os.environ.get("SSL_CERT_FILE")
        or Path(ssl.get_default_verify_paths().openssl_cafile).exists()
    ):
        return
    try:
        import certifi
    except ImportError:
        return
    os.environ["SSL_CERT_FILE"] = certifi.where()


def run_script(
    script: str, *, timeout: int, cwd: Path | None = None, env: dict[str, str] | None = None
) -> ToolResult:
    return run_process(["/bin/zsh", "-c", script], timeout=timeout, cwd=cwd, env=env)


def notify(title: str, text: str) -> None:
    """The text arrives as arguments, so nothing the model wrote is read as a script."""
    show = "display notification (item 2 of argv) with title (item 1 of argv)"
    subprocess.Popen(  # noqa: S603 - list args, no shell
        ["/usr/bin/osascript", "-e", "on run argv", "-e", show, "-e", "end run", title, text],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _utf8() -> dict[str, str]:
    """pbcopy and pbpaste read the text's encoding from here; a login start has none set."""
    return {**os.environ, "LC_CTYPE": "UTF-8"}


def read_clipboard() -> ToolResult:
    return run_process(["/usr/bin/pbpaste"], timeout=SHORT_TIMEOUT_SECONDS, env=_utf8())


def write_clipboard(text: str) -> ToolResult:
    return run_process(["/usr/bin/pbcopy"], timeout=SHORT_TIMEOUT_SECONDS, env=_utf8(), stdin=text)


def _open(*args: str) -> None:
    done = run_process(["/usr/bin/open", *args], timeout=SHORT_TIMEOUT_SECONDS)
    if not done.ok:
        raise OSError(done.error)


def shell_open(target: str) -> None:
    """What a double-click would do."""
    _open(target)


def open_app(name: str, args: list[str]) -> None:
    """An application by its name, as in Spotlight."""
    _open("-a", name, *(["--args", *args] if args else []))


def beep(hertz: int, milliseconds: int) -> bool:
    """macOS has no plain tone; a system alert sound carries as well."""
    del hertz, milliseconds
    sound = "/System/Library/Sounds/Sosumi.aiff"
    return run_process(["/usr/bin/afplay", sound], timeout=5).ok


def idle_seconds() -> float | None:
    """Seconds since the last keyboard or mouse input, or None when macOS does not say."""
    read = run_process(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4", "-k", "HIDIdleTime"],
                       timeout=5)  # fmt: skip
    found = re.search(r'"HIDIdleTime" = (\d+)', read.outputs.get("stdout", ""))
    return int(found.group(1)) / 1e9 if found else None
