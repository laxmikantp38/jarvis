"""The desktop.* tools: open apps by name, handle their windows, type, click and read inside them.

Every action is read back from the system before it is called done: a window that should be
minimised is looked at again, a typed word is looked for in the window's text. When the
read-back cannot confirm it, the answer is `unverified`, never `done`. The assistant's own
window and process are never touched, whatever the app name says.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from aos.app.execution.desktop_match import (
    OwnWindows,
    app_windows,
    close_matches,
    match_apps,
    monitor_of,
    norm,
    stem,
    summarised,
    verified,
)
from aos.app.execution.launch_guard import runs_commands, takes_commands
from aos.ports.desktop import (
    ACTIONS,
    ControlNotFound,
    Desktop,
    DesktopUnavailable,
    InstalledApp,
    Monitor,
    Window,
)
from aos.ports.execution import Tool, ToolResult

DONE, UNVERIFIED, AMBIGUOUS, SAVE_PROMPT = "done", "unverified", "ambiguous", "save_prompt"
OPEN_WAIT_S = 5.0
ACT_WAIT_S = 2.0
CLOSE_WAIT_S = 3.0
POLL_S = 0.25
READ_LIMIT = 4_000
MAX_LISTED = 12
APPS_LISTED = 50

# --- the shared base ---------------------------------------------------------------


def _fail(error: str, stage: str, **outputs: str) -> ToolResult:
    return ToolResult(ok=False, error=error, stage=stage, outputs=outputs)


@dataclass(frozen=True)
class _DesktopTool:
    desktop: Desktop
    own: OwnWindows
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        app = inputs.get("app", "").strip()
        if not app:
            return _fail("no app given", "inputs")
        if self.own.means_me(app):
            return _fail("that is my own window; I never act on it", "own_window")
        try:
            return self.run(app, inputs)
        except DesktopUnavailable as missing:
            return _fail(str(missing), "unsupported")
        except (OSError, RuntimeError) as failure:
            return _fail(f"{type(failure).__name__}: {failure}", "desktop")

    def run(self, app: str, inputs: dict[str, str]) -> ToolResult:
        raise NotImplementedError

    def poll(self, check: Callable[[], bool], seconds: float) -> bool:
        """Check until true or out of time; at least once."""
        deadline = self.clock() + seconds
        while True:
            if check():
                return True
            if self.clock() >= deadline:
                return False
            self.sleep(POLL_S)

    def windows_of(self, app: str) -> list[Window] | ToolResult:
        """The app's windows that are not ours, or the failure to report."""
        found = app_windows(app, self.desktop.windows())
        theirs = [w for w in found if not self.own.owns(w)]
        if theirs:
            return theirs
        if found:
            return _fail("that is my own window; I never act on it", "own_window")
        return _fail(f"{app} is not running (no window of it is open)", "not_running")

    def off_limits(self, app: str, window: Window) -> ToolResult | None:
        """The window found is judged too, not only the name asked for: that name is what an
        approval was decided on, and a title or a loose match can lead somewhere else."""
        if window.elevated:
            return _fail(f"{app} runs as administrator; he does that himself", "elevated")
        process = stem(window.process)
        if takes_commands(process) and not takes_commands(app):
            return _fail(
                f"that window belongs to {process}, which can run commands; ask again with "
                f"app={process} so he can approve it",
                "needs_approval",
            )
        return None

    def now(self, window: Window) -> Window | None:
        return next((w for w in self.desktop.windows() if w.handle == window.handle), None)


# --- the tools -------------------------------------------------------------------


@dataclass(frozen=True)
class AppsTool(_DesktopTool):
    @property
    def name(self) -> str:
        return "desktop.apps"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        query = inputs.get("query", "").strip()
        try:
            listed = self.desktop.installed(query)
        except DesktopUnavailable as missing:
            return _fail(str(missing), "unsupported")
        found = match_apps(query, listed) if query else sorted(listed, key=lambda a: a.name)
        if not found:
            near = close_matches(query, listed)
            return ToolResult(
                ok=True,
                outputs={
                    "apps": "(none)",
                    "close_matches": ", ".join(near) or "(none)",
                },
            )
        rows = [f"{app.name} ({app.source})" for app in found[:APPS_LISTED]]
        more = f" and {len(found) - APPS_LISTED} more" if len(found) > APPS_LISTED else ""
        return ToolResult(ok=True, outputs={"apps": "; ".join(rows) + more})


