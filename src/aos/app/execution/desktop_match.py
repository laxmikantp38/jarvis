"""The pure half of the desktop tools: which app or window a name means, whose window it is,
and whether the system shows an action took effect. No OS calls, so it is tested directly.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from aos.ports.desktop import MAXIMISED, MINIMISED, NORMAL, InstalledApp, Monitor, Window

TYPED_SHOWN = 80
SNAP_SLACK_PX = 24
APP_PATHS = "app-paths"

# The one list of control names that wait for his approval, for desktop and browser clicks.
_RISKY = re.compile(
    r"\b(send|pay|buy|purchase|delete|remove|submit|confirm|place\s+order|check\s*out|"
    r"sign[\s-]*(in|up)|log[\s-]*in|subscribe|follow|post|publish|install|download|transfer|"
    r"agree|accept\s+(all\s+|the\s+|our\s+)?terms)\b",
    re.IGNORECASE,
)
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_WORD = re.compile(r"[a-z0-9+#]+")

# Spoken names whose process is called something else.
_PROCESS_ALIAS = {
    "word": "winword",
    "microsoft word": "winword",
    "powerpoint": "powerpnt",
    "microsoft powerpoint": "powerpnt",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "file explorer": "explorer",
    "google chrome": "chrome",
    "excel": "excel",
    "microsoft excel": "excel",
}

# Ways of naming the assistant itself, beyond its configured name.
_SELF = frozenset({"yourself", "you", "your window", "assistant", "the assistant", "self"})


def is_risky_click(inputs: Mapping[str, str]) -> bool:
    """A click whose control means sending, paying, signing in, posting, deleting or the like.

    `control` is the desktop tool's input, `name` the browser's.
    """
    wanted = f"{inputs.get('control', '')} {inputs.get('name', '')}"
    return bool(_RISKY.search(_INVISIBLE.sub("", unicodedata.normalize("NFKC", wanted))))


def norm(text: str) -> str:
    return " ".join(_WORD.findall(text.lower()))


def stem(process: str) -> str:
    name = process.lower().rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    return name.removesuffix(".exe").removesuffix(".app")


def summarised(text: str) -> str:
    """The typed text as the log may show it: in full up to 80 characters, then cut."""
    if len(text) <= TYPED_SHOWN:
        return text
    return f"{text[: TYPED_SHOWN - 3]}... ({len(text)} chars)"


# --- matching ----------------------------------------------------------------


def match_apps(query: str, apps: Iterable[InstalledApp]) -> list[InstalledApp]:
    """Installed apps the name means: an exact name wins, else every word must appear.

    A registry App Paths entry is named after its file (code, winword), so its exact match
    only wins when no other app's name holds the words too: "code" then lists VS Code and
    the other Code apps, and he picks.
    """
    wanted = norm(query)
    if not wanted:
        return []
    unique: dict[str, InstalledApp] = {}
    for app in apps:
        key = norm(app.name)
        if key not in unique or unique[key].source == APP_PATHS:
            unique[key] = app
    exact = unique.get(wanted)
    if exact is not None and exact.source != APP_PATHS:
        return [exact]
    words = wanted.split()
    found = [
        app
        for key, app in unique.items()
        if key != wanted and all(any(p.startswith(w) for p in key.split()) for w in words)
    ]
    found.sort(key=lambda app: (len(app.name), app.name.lower()))
    return [exact, *found] if exact is not None else found


def close_matches(query: str, apps: Iterable[InstalledApp]) -> list[str]:
    names = sorted({app.name for app in apps})
    keyed = {norm(name): name for name in names}
    near = difflib.get_close_matches(norm(query), list(keyed), n=5, cutoff=0.5)
    return [keyed[key] for key in near]


def app_windows(query: str, windows: Iterable[Window]) -> list[Window]:
    """Windows of the app called `query`: by its process first, else by the window title."""
    wanted = norm(query)
    if not wanted:
        return []
    every = list(windows)
    process = _PROCESS_ALIAS.get(wanted, wanted.replace(" ", ""))
    by_process = [w for w in every if stem(w.process) == process]
    if by_process:
        return _front_first(by_process)
    pattern = re.compile(rf"(^| ){re.escape(wanted)}( |$)")
    return _front_first([w for w in every if pattern.search(norm(w.title))])


def _front_first(windows: list[Window]) -> list[Window]:
    return sorted(windows, key=lambda w: not w.focused)


@dataclass(frozen=True)
class OwnWindows:
    """The assistant's own windows and processes, which no desktop tool may act on."""

    name: str
    pids: frozenset[int] = frozenset()
    runs_here: Callable[[int], bool] = field(default=lambda pid: False)
    """True for a process of this service or its app window (checked per candidate)."""

    def means_me(self, app: str) -> bool:
        wanted = norm(app)
        return wanted in _SELF or (bool(norm(self.name)) and wanted == norm(self.name))

    def owns(self, window: Window) -> bool:
        """Its process, or a window titled with its name (the app window, or a browser tab
        showing the dashboard: "Name - Google Chrome"). A title that merely starts with the
        word, like a document about it, is not its window."""
        if window.pid in self.pids:
            return True
        name = self.name.strip().casefold()
        title = window.title.strip().casefold()
        if name and (title == name or title.startswith((f"{name} - ", f"{name} — "))):
            return True
        return self.runs_here(window.pid)


# --- read-back -----------------------------------------------------------------


def monitor_of(window: Window, monitors: list[Monitor]) -> int:
    """The index of the screen holding the window's centre; -1 when none does."""
    x, y = window.centre
    for index, screen in enumerate(monitors):
        if screen.holds(x, y):
            return index
    return -1


def _snapped(window: Window, screen: Monitor, side: str) -> bool:
    left, _, right, _ = window.rect
    half = screen.width // 2
    edge_ok = (
        abs(left - screen.left) <= SNAP_SLACK_PX
        if side == "left"
        else abs(right - screen.right) <= SNAP_SLACK_PX
    )
    return window.state != MINIMISED and edge_ok and abs((right - left) - half) <= SNAP_SLACK_PX


def verified(
    action: str, after: Window | None, monitors: list[Monitor], target: Monitor | None
) -> bool:
    """Whether the window as it is now shows the action took effect."""
    if action == "close":
        return after is None
    if after is None:
        return False
    if action == "minimise":
        return after.state == MINIMISED
    if action == "maximise":
        return after.state == MAXIMISED
    if action == "restore":
        return after.state == NORMAL
    if action == "focus":
        return after.focused
    if action in ("snap_left", "snap_right") and target is not None:
        return _snapped(after, target, action.removeprefix("snap_"))
    if action == "move_monitor" and target is not None:
        return monitor_of(after, monitors) == monitors.index(target)
    return False
