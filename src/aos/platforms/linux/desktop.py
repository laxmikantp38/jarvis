"""Linux desktop control, best effort: wmctrl and xdotool on X11, when they are installed.

Without them every action fails with the line that installs them. Clicking a named control and
reading a window's text need an accessibility bridge this adapter does not have, so those two
say "unsupported here". Wayland sessions mostly refuse outside window control altogether.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.ports.desktop import (
    MAXIMISED,
    MINIMISED,
    NORMAL,
    DesktopUnavailable,
    InstalledApp,
    Monitor,
    Window,
)

TOOLS_HINT = "window control on Linux needs wmctrl and xdotool: sudo apt install wmctrl xdotool"
UNSUPPORTED = "clicking and reading inside apps is unsupported here (Linux)"
TIMEOUT_S = 10
_FIELD_CODE = re.compile(r"\s*%[a-zA-Z]")
_MONITOR = re.compile(r" connected (?:primary )?(\d+)x(\d+)\+(\d+)\+(\d+)")


def _run(args: list[str]) -> str:
    """Run a helper; DesktopUnavailable when it is not installed, OSError when it fails."""
    if shutil.which(args[0]) is None:
        raise DesktopUnavailable(TOOLS_HINT)
    done = subprocess.run(  # noqa: S603 - list args, no shell
        args, capture_output=True, text=True, timeout=TIMEOUT_S, check=False
    )
    if done.returncode != 0:
        msg = f"{args[0]} failed: {done.stderr.strip()[:200]}"
        raise OSError(msg)
    return done.stdout


def application_dirs() -> list[Path]:
    return [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path.home() / ".local" / "share" / "applications",
    ]


@dataclass
class LinuxDesktop:
    dirs: list[Path] = field(default_factory=application_dirs)
    run: Callable[[list[str]], str] = _run

    def installed(self, query: str) -> list[InstalledApp]:
        del query
        found = []
        for root in self.dirs:
            for path in sorted(root.glob("*.desktop")) if root.is_dir() else ():
                name = _entry(path, "Name")
                if name and _entry(path, "NoDisplay").lower() != "true":
                    found.append(InstalledApp(name, str(path), "desktop-file"))
        return found

    def launch(self, app: InstalledApp) -> None:
        if shutil.which("gtk-launch"):
            args = ["gtk-launch", Path(app.target).stem]
        else:
            command = _FIELD_CODE.sub("", _entry(Path(app.target), "Exec")).split()
            if not command:
                msg = f"{app.name} has no command to run"
                raise OSError(msg)
            args = command
        subprocess.Popen(  # noqa: S603 - list args from the app's own .desktop file
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def processes(self) -> set[int]:
        return set(psutil.pids())

    def windows(self) -> list[Window]:
        front = self._front()
        found = []
        for line in self.run(["wmctrl", "-lpG"]).splitlines():
            parts = line.split(None, 8)
            if len(parts) < 9:  # noqa: PLR2004 - id desk pid x y w h host title
                continue
            handle, pid = int(parts[0], 16), int(parts[2])
            x, y, w, h = (int(v) for v in parts[3:7])
            found.append(
                Window(
                    handle=handle,
                    title=parts[8],
                    pid=pid,
                    process=_process_name(pid),
                    state=self._state(handle),
                    rect=(x, y, x + w, y + h),
                    focused=handle == front,
                )
            )
        return found

    def _front(self) -> int:
        try:
            return int(self.run(["xdotool", "getactivewindow"]).strip() or 0)
        except (OSError, ValueError, DesktopUnavailable):
            return 0

    def _state(self, handle: int) -> str:
        try:
            props = self.run(["xprop", "-id", str(handle), "_NET_WM_STATE"])
        except (OSError, DesktopUnavailable):
            return NORMAL
        if "HIDDEN" in props:
            return MINIMISED
        return MAXIMISED if "MAXIMIZED_VERT" in props and "MAXIMIZED_HORZ" in props else NORMAL

    def monitors(self) -> list[Monitor]:
        found = []
        for line in self.run(["xrandr", "--query"]).splitlines():
            match = _MONITOR.search(line)
            if match:
                w, h, x, y = (int(v) for v in match.groups())
                found.append((" primary " not in line, Monitor(x, y, x + w, y + h)))
        found.sort(key=lambda pair: (pair[0], pair[1].left))
        return [screen for _, screen in found]

    def act(self, window: Window, action: str, target: Monitor | None = None) -> None:
        wid = hex(window.handle)
        commands = {
            "minimise": ["xdotool", "windowminimize", str(window.handle)],
            "maximise": ["wmctrl", "-ir", wid, "-b", "add,maximized_vert,maximized_horz"],
            "restore": ["wmctrl", "-ir", wid, "-b", "remove,maximized_vert,maximized_horz"],
            "focus": ["wmctrl", "-ia", wid],
            "close": ["wmctrl", "-ic", wid],
        }
        if action in commands:
            if action == "restore" and window.state == MINIMISED:
                self.run(["wmctrl", "-ia", wid])
            self.run(commands[action])
            return
        if target is None:
            msg = f"cannot {action} here"
            raise DesktopUnavailable(msg)
        self.run(["wmctrl", "-ir", wid, "-b", "remove,maximized_vert,maximized_horz"])
        half = target.width // 2
        left, top, right, bottom = window.rect
        if action == "snap_left":
            box = (target.left, target.top, half, target.bottom - target.top)
        elif action == "snap_right":
            box = (target.right - half, target.top, half, target.bottom - target.top)
        else:
            box = (target.left, target.top, right - left, bottom - top)
        self.run(["wmctrl", "-ir", wid, "-e", "0," + ",".join(str(v) for v in box)])

    def save_prompt(self, window: Window) -> str | None:
        for other in self.windows():
            if other.pid == window.pid and other.handle != window.handle:
                return other.title or "a dialog"
        return None

    def type_text(self, window: Window, text: str) -> None:
        if self._front() != window.handle:
            msg = "the window is not in front; nothing was typed"
            raise RuntimeError(msg)
        self.run(["xdotool", "type", "--delay", "20", "--", text])

    def click(self, window: Window, control: str) -> str:
        raise DesktopUnavailable(UNSUPPORTED)

    def read(self, window: Window, limit: int) -> str:
        raise DesktopUnavailable(UNSUPPORTED)


def _entry(path: Path, key: str) -> str:
    """One key of a .desktop file's [Desktop Entry] section."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    inside = False
    for line in lines:
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return ""


def _process_name(pid: int) -> str:
    try:
        return str(psutil.Process(pid).name())
    except (psutil.Error, OSError):
        return ""


def create() -> LinuxDesktop:
    return LinuxDesktop()
