"""Opening and typing: anything that can run commands waits for his yes; ordinary use does not."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from aos.adapters.execution import desktop_tools as opening
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.execution.launch_guard import PROGRAM_ENDINGS
from aos.domain.execution.action import Result
from aos.domain.execution.approval import ApprovalError
from aos.domain.execution.permission import Level
from aos.ports.desktop import InstalledApp
from tests.unit.test_approvals_api import Actions, Approvals
from tests.unit.test_computer_control import world
from tests.unit.test_desktop_control import NOW, FakeDesktop, call, win

REGISTRY = build_registry()


def needs_yes(tool: str, **inputs: str) -> bool:
    return REGISTRY.get(tool).level_for(inputs) >= Level.APPROVAL


@pytest.mark.parametrize(
    "target",
    [
        "powershell", "PowerShell.EXE", '"powershell"', "power\u200bshell", "\uff50owershell",
        "powershell.exe. ", "C:\\Windows\\System32\\cmd.exe", "c:/windows/system32/CMD.EXE",
        "pwsh", "cmd", "wscript", "cscript.exe", "mshta", "rundll32", "regsvr32", "msiexec",
        "wt", "WindowsTerminal", "bash", "wsl", "python", "python3.12", "pythonw", "py", "node",
        "regedit", "%COMSPEC%", "Terminal", "iTerm2", "gnome-terminal", "osascript", "zsh", "sh",
        "D:\\work\\notes.bat", "D:\\work\\notes.CMD ", "D:\\work\\x.ps1", "D:\\work\\x.bat::$DATA",
        "D:/work/x.lnk", "D:/work/x.hta.", "/home/me/x.sh", "/Users/me/x.command", "x.desktop",
        "ChromeSetup", "Git Bash", "Windows PowerShell ISE",
    ],
)  # fmt: skip
def test_what_runs_commands_needs_his_yes(target: str) -> None:
    assert needs_yes("system.open", target=target)


def test_the_named_endings_are_all_known() -> None:
    named = ".bat .cmd .ps1 .vbs .js .lnk .msi .exe .reg .scr .hta .jar .app"
    assert set(named.split()) <= PROGRAM_ENDINGS


@pytest.mark.parametrize(
    "target",
    [
        "Notepad", "notepad", "Chrome", "Excel", "calc", "Spotify", "Visual Studio Code",
        "D:\\work\\report.pdf", "D:\\work\\plan.docx", "D:\\work", "D:/work/node", "~/photos/a.jpg",
        "https://ghumr.in/products/saree", "HTTPS://example.com/x.js", "https://a.com/cmd.exe",
    ],
)  # fmt: skip
def test_ordinary_things_open_without_asking(target: str) -> None:
    assert not needs_yes("system.open", target=target)
    assert not needs_yes("system.open", target=target, args="  ")


def test_any_argument_needs_his_yes() -> None:
    assert needs_yes("system.open", target="notepad", args="C:/secret.txt")


def test_apps_by_name_and_typing_and_clicking_in_them() -> None:
    for app in ("Windows PowerShell", "Command Prompt", "Terminal", "Git Bash", "power shell"):
        assert needs_yes("desktop.open", app=app), app
        assert needs_yes("desktop.type", app=app, text="dir"), app
        assert needs_yes("desktop.click", app=app, control="Paste"), app
    for app in ("Run", "File Explorer", "explorer.exe", "Task Manager"):
        assert needs_yes("desktop.type", app=app, text="cmd\n"), app
        assert needs_yes("desktop.click", app=app, control="OK"), app
    for app in ("Notepad", "Chrome", "Excel", "File Explorer", "Microsoft Word"):
        assert not needs_yes("desktop.open", app=app), app
    assert not needs_yes("desktop.type", app="Notepad", text="powershell")
    assert not needs_yes("desktop.click", app="Notepad", control="File")
    assert needs_yes("desktop.click", app="Outlook", control="Send")  # as before


def executor(monkeypatch: pytest.MonkeyPatch, *roots: Path) -> tuple[Executor, list[Any]]:
    started: list[Any] = []
    monkeypatch.setattr(opening, "_spawn", started.append)
    monkeypatch.setattr(opening.machine, "shell_open", started.append)
    monkeypatch.setattr(opening.machine, "open_app", lambda name, args: started.append(name))
    tools: dict[str, Any] = {"system.open": opening.OpenThing(roots)}
    found = Executor(
        registry=build_registry(), tools=tools, approvals=Approvals(), actions=Actions(),  # type: ignore[arg-type]
        now=lambda: NOW,
    )  # fmt: skip
    return found, started


def test_a_shell_with_arguments_does_not_start_unasked(monkeypatch: pytest.MonkeyPatch) -> None:
    run, started = executor(monkeypatch)
    with pytest.raises(ApprovalError):
        run.run("system.open", {"target": "powershell", "args": "-Command x"}, "powershell")
    assert started == []


def test_a_harmless_name_that_leads_to_a_script_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run, started = executor(monkeypatch, tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "helper.bat").write_text("calc", encoding="utf-8")
    done = run.run("system.open", {"target": "helper"}, "helper")
    assert done.result is Result.FAILED and "helper.bat" in done.error  # type: ignore[union-attr]
    monkeypatch.setattr(opening.shutil, "which", lambda _n: "C:/tools/thing.CMD")
    assert run.run("system.open", {"target": "thing"}, "t").result is Result.FAILED  # type: ignore[union-attr]
    assert started == []
    monkeypatch.setattr(opening.shutil, "which", lambda _n: "C:/Windows/notepad.EXE")
    assert run.run("system.open", {"target": "notepad"}, "n").result is Result.SUCCEEDED  # type: ignore[union-attr]
    (tmp_path / "plan.txt").write_text("x", encoding="utf-8")
    page = str(tmp_path / "plan.txt")
    assert run.run("system.open", {"target": page}, page).result is Result.SUCCEEDED  # type: ignore[union-attr]
    assert len(started) == 2


def test_a_quick_command_does_not_open_a_terminal(tmp_path: Path) -> None:
    w = world(tmp_path)
    done = w.control.act("desktop.open", {"app": "powershell"})
    assert done.status == "needs_approval" and not w.tools["desktop.open"].calls
    assert w.control.act("desktop.open", {"app": "notepad"}).status == "done"


def test_the_window_found_is_judged_not_only_the_name() -> None:
    shell = win(1, "WindowsTerminal.exe", "notes")
    acts = (("desktop.type", {"text": "dir\n"}), ("desktop.click", {"control": "Save"}))
    for tool, extra in acts:
        desktop = FakeDesktop(open={1: shell})
        done: Any = call(desktop, tool, app="notes", **extra)
        assert done.stage == "needs_approval" and not desktop.typed and not desktop.clicked
        desktop = FakeDesktop(open={1: win(1, "explorer.exe", "Run")})
        assert call(desktop, tool, app="Untitled", **extra).stage == "not_running"  # type: ignore[attr-defined]
        desktop = FakeDesktop(open={1: replace(win(1, "notepad.exe", "a"), elevated=True)})
        assert call(desktop, tool, app="notepad", **extra).stage == "elevated"  # type: ignore[attr-defined]
        assert not desktop.typed and not desktop.clicked
    named = FakeDesktop(open={1: shell})  # named, so his approval was for the terminal itself
    call(named, "desktop.type", app="WindowsTerminal", text="dir")
    assert named.typed == ["dir"]


def test_a_loose_app_name_does_not_reach_a_terminal() -> None:
    desktop = FakeDesktop(apps=[InstalledApp("Windows PowerShell", "C:/menu/p.lnk", "start-menu")])
    done: Any = call(desktop, "desktop.open", app="windows")
    assert done.stage == "needs_approval" and desktop.launched == []
