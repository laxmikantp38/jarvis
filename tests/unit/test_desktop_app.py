"""The desktop app window with a fake pywebview: starting page, retry, nudges, CLI. No GUI."""

from __future__ import annotations

import sys
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from aos.desktop import app as desktop
from aos.desktop.app import WindowSpec, open_window, starting_page, watch
from aos.desktop.instance import SingleInstance


class Events:
    def __init__(self) -> None:
        self.handlers: list[Any] = []

    def __iadd__(self, handler: Any) -> Events:
        self.handlers.append(handler)
        return self


class FakeWindow:
    def __init__(self) -> None:
        self.loaded: list[str] = []
        self.raised = 0
        self.on_top = False
        self.events = SimpleEvents()

    def load_url(self, url: str) -> None:
        self.loaded.append(url)

    def restore(self) -> None:
        self.raised += 1

    def show(self) -> None:
        pass


class SimpleEvents:
    def __init__(self) -> None:
        self.closed = Events()


class FakeWebview:
    def __init__(self) -> None:
        self.window = FakeWindow()
        self.created: dict[str, Any] = {}
        self.started: dict[str, Any] = {}

    def create_window(self, title: str, **options: Any) -> FakeWindow:
        self.created = {"title": title, **options}
        return self.window

    def start(self, func: Any, args: Any, **options: Any) -> None:
        self.started = options
        for handler in self.window.events.closed.handlers:
            handler()  # the window closes at once


def spec(tmp_path: Path) -> WindowSpec:
    return WindowSpec(
        "Marvis", "http://127.0.0.1:8420/", 1600, 960, tmp_path / "icon.png", tmp_path / "webview"
    )


def test_the_starting_page_names_the_app_and_escapes_it() -> None:
    page = starting_page("Mar<vis>")
    assert "Starting Mar&lt;vis&gt;…" in page
    assert "every 2 seconds" in page


def test_a_running_service_opens_straight_in_the_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "service_up", lambda _url: True)
    webview = FakeWebview()
    with SingleInstance(tmp_path / "lock") as instance:
        assert open_window(spec(tmp_path), instance, webview) == 0
    assert webview.created["title"] == "Marvis"
    assert webview.created["url"] == "http://127.0.0.1:8420/"
    assert webview.created["width"] == 1600
    assert webview.started["private_mode"] is False  # the dashboard keeps its settings
    assert (tmp_path / "webview").is_dir()


def test_a_service_not_up_yet_shows_the_starting_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "service_up", lambda _url: False)
    webview = FakeWebview()
    with SingleInstance(tmp_path / "lock") as instance:
        open_window(spec(tmp_path), instance, webview)
    assert webview.created["url"] is None
    assert "Starting Marvis" in webview.created["html"]


def test_the_helper_loads_the_dashboard_once_the_service_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "RETRY_S", 0.0)
    monkeypatch.setattr(desktop, "NUDGE_CHECK_S", 0.01)
    answers = iter([False, False, True])
    window, closed = FakeWindow(), threading.Event()
    tries: list[str] = []

    def probe(url: str) -> bool:
        tries.append(url)
        up = next(answers, True)
        if up:
            threading.Timer(0.05, closed.set).start()
        return up

    with SingleInstance(tmp_path / "lock") as instance:
        watch(window, spec(tmp_path), instance, closed, False, probe=probe)
    assert len(tries) == 3
    assert window.loaded == ["http://127.0.0.1:8420/"]


def test_a_second_launch_brings_the_window_forward(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "NUDGE_CHECK_S", 0.01)
    window, closed = FakeWindow(), threading.Event()
    with SingleInstance(tmp_path / "lock") as instance:
        SingleInstance(tmp_path / "lock").nudge()
        threading.Timer(0.2, closed.set).start()
        watch(window, spec(tmp_path), instance, closed, True)
    assert window.raised == 1
    assert window.loaded == []  # already loaded


