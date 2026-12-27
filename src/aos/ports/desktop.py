"""Controlling apps and windows on his desktop: one small port, one adapter per OS.

The adapter only lists and acts. Deciding which window an app name means, whether a window is
the assistant's own, and whether an action really happened (the read-back) lives in the tools,
so it is the same on every OS and testable without a screen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

ACTIONS = (
    "minimise",
    "maximise",
    "restore",
    "focus",
    "snap_left",
    "snap_right",
    "move_monitor",
    "close",
)

NORMAL, MINIMISED, MAXIMISED, UNKNOWN = "normal", "minimised", "maximised", "unknown"


class DesktopUnavailable(RuntimeError):
    """This OS, or a missing library or permission, cannot do it. The message says what to do."""


class ControlNotFound(LookupError):
    """No control by that name in the window; `visible` names the ones there are."""

    def __init__(self, control: str, visible: tuple[str, ...]) -> None:
        super().__init__(f"no control named {control!r}")
        self.control = control
        self.visible = visible


@dataclass(frozen=True, slots=True)
class InstalledApp:
    name: str
    target: str
    """What launching it opens: a shortcut, an executable, a store app id or a .desktop file."""
    source: str


@dataclass(frozen=True, slots=True)
class Monitor:
    """A screen's work area (without the taskbar), in desktop pixels."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    def holds(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True, slots=True)
class Window:
    handle: int
    title: str
    pid: int
    process: str
    """The executable's file name, e.g. notepad.exe; empty when unknown."""
    state: str = UNKNOWN
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    """left, top, right, bottom."""
    focused: bool = False
    elevated: bool = False
    """It runs with administrator rights that his other programs do not have."""

    @property
    def centre(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2


class Desktop(Protocol):
    def installed(self, query: str) -> list[InstalledApp]:
        """Installed apps that may match `query`; a superset is fine, the caller matches."""
        ...

    def launch(self, app: InstalledApp) -> None:
        """Start it detached. Raises OSError when it cannot start at all."""
        ...

    def windows(self) -> list[Window]:
        """Visible top-level app windows, the front one first where the OS says."""
        ...

    def processes(self) -> set[int]:
        """Running process ids, to see a launch start a new one."""
        ...

    def monitors(self) -> list[Monitor]:
        """Screens, the primary first."""
        ...

    def act(self, window: Window, action: str, target: Monitor | None = None) -> None:
        """Ask for one of ACTIONS; `target` is the screen for snaps and moves.

        `close` asks the window to close, as its own close button would. It never kills.
        """
        ...

    def save_prompt(self, window: Window) -> str | None:
        """The title of a save or confirm dialog that window's app is showing, if any."""
        ...

    def type_text(self, window: Window, text: str) -> None:
        """Type into the window, which must be in front. Raises RuntimeError if it is not."""
        ...

    def click(self, window: Window, control: str) -> str:
        """Click the control with that name or label; returns its name. ControlNotFound if none."""
        ...

    def read(self, window: Window, limit: int) -> str:
        """The window's visible text, through the accessibility tree, at most `limit` chars."""
        ...
