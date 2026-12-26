"""macOS desktop control, best effort, through osascript.

Each running app with a window counts as one window here (its handle is its process id). Open,
focus, minimise and close work; typing works once the service's app has Accessibility
permission (System Settings > Privacy & Security > Accessibility), and says so when it has not.
Snapping, moving between screens, clicking and reading are unsupported here.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.ports.desktop import MINIMISED, NORMAL, DesktopUnavailable, InstalledApp, Monitor, Window

UNSUPPORTED = "unsupported here (macOS)"
PERMISSION = (
    "typing on macOS needs Accessibility permission for the assistant's app: System Settings > "
    "Privacy & Security > Accessibility"
)
TIMEOUT_S = 10
_APPS = (
    'tell application "System Events" to get the {name, unix id, frontmost} of '
    "(every process whose background only is false)"
)


def _osascript(lines: list[str], *argv: str) -> str:
    if shutil.which("osascript") is None:
        msg = "osascript is not available"
        raise DesktopUnavailable(msg)
    args = ["osascript"]
    for line in lines:
        args += ["-e", line]
    done = subprocess.run(  # noqa: S603 - list args; user text only ever arrives as argv
        [*args, *argv], capture_output=True, text=True, timeout=TIMEOUT_S, check=False
    )
    if done.returncode != 0:
        error = done.stderr.strip()
        if "not allowed" in error or "assistive" in error:
            raise DesktopUnavailable(PERMISSION)
        msg = f"osascript failed: {error[:200]}"
        raise OSError(msg)
    return done.stdout.strip()


def application_dirs() -> list[Path]:
    return [Path("/Applications"), Path("/System/Applications"), Path.home() / "Applications"]


@dataclass
class MacDesktop:
    dirs: list[Path] = field(default_factory=application_dirs)
    script: Callable[..., str] = _osascript

    def installed(self, query: str) -> list[InstalledApp]:
        del query
        found = []
        for root in self.dirs:
            for path in sorted(root.glob("*.app")) if root.is_dir() else ():
                found.append(InstalledApp(path.stem, str(path), "applications"))
        return found

    def launch(self, app: InstalledApp) -> None:
        subprocess.Popen(  # noqa: S603 - list args, no shell
            ["open", "-a", app.target],  # noqa: S607 - the system's own open
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def processes(self) -> set[int]:
        return set(psutil.pids())

    def windows(self) -> list[Window]:
        raw = self.script([_APPS])
        # "name1, name2, pid1, pid2, true, false": three lists flattened in order.
        parts = [p.strip() for p in raw.split(",")] if raw else []
        count = len(parts) // 3
        names, pids, fronts = parts[:count], parts[count : 2 * count], parts[2 * count :]
        found = []
        for name, pid, front in zip(names, pids, fronts, strict=False):
            if not pid.isdigit():
                continue
            found.append(
                Window(
                    handle=int(pid),
                    title=name,
                    pid=int(pid),
                    process=name,
                    state=self._state(name),
                    focused=front == "true",
                )
            )
        return found

    def _state(self, name: str) -> str:
        try:
            hidden = self.script(
                ["on run argv",
                 'tell application "System Events" to get miniaturized of window 1 of '
                 "process (item 1 of argv)",
                 "end run"],
                name,
            )  # fmt: skip
        except (OSError, DesktopUnavailable):
            return NORMAL
        return MINIMISED if hidden == "true" else NORMAL

    def monitors(self) -> list[Monitor]:
        return []

    def act(self, window: Window, action: str, target: Monitor | None = None) -> None:
        del target
        scripts = {
            "focus": "tell application (item 1 of argv) to activate",
            "close": "tell application (item 1 of argv) to quit",
            "minimise": 'tell application "System Events" to set miniaturized of every window '
            "of process (item 1 of argv) to true",
        }
        if action not in scripts:
            msg = f"{action} is {UNSUPPORTED}"
            raise DesktopUnavailable(msg)
        self.script(["on run argv", scripts[action], "end run"], window.title)

    def save_prompt(self, window: Window) -> str | None:
        del window
        return None

    def type_text(self, window: Window, text: str) -> None:
        front = any(w.focused and w.pid == window.pid for w in self.windows())
        if not front:
            msg = "the window is not in front; nothing was typed"
            raise RuntimeError(msg)
        self.script(
            ["on run argv", 'tell application "System Events" to keystroke (item 1 of argv)',
             "end run"],
            text,
        )  # fmt: skip

    def click(self, window: Window, control: str) -> str:
        msg = f"clicking a control is {UNSUPPORTED}"
        raise DesktopUnavailable(msg)

    def read(self, window: Window, limit: int) -> str:
        msg = f"reading a window is {UNSUPPORTED}"
        raise DesktopUnavailable(msg)


def create() -> MacDesktop:
    return MacDesktop()