def test_without_pywebview_the_window_and_install_say_how(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from aos.desktop import __main__ as cli

    monkeypatch.setattr(desktop, "webview_module", lambda: None)
    monkeypatch.setattr(cli.paths, "project_root", lambda: tmp_path)
    settings = cli.load_settings()
    assert cli.run_app(settings) == 1
    assert cli._install(settings) == 1
    assert "pywebview" in capsys.readouterr().err


def test_a_second_copy_only_nudges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from aos.desktop import __main__ as cli

    monkeypatch.setattr(cli.paths, "project_root", lambda: tmp_path)
    with SingleInstance(tmp_path / "data" / "desktop-app") as running:
        assert cli.run_app(cli.load_settings()) == 0
        assert running.nudged()
    assert "already open" in capsys.readouterr().out


def test_real_pywebview_has_what_the_window_uses() -> None:
    webview = pytest.importorskip("webview")
    assert callable(webview.create_window)
    assert callable(webview.start)


class ClosingWindow(FakeWindow):
    def __init__(self, closed: threading.Event) -> None:
        super().__init__()
        self.closed, self.destroyed = closed, 0

    def destroy(self) -> None:
        self.destroyed += 1
        self.closed.set()


def test_a_quit_closes_the_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop, "NUDGE_CHECK_S", 0.01)
    flag = tmp_path / "quit-requested"
    closed = threading.Event()
    window = ClosingWindow(closed)
    threading.Timer(0.05, lambda: flag.write_text("now", encoding="utf-8")).start()
    with SingleInstance(tmp_path / "lock") as instance:
        watch(window, replace(spec(tmp_path), quit_flag=flag), instance, closed, True)
    assert window.destroyed == 1


def test_the_page_can_close_the_window_through_the_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "service_up", lambda _url: True)
    webview = FakeWebview()
    with SingleInstance(tmp_path / "lock") as instance:
        open_window(spec(tmp_path), instance, webview)
    destroyed: list[bool] = []
    webview.window.destroy = lambda: destroyed.append(True)  # type: ignore[attr-defined]
    webview.created["js_api"].quit()
    assert destroyed == [True]


def test_a_waiting_window_starts_the_service_when_nothing_is_starting_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "ENSURE_S", 0.0)
    monkeypatch.setattr(desktop, "NUDGE_CHECK_S", 0.01)
    window, closed = FakeWindow(), threading.Event()
    asked: list[bool] = []

    def ensure() -> None:
        asked.append(True)
        closed.set()

    with SingleInstance(tmp_path / "lock") as instance:
        watch(
            window, spec(tmp_path), instance, closed, False, probe=lambda _u: False, ensure=ensure
        )
    assert asked == [True]


def test_the_starter_starts_only_what_is_not_running(tmp_path: Path) -> None:
    from aos.desktop import start

    spawned: list[list[str]] = []
    launcher = tmp_path / "PersonalAgentOS.vbs"
    launcher.write_text("' keeper", encoding="utf-8")

    def starter(up: bool, running: bool) -> start.Starter:
        return start.Starter(
            "http://127.0.0.1:8420/",
            tmp_path,
            "live",
            launcher,
            lambda _url: up,
            running=lambda: running,
            spawn=lambda command, **_options: spawned.append(command),
        )

    assert starter(up=True, running=False)() == start.UP
    assert starter(up=False, running=True)() == start.STARTING
    assert spawned == []
    assert starter(up=False, running=False)() == start.STARTED
    if sys.platform == "win32":
        assert spawned == [["wscript.exe", str(launcher)]]  # the keeper, as at login
    elif sys.platform == "darwin":
        assert "launchctl kickstart" in spawned[0][-1]  # so its own app starts it
    else:
        assert spawned == [["/bin/sh", str(launcher)]]
    launcher.unlink()  # not installed: the service alone
    assert starter(up=False, running=False)() == start.STARTED
    assert spawned[-1][-3:] == [str(tmp_path / "run.py"), "--env", "live"]


def test_what_counts_as_the_service_already_running(tmp_path: Path) -> None:
    from aos.desktop.start import clear_quit, is_service

    assert is_service(["wscript.exe", r"C:\Startup\PersonalAgentOS.vbs"])
    assert is_service(["/bin/sh", "/Users/him/.aos/aos-keeper.sh"])
    assert is_service(["python.exe", r"D:\repo\run.py", "--env", "live"])
    assert is_service(["python.exe", "-m", "aos.entrypoints.service"])
    assert not is_service(["pythonw.exe", "-m", "aos.desktop"])
    assert not is_service(["python.exe", r"D:\repo\run.py", "app"])
    flag = tmp_path / "quit-requested"
    assert clear_quit(flag) is False
    flag.write_text("x", encoding="utf-8")
    assert clear_quit(flag) is True and not flag.exists()
