"""desktop.* tools: apps and windows by name, typing and clicking, with read-back and approvals.

No real window is opened, moved or typed into: the tools run over a fake desktop, and the
Windows adapter's logic runs with its low-level Win32 calls replaced.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import pytest

from aos.app.execution.catalogue import build_registry
from aos.app.execution.desktop_match import (
    OwnWindows,
    app_windows,
    is_risky_click,
    match_apps,
    summarised,
    verified,
)
from aos.app.execution.desktop_tools import (
    AMBIGUOUS,
    DONE,
    SAVE_PROMPT,
    UNVERIFIED,
    desktop_tools,
)
from aos.app.execution.executor import Executor, Pending
from aos.domain.execution.action import Result
from aos.domain.execution.permission import Level
from aos.domain.team.members import roster
from aos.platforms.windows.desktop import SW_MINIMIZE, WM_CLOSE, WindowsDesktop
from aos.platforms.windows.win32_parts import KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, VK_RETURN, _keys
from aos.ports.desktop import (
    MAXIMISED,
    MINIMISED,
    NORMAL,
    ControlNotFound,
    DesktopUnavailable,
    InstalledApp,
    Monitor,
    Window,
)
from tests.unit.test_approvals_api import Approvals
from tests.unit.test_exact_publish_approval import Log

NOW = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
ME = "Helper"
LEFT = Monitor(0, 0, 1920, 1040)
RIGHT = Monitor(1920, 0, 3840, 1040)

NOTEPAD = InstalledApp("Notepad", r"C:\menu\Notepad.lnk", "start-menu")
APPS = [
    NOTEPAD,
    InstalledApp("Notepad++", r"C:\menu\Notepad++.lnk", "start-menu"),
    InstalledApp("Excel", r"C:\menu\Excel.lnk", "start-menu"),
    InstalledApp("Visual Studio Code", r"C:\menu\VS Code.lnk", "start-menu"),
    InstalledApp("Claude Code", r"C:\menu\Claude Code.lnk", "start-menu"),
    InstalledApp("code", r"C:\VSCode\Code.exe", "app-paths"),
    InstalledApp("Spotify", r"C:\menu\Spotify.lnk", "start-menu"),
]


def win(handle: int, process: str, title: str, **extra: object) -> Window:
    base = Window(handle, title, 100 + handle, process, NORMAL, (100, 100, 900, 700))
    return replace(base, **extra)  # type: ignore[arg-type]


@dataclass
class FakeDesktop:
    """Behaves like a well-mannered OS unless told otherwise."""

    apps: list[InstalledApp] = field(default_factory=lambda: list(APPS))
    open: dict[int, Window] = field(default_factory=dict)
    screens: list[Monitor] = field(default_factory=lambda: [LEFT])
    pids: set[int] = field(default_factory=lambda: {1, 2})
    launched: list[str] = field(default_factory=list)
    acts: list[tuple[int, str]] = field(default_factory=list)
    typed: list[str] = field(default_factory=list)
    clicked: list[str] = field(default_factory=list)
    text: str = ""
    controls: tuple[str, ...] = ("File", "Edit", "Save")
    obeys: bool = True
    prompt: str | None = None
    can_read: bool = True
    launch_window: Window | None = None

    def installed(self, query: str) -> list[InstalledApp]:
        return self.apps

    def launch(self, app: InstalledApp) -> None:
        self.launched.append(app.name)
        if self.launch_window is not None:
            self.open[self.launch_window.handle] = self.launch_window
            self.pids.add(self.launch_window.pid)

    def windows(self) -> list[Window]:
        return list(self.open.values())

    def processes(self) -> set[int]:
        return set(self.pids)

    def monitors(self) -> list[Monitor]:
        return self.screens

    def act(self, window: Window, action: str, target: Monitor | None = None) -> None:
        self.acts.append((window.handle, action))
        if not self.obeys:
            return
        if action == "close":
            if self.prompt is None:
                self.open.pop(window.handle)
            return
        now = self.open[window.handle]
        if action == "minimise":
            now = replace(now, state=MINIMISED)
        elif action == "maximise":
            now = replace(now, state=MAXIMISED)
        elif action == "restore":
            now = replace(now, state=NORMAL)
        elif action == "focus":
            self.open = {h: replace(w, focused=False) for h, w in self.open.items()}
            now = replace(now, focused=True, state=NORMAL)
        elif action.startswith("snap_") and target is not None:
            half = target.width // 2
            left = target.left if action == "snap_left" else target.right - half
            now = replace(now, state=NORMAL, rect=(left, target.top, left + half, target.bottom))
        elif action == "move_monitor" and target is not None:
            now = replace(now, rect=(target.left + 10, 10, target.left + 810, 610))
        self.open[window.handle] = now

    def save_prompt(self, window: Window) -> str | None:
        return self.prompt

    def type_text(self, window: Window, text: str) -> None:
        self.typed.append(text)
        if self.obeys:
            self.text += text

    def click(self, window: Window, control: str) -> str:
        for name in self.controls:
            if name.casefold() == control.casefold():
                self.clicked.append(name)
                self.text += f"[{name} clicked]"
                return name
        raise ControlNotFound(control, self.controls)

    def read(self, window: Window, limit: int) -> str:
        if not self.can_read:
            msg = "needs pywinauto"
            raise DesktopUnavailable(msg)
        return self.text[:limit]


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


def tools(desktop: FakeDesktop, own_pids: frozenset[int] = frozenset()) -> dict[str, object]:
    clock = Clock()
    own = OwnWindows(ME, own_pids)
    return {t.name: t for t in desktop_tools(desktop, own, clock.sleep, clock)}


def call(desktop: FakeDesktop, name: str, **inputs: str) -> object:
    return tools(desktop)[name].invoke(inputs)  # type: ignore[attr-defined]


# --- pure logic ---------------------------------------------------------------


def test_an_exact_name_wins_and_several_word_matches_are_ambiguous() -> None:
    assert match_apps("notepad", APPS) == [NOTEPAD]
    assert [a.name for a in match_apps("excel", APPS)] == ["Excel"]
    names = [a.name for a in match_apps("Code", APPS)]
    assert len(names) > 1 and "Visual Studio Code" in names and "Claude Code" in names
    assert match_apps("photoshop", APPS) == []


def test_a_lone_app_paths_name_still_opens() -> None:
    only = [InstalledApp("winword", r"C:\Office\WINWORD.EXE", "app-paths")]
    assert match_apps("winword", only) == only


def test_windows_are_found_by_process_then_title() -> None:
    every = [
        win(1, "chrome.exe", "Inbox - Google Chrome"),
        win(2, "notepad.exe", "Untitled - Notepad"),
        win(3, "Code.exe", "spec.md - Visual Studio Code"),
        win(4, "EXCEL.EXE", "Book1 - Excel"),
    ]
    assert [w.handle for w in app_windows("Chrome", every)] == [1]
    assert [w.handle for w in app_windows("google chrome", every)] == [1]
    assert [w.handle for w in app_windows("VS Code", every)] == [3]
    assert [w.handle for w in app_windows("excel", every)] == [4]
    assert app_windows("spotify", every) == []


def test_risky_clicks_are_named_by_what_they_do() -> None:
    for control in ("Send", "Pay now", "Buy", "Purchase", "Delete", "Remove", "Submit",
                    "Confirm", "Place order"):  # fmt: skip
        assert is_risky_click({"control": control}), control
    for control in ("Save", "File", "Sender settings", "OK", "Payment history"):
        assert not is_risky_click({"control": control}), control


def test_typed_text_is_summarised_past_80_chars() -> None:
    assert summarised("hello") == "hello"
    long = "x" * 200
    shown = summarised(long)
    assert len(shown) < 100 and "200 chars" in shown and long not in shown


def test_read_back_verdicts() -> None:
    w = win(1, "notepad.exe", "n")
    assert verified("minimise", replace(w, state=MINIMISED), [LEFT], None)
    assert not verified("minimise", w, [LEFT], None)
    assert verified("close", None, [LEFT], None)
    assert not verified("close", w, [LEFT], None)
    assert not verified("maximise", None, [LEFT], None)
    snapped = replace(w, rect=(0, 0, 960, 1040))
    assert verified("snap_left", snapped, [LEFT], LEFT)
    assert not verified("snap_right", snapped, [LEFT], LEFT)
    moved = replace(w, rect=(2000, 10, 2800, 600))
    assert verified("move_monitor", moved, [LEFT, RIGHT], RIGHT)
    assert not verified("move_monitor", w, [LEFT, RIGHT], RIGHT)


# --- the tools over a fake desktop -------------------------------------------------


def test_open_reads_back_the_new_window() -> None:
    desktop = FakeDesktop(launch_window=win(9, "notepad.exe", "Untitled - Notepad"))
    result = call(desktop, "desktop.open", app="Notepad")
    assert result.ok and result.outputs["status"] == DONE  # type: ignore[attr-defined]
    assert desktop.launched == ["Notepad"]


def test_open_without_a_window_is_unverified_not_done() -> None:
    desktop = FakeDesktop()
    result = call(desktop, "desktop.open", app="Excel")
    assert result.outputs["status"] == UNVERIFIED and not result.landed  # type: ignore[attr-defined]


def test_open_ambiguous_lists_and_launches_nothing() -> None:
    desktop = FakeDesktop()
    result = call(desktop, "desktop.open", app="Code")
    assert result.outputs["status"] == AMBIGUOUS  # type: ignore[attr-defined]
    assert "Claude Code" in result.outputs["matches"] and desktop.launched == []  # type: ignore[attr-defined]


def test_open_unknown_lists_close_matches() -> None:
    result = call(FakeDesktop(), "desktop.open", app="Notpad")
    assert not result.ok and result.stage == "not_found"  # type: ignore[attr-defined]
    assert "Notepad" in result.error  # type: ignore[attr-defined]


def test_minimise_acts_on_every_window_and_reads_back() -> None:
    desktop = FakeDesktop(
        open={1: win(1, "chrome.exe", "a - Google Chrome"), 2: win(2, "chrome.exe", "b")}
    )
    result = call(desktop, "desktop.window", app="Chrome", action="minimize")
    assert result.outputs["status"] == DONE and result.outputs["windows"] == "2"  # type: ignore[attr-defined]
    assert all(w.state == MINIMISED for w in desktop.open.values())


def test_a_window_that_ignores_the_action_is_unverified() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")}, obeys=False)
    result = call(desktop, "desktop.window", app="notepad", action="maximise")
    assert result.ok and result.outputs["status"] == UNVERIFIED and not result.landed  # type: ignore[attr-defined]


def test_not_running_says_so() -> None:
    result = call(FakeDesktop(), "desktop.window", app="Chrome", action="minimise")
    assert not result.ok and result.stage == "not_running"  # type: ignore[attr-defined]


def test_snap_left_and_move_to_the_second_monitor() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")}, screens=[LEFT, RIGHT])
    snap = call(desktop, "desktop.window", app="Notepad", action="snap_left")
    assert snap.outputs["status"] == DONE  # type: ignore[attr-defined]
    move = call(desktop, "desktop.window", app="Notepad", action="move_monitor", monitor="2")
    assert move.outputs["status"] == DONE  # type: ignore[attr-defined]


def test_moving_with_one_monitor_says_so() -> None:
    desktop = FakeDesktop(open={1: win(1, "spotify.exe", "Spotify")})
    result = call(desktop, "desktop.window", app="Spotify", action="move_monitor")
    assert not result.ok and result.stage == "one_monitor" and desktop.acts == []  # type: ignore[attr-defined]


def test_close_reads_back_closed() -> None:
    desktop = FakeDesktop(open={1: win(1, "spotify.exe", "Spotify")})
    result = call(desktop, "desktop.window", app="Spotify", action="close")
    assert result.outputs["status"] == DONE and desktop.open == {}  # type: ignore[attr-defined]


def test_close_with_a_save_prompt_reports_and_stops() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "*notes - Notepad")}, prompt="Notepad")
    result = call(desktop, "desktop.window", app="Notepad", action="close")
    assert result.outputs["status"] == SAVE_PROMPT  # type: ignore[attr-defined]
    assert desktop.acts == [(1, "close")]  # nothing pressed after the prompt
    assert 1 in desktop.open


def test_own_window_is_refused_by_name_title_and_process() -> None:
    mine = FakeDesktop(open={1: win(1, "pythonw.exe", ME)})
    for app in (ME, "yourself"):
        result = call(mine, "desktop.window", app=app, action="minimise")
        assert not result.ok and result.stage == "own_window"  # type: ignore[attr-defined]
    assert call(mine, "desktop.window", app="pythonw", action="minimise").stage == "own_window"  # type: ignore[attr-defined]
    proc = FakeDesktop(open={5: win(5, "notepad.exe", "n")})
    blocked = tools(proc, own_pids=frozenset({105}))["desktop.window"]
    result = blocked.invoke({"app": "notepad", "action": "close"})  # type: ignore[attr-defined]
    assert result.stage == "own_window" and proc.acts == []
    assert mine.acts == []


def test_a_document_named_after_the_assistant_is_not_its_window() -> None:
    own = OwnWindows(ME)
    assert not own.owns(win(1, "Code.exe", f"{ME} capabilities, notes - Visual Studio Code"))
    assert own.owns(win(2, "chrome.exe", f"{ME} - Google Chrome"))


def test_type_focuses_types_and_reads_back() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "Untitled - Notepad")})
    result = call(desktop, "desktop.type", app="Notepad", text="hello")
    assert result.outputs["status"] == DONE and desktop.typed == ["hello"]  # type: ignore[attr-defined]
    assert desktop.acts[0] == (1, "focus")


def test_type_never_types_when_the_window_cannot_be_brought_forward() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")}, obeys=False)
    result = call(desktop, "desktop.type", app="Notepad", text="hello")
    assert not result.ok and result.stage == "focus" and desktop.typed == []  # type: ignore[attr-defined]


def test_type_without_a_reader_is_unverified_and_long_text_is_summarised() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")}, can_read=False)
    long = "word " * 40
    result = call(desktop, "desktop.type", app="Notepad", text=long)
    assert result.outputs["status"] == UNVERIFIED  # type: ignore[attr-defined]
    assert long not in str(result.outputs)  # type: ignore[attr-defined]


def test_click_by_name_and_missing_control_lists_the_visible_ones() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")})
    done = call(desktop, "desktop.click", app="Notepad", control="save")
    assert done.outputs["status"] == DONE and desktop.clicked == ["Save"]  # type: ignore[attr-defined]
    missing = call(desktop, "desktop.click", app="Notepad", control="Print")
    assert not missing.ok and "File, Edit, Save" in missing.error  # type: ignore[attr-defined]


def test_read_returns_the_window_text_and_a_missing_library_names_the_install() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")}, text="hello world")
    assert call(desktop, "desktop.read", app="notepad").outputs["text"] == "hello world"  # type: ignore[attr-defined]
    desktop.can_read = False
    result = call(desktop, "desktop.read", app="notepad")
    assert not result.ok and result.stage == "unsupported"  # type: ignore[attr-defined]


# --- levels and approvals ----------------------------------------------------------


def executor_over(desktop: FakeDesktop) -> Executor:
    return Executor(
        registry=build_registry(),
        tools=tools(desktop),  # type: ignore[arg-type]
        approvals=Approvals(),  # type: ignore[arg-type]
        actions=Log(),
        now=lambda: NOW,
    )


def test_levels_are_as_specified() -> None:
    registry = build_registry()
    for name in ("desktop.apps", "desktop.open", "desktop.window", "desktop.read"):
        assert registry.get(name).level is Level.OBSERVE, name
    for name in ("desktop.type", "desktop.click"):
        assert registry.get(name).level is Level.SAFE, name
    click = registry.get("desktop.click")
    assert click.level_for({"app": "Outlook", "control": "Send"}) is Level.APPROVAL
    assert click.level_for({"app": "Notepad", "control": "Save"}) is Level.SAFE
    assert registry.get("system.kill").level is Level.APPROVAL  # untouched


def test_a_risky_click_waits_for_approval_and_clicks_nothing() -> None:
    desktop = FakeDesktop(open={1: win(1, "outlook.exe", "Inbox - Outlook")}, controls=("Send",))
    executor = executor_over(desktop)
    inputs = {"app": "Outlook", "control": "Send"}
    request = executor.request("desktop.click", inputs, target="Outlook")
    assert request.level is Level.APPROVAL
    assert isinstance(executor.run("desktop.click", inputs, "Outlook", approval_id=request.id),
                      Pending)  # fmt: skip
    assert desktop.clicked == []


def test_a_safe_click_runs_and_is_logged() -> None:
    desktop = FakeDesktop(open={1: win(1, "notepad.exe", "n")})
    executor = executor_over(desktop)
    action = executor.run("desktop.click", {"app": "Notepad", "control": "Save"}, "Notepad")
    assert not isinstance(action, Pending) and action.result is Result.SUCCEEDED
    assert action.level is Level.SAFE and desktop.clicked == ["Save"]


def test_the_chief_holds_desktop_and_mona_only_opens_apps() -> None:
    team = {m.key: m for m in roster("Chief")}
    for name in ("desktop.apps", "desktop.open", "desktop.window", "desktop.type",
                 "desktop.click", "desktop.read"):  # fmt: skip
        assert team["chief"].holds(name), name
    assert team["assistant"].holds("desktop.apps") and team["assistant"].holds("desktop.open")
    for name in ("desktop.window", "desktop.type", "desktop.click", "desktop.read"):
        assert not team["assistant"].holds(name), name
    for key in ("engineer", "qa", "manager", "producer"):
        assert not team[key].holds("desktop.open"), key


# --- the Windows adapter, with its Win32 calls replaced -------------------------------


class Win32Stub(WindowsDesktop):
    def __init__(self) -> None:
        super().__init__(start_menus=[])
        self.calls: list[tuple[str, int, int]] = []
        self.front = 11
        self.sent: list[tuple[int, int, int]] = []

    def _hwnds(self) -> list[int]:
        return [11, 12, 13, 14]

    def _visible(self, hwnd: int) -> bool:
        return hwnd != 14

    def _title(self, hwnd: int) -> str:
        return {11: "Untitled - Notepad", 12: "", 13: "Program Manager", 14: "hidden"}[hwnd]

    def _owner(self, hwnd: int) -> int:
        return 0

    def _class(self, hwnd: int) -> str:
        return "Progman" if hwnd == 13 else "Notepad"

    def _tool_window(self, hwnd: int) -> bool:
        return False

    def _cloaked(self, hwnd: int) -> bool:
        return False

    def _pid(self, hwnd: int) -> int:
        return 500 + hwnd

    def _process_name(self, pid: int) -> str:
        return "notepad.exe"

    def _state(self, hwnd: int) -> str:
        return NORMAL

    def _rect(self, hwnd: int) -> tuple[int, int, int, int]:
        return (100, 100, 900, 700)

    def _foreground(self) -> int:
        return self.front

    def _show(self, hwnd: int, command: int) -> None:
        self.calls.append(("show", hwnd, command))

    def _post_close(self, hwnd: int) -> None:
        self.calls.append(("post", hwnd, WM_CLOSE))

    def _place(self, hwnd: int, rect: tuple[int, int, int, int]) -> None:
        self.calls.append(("place", hwnd, rect[0]))
        self.placed = rect

    def _send(self, events: list[tuple[int, int, int]]) -> None:
        self.sent.extend(events)


def test_windows_adapter_lists_only_real_app_windows() -> None:
    stub = Win32Stub()
    found = stub.windows()
    assert [w.handle for w in found] == [11]
    assert found[0].focused and found[0].process == "notepad.exe" and found[0].pid == 511


def test_windows_adapter_actions_map_to_win32() -> None:
    stub = Win32Stub()
    window = stub.windows()[0]
    stub.act(window, "minimise")
    stub.act(window, "close")
    stub.act(window, "snap_right", LEFT)
    assert ("show", 11, SW_MINIMIZE) in stub.calls and ("post", 11, WM_CLOSE) in stub.calls
    assert stub.placed == (960, 0, 1920, 1040)


def test_windows_adapter_types_only_into_the_front_window() -> None:
    stub = Win32Stub()
    window = stub.windows()[0]
    stub.type_text(window, "hi\n")
    assert stub.sent[0] == (0, ord("h"), KEYEVENTF_UNICODE)
    assert stub.sent[-1] == (VK_RETURN, 0, KEYEVENTF_KEYUP)
    stub.front = 99
    with pytest.raises(RuntimeError):
        stub.type_text(window, "more")


def test_keys_cover_characters_outside_the_basic_plane() -> None:
    events = _keys("\U0001f600")
    assert len(events) == 4 and all(flags & KEYEVENTF_UNICODE for _, _, flags in events)


def test_windows_adapter_without_pywinauto_names_the_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib

    real = importlib.import_module

    def missing(name: str, package: str | None = None) -> object:
        if name == "pywinauto":
            raise ImportError(name)
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", missing)
    stub = Win32Stub()
    with pytest.raises(DesktopUnavailable, match="pip install pywinauto"):
        stub.read(stub.windows()[0], 100)