@dataclass(frozen=True)
class OpenTool(_DesktopTool):
    @property
    def name(self) -> str:
        return "desktop.open"

    def run(self, app: str, inputs: dict[str, str]) -> ToolResult:
        listed = self.desktop.installed(app)
        found = match_apps(app, listed)
        if not found:
            near = close_matches(app, listed)
            hint = f"; close matches: {', '.join(near)}" if near else ""
            return _fail(
                f"no installed app called {app}{hint}",
                "not_found",
                close_matches=", ".join(near),
            )
        if len(found) > 1:
            names = ", ".join(a.name for a in found[:MAX_LISTED])
            return ToolResult(
                ok=True,
                outputs={
                    "status": AMBIGUOUS,
                    "matches": names,
                    "note": "several apps match; ask him which one, then open it by full name",
                },
            )
        chosen = found[0]
        if not runs_commands(app) and (runs_commands(chosen.name) or runs_commands(chosen.target)):
            return _fail(
                f"{chosen.name} can run commands; ask again with its full name so he can "
                "approve it",
                "needs_approval",
            )
        before = {w.handle for w in self.desktop.windows()}
        pids = self.desktop.processes()
        self.desktop.launch(chosen)
        seen: list[Window] = []

        def appeared() -> bool:
            fresh = [w for w in self._its_windows(app, chosen) if w.handle not in before]
            seen[:] = fresh
            return bool(fresh)

        if self.poll(appeared, OPEN_WAIT_S):
            return ToolResult(
                ok=True,
                outputs={"status": DONE, "app": chosen.name, "window": seen[0].title},
                landed=(f"opened {chosen.name}; its window is up",),
            )
        started = bool(self.desktop.processes() - pids)
        note = (
            "it started, but no window of it was seen within 5 s"
            if started
            else "launched, but no new process or window was seen within 5 s (it may already "
            "be open)"
        )
        return ToolResult(ok=True, outputs={"status": UNVERIFIED, "app": chosen.name, "note": note})

    def _its_windows(self, app: str, chosen: InstalledApp) -> list[Window]:
        every = self.desktop.windows()
        found = {w.handle: w for w in app_windows(chosen.name, every)}
        found.update({w.handle: w for w in app_windows(app, every)})
        if chosen.target.lower().endswith(".exe"):
            exe = stem(chosen.target)
            found.update({w.handle: w for w in every if stem(w.process) == exe})
        return [w for w in found.values() if not self.own.owns(w)]


@dataclass(frozen=True)
class WindowTool(_DesktopTool):
    @property
    def name(self) -> str:
        return "desktop.window"

    def run(self, app: str, inputs: dict[str, str]) -> ToolResult:
        action = inputs.get("action", "").strip().lower().replace("-", "_")
        action = {"minimize": "minimise", "maximize": "maximise"}.get(action, action)
        if action not in ACTIONS:
            return _fail(f"action must be one of {'|'.join(ACTIONS)}", "inputs")
        mine = self.windows_of(app)
        if isinstance(mine, ToolResult):
            return mine
        monitors = self.desktop.monitors()
        target = self._target(action, mine[0], monitors, inputs.get("monitor", ""))
        if isinstance(target, ToolResult):
            return target
        acted = mine if action in ("minimise", "close") else mine[:1]
        for window in acted:
            self.desktop.act(window, action, target)
        wait = CLOSE_WAIT_S if action == "close" else ACT_WAIT_S

        def all_landed() -> bool:
            return all(verified(action, self.now(w), monitors, target) for w in acted)

        if self.poll(all_landed, wait):
            return ToolResult(
                ok=True,
                outputs={"status": DONE, "action": action, "windows": str(len(acted))},
                landed=(f"{action} {app}: read back from the system",),
            )
        if action == "close":
            for window in acted:
                if self.now(window) is not None and (prompt := self.desktop.save_prompt(window)):
                    return ToolResult(
                        ok=True,
                        outputs={
                            "status": SAVE_PROMPT,
                            "prompt": prompt,
                            "note": f"{app} is asking to save its work; I stopped there. "
                            "He decides whether to save; I never press Don't save.",
                        },
                    )
        return ToolResult(
            ok=True,
            outputs={
                "status": UNVERIFIED,
                "action": action,
                "note": "asked, but the window does not show it yet",
            },
        )

    def _target(
        self, action: str, window: Window, monitors: list[Monitor], wanted: str
    ) -> Monitor | ToolResult | None:
        if action in ("snap_left", "snap_right"):
            index = monitor_of(window, monitors)
            return monitors[index] if index >= 0 else (monitors[0] if monitors else None)
        if action != "move_monitor":
            return None
        if len(monitors) < 2:  # noqa: PLR2004 - moving needs a second screen
            return _fail("there is only one monitor", "one_monitor")
        digits = re.sub(r"\D", "", wanted)
        if digits:
            number = int(digits)
            if not 1 <= number <= len(monitors):
                return _fail(f"there are {len(monitors)} monitors; monitor is 1 to "
                             f"{len(monitors)}", "inputs")  # fmt: skip
            return monitors[number - 1]
        current = monitor_of(window, monitors)
        return monitors[(current + 1) % len(monitors)]


