"""The Linux PC itself: scripts, power, notifications, clipboard, sounds and idle time.

Desktops differ, so each job tries the usual helpers in turn and says what to install when none
of them is there.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from aos.platforms.process import SHORT_TIMEOUT_SECONDS, run_process
from aos.ports.execution import ToolResult

COMPUTER = "Linux PC"
SYSTEM = "Linux"
SCRIPT_LANGUAGE = "bash shell"
SHUTDOWN_DELAY_SECONDS = 60
DETACHED: dict[str, Any] = {"start_new_session": True}
UNKILLABLE = frozenset(
    {"systemd", "init", "kthreadd", "dbus-daemon", "dbus-broker", "systemd-logind",
     "systemd-journald", "xorg", "xwayland", "gnome-shell", "kwin_wayland", "kwin_x11"}
)  # fmt: skip

POWER: dict[str, list[str]] = {
    "lock": ["loginctl", "lock-session"],
    "sleep": ["systemctl", "suspend"],
    "restart": ["shutdown", "-r", "+1"],
    "shutdown": ["shutdown", "-h", "+1"],
    "cancel": ["shutdown", "-c"],
}
FIRE_AND_FORGET = frozenset({"lock", "sleep"})

FONT_DIRS = (Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu"))
FONT_NAMES: dict[str, str] = {}
TAILSCALE = Path("/usr/bin/tailscale")
CLIPBOARD_HINT = "the clipboard needs wl-clipboard or xclip: sudo apt install wl-clipboard xclip"
_READ = (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"],
         ["xsel", "-b", "-o"])  # fmt: skip
_WRITE = (["wl-copy"], ["xclip", "-selection", "clipboard", "-i"], ["xsel", "-b", "-i"])
_SOUND = "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"


def ffprobe_folders() -> list[Path]:
    return [Path("/usr/local/bin"), Path("/snap/bin")]


def prepare() -> None:
    """Linux distributions come with certificates; nothing to do."""


def run_script(
    script: str, *, timeout: int, cwd: Path | None = None, env: dict[str, str] | None = None
) -> ToolResult:
    return run_process(["/bin/bash", "-c", script], timeout=timeout, cwd=cwd, env=env)


def notify(title: str, text: str) -> None:
    subprocess.Popen(  # noqa: S603 - list args, no shell
        ["notify-send", "--", title, text],  # noqa: S607 - the desktop's own helper
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _clipboard(tools: tuple[list[str], ...], text: str | None) -> ToolResult:
    result = ToolResult(ok=False, error=CLIPBOARD_HINT, stage="spawn")
    for tool in tools:
        if shutil.which(tool[0]) is None:
            continue
        result = _copy(tool, text) if text is not None else run_process(
            tool, timeout=SHORT_TIMEOUT_SECONDS
        )  # fmt: skip
        if result.ok:
            break  # the Wayland helper fails on X11 and the other way round: try the next
    return result


def _copy(tool: list[str], text: str) -> ToolResult:
    """The helper stays behind to serve the text, so its output must not be waited on."""
    try:
        done = subprocess.run(  # noqa: S603 - list args, no shell
            tool,
            input=text.encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=SHORT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as failure:
        return ToolResult(ok=False, error=f"{tool[0]} failed: {failure}", stage="run")
    if done.returncode != 0:
        return ToolResult(ok=False, error=f"{tool[0]} failed", stage="run")
    return ToolResult(ok=True)


def read_clipboard() -> ToolResult:
    return _clipboard(_READ, None)


def write_clipboard(text: str) -> ToolResult:
    return _clipboard(_WRITE, text)


def shell_open(target: str) -> None:
    done = run_process(["xdg-open", target], timeout=SHORT_TIMEOUT_SECONDS)
    if not done.ok:
        raise OSError(done.error)


def open_app(name: str, args: list[str]) -> None:
    """A desktop entry by name; programs on PATH are started before this is asked."""
    done = run_process(["gtk-launch", name, *args], timeout=SHORT_TIMEOUT_SECONDS)
    if not done.ok:
        raise OSError(done.error)


def beep(hertz: int, milliseconds: int) -> bool:
    del hertz, milliseconds
    for player in ("paplay", "pw-play"):
        if shutil.which(player) and Path(_SOUND).is_file():
            return run_process([player, _SOUND], timeout=10).ok
    return False


def idle_seconds() -> float | None:
    """From xprintidle (X11) when it is installed; otherwise unknown."""
    if shutil.which("xprintidle") is None:
        return None
    read = run_process(["xprintidle"], timeout=5).outputs.get("stdout", "").strip()
    return int(read) / 1000 if read.isdigit() else None