@dataclass(frozen=True)
class TypeTool(_DesktopTool):
    @property
    def name(self) -> str:
        return "desktop.type"

    def run(self, app: str, inputs: dict[str, str]) -> ToolResult:
        text = inputs.get("text", "")
        if not text:
            return _fail("no text given", "inputs")
        mine = self.windows_of(app)
        if isinstance(mine, ToolResult):
            return mine
        window = mine[0]
        if (refused := self.off_limits(app, window)) is not None:
            return refused
        self.desktop.act(window, "focus")
        if not self.poll(lambda: bool((now := self.now(window)) and now.focused), ACT_WAIT_S):
            return _fail(f"could not bring {app} to the front, so nothing was typed", "focus")
        self.desktop.type_text(window, text)
        shown = summarised(text)
        try:
            seen = self.poll(
                lambda: norm(text) in norm(self.desktop.read(window, READ_LIMIT * 4)), ACT_WAIT_S
            )
        except DesktopUnavailable as missing:
            return ToolResult(
                ok=True,
                outputs={"status": UNVERIFIED, "typed": shown, "note": str(missing)},
            )
        if seen:
            return ToolResult(
                ok=True,
                outputs={"status": DONE, "typed": shown, "chars": str(len(text))},
                landed=(f"typed {len(text)} chars into {app}; read back in the window",),
            )
        return ToolResult(
            ok=True,
            outputs={
                "status": UNVERIFIED,
                "typed": shown,
                "note": "typed, but the text was not found when the window was read back",
            },
        )


@dataclass(frozen=True)
class ClickTool(_DesktopTool):
    @property
    def name(self) -> str:
        return "desktop.click"

    def run(self, app: str, inputs: dict[str, str]) -> ToolResult:
        control = inputs.get("control", "").strip()
        if not control:
            return _fail("no control given", "inputs")
        mine = self.windows_of(app)
        if isinstance(mine, ToolResult):
            return mine
        window = mine[0]
        if (refused := self.off_limits(app, window)) is not None:
            return refused
        before = self._look(window)
        try:
            clicked = self.desktop.click(window, control)
        except ControlNotFound as missing:
            visible = ", ".join(missing.visible[:40]) or "(none readable)"
            return _fail(
                f"no control named {control!r} in {app}; visible: {visible}",
                "not_found",
                visible=visible,
            )
        if self.poll(lambda: self._look(window) != before, ACT_WAIT_S):
            return ToolResult(
                ok=True,
                outputs={"status": DONE, "clicked": clicked},
                landed=(f"clicked {clicked} in {app}; the window changed",),
            )
        return ToolResult(
            ok=True,
            outputs={
                "status": UNVERIFIED,
                "clicked": clicked,
                "note": "clicked, but nothing visible changed in the window",
            },
        )

    def _look(self, window: Window) -> tuple[str, ...]:
        """What a click could change: the app's windows and titles, and the text when readable."""
        theirs = tuple(sorted(f"{w.handle}:{w.title}" for w in self.desktop.windows()
                              if w.pid == window.pid))  # fmt: skip
        try:
            text = self.desktop.read(window, READ_LIMIT)
        except (DesktopUnavailable, OSError, RuntimeError):
            text = ""
        return (*theirs, text)


@dataclass(frozen=True)
class ReadTool(_DesktopTool):
    @property
    def name(self) -> str:
        return "desktop.read"

    def run(self, app: str, inputs: dict[str, str]) -> ToolResult:
        mine = self.windows_of(app)
        if isinstance(mine, ToolResult):
            return mine
        window = mine[0]
        text = self.desktop.read(window, READ_LIMIT)
        return ToolResult(
            ok=True, outputs={"window": window.title, "text": text or "(no readable text)"}
        )


def desktop_tools(
    desktop: Desktop,
    own: OwnWindows,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> list[Tool]:
    kinds = (AppsTool, OpenTool, WindowTool, TypeTool, ClickTool, ReadTool)
    return [kind(desktop, own, sleep, clock) for kind in kinds]
