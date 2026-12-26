"""Install and uninstall per OS, written into a temporary home (no real system changes)."""

from __future__ import annotations

import os
import plistlib
from pathlib import Path

import pytest
from PIL import Image

from aos.desktop.autostart import (
    Launch,
    install,
    paths_of,
    places_for,
    remove_legacy,
    slug,
    uninstall,
)
from aos.platforms.windows.app_install import BROWSER_OPENER

NAME = "Marvis"


@pytest.fixture
def launch(tmp_path: Path) -> Launch:
    icon = tmp_path / "app-512.png"
    Image.new("RGBA", (512, 512), (0, 212, 255, 255)).save(icon)
    root = tmp_path / "repo"
    root.mkdir()
    return Launch(root / ".venv" / "bin" / "python", root, NAME, icon)


class Recorder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str]) -> None:
        self.calls.append(command)


def test_names_come_from_the_configured_name(launch: Launch) -> None:
    assert slug("Mr. Marvis 2") == "mr-marvis-2"
    assert launch.title == "Marvis"
    assert launch.slug == "marvis"


def test_windows_install_makes_startup_desktop_and_start_menu_shortcuts(
    tmp_path: Path, launch: Launch
) -> None:
    home = tmp_path / "home"
    places = places_for("win32", home, {"APPDATA": str(home / "Roaming")}, home / "OneDrive")
    run = Recorder()
    written = install("win32", launch, places, run)
    startup = home / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    assert startup / "Marvis.lnk" in written
    assert home / "OneDrive" / "Marvis.lnk" in written
    assert startup.parent / "Marvis.lnk" in written  # the Start menu
    ico = places.icons / "marvis.ico"
    assert ico.is_file()
    assert Image.open(ico).format == "ICO"
    assert len(run.calls) == 1
    script = run.calls[0][-1]
    assert run.calls[0][0] == "powershell"
    assert str(startup / "Marvis.lnk") in script
    assert "-m aos.desktop" in script
    assert f"{ico},0" in script


def test_windows_autostart_only_skips_the_icon(tmp_path: Path, launch: Launch) -> None:
    places = places_for("win32", tmp_path, {}, None)
    run = Recorder()
    written = install("win32", launch, places, run, autostart_only=True)
    assert [p.name for p in written] == ["Marvis.lnk"]
    assert "Desktop" not in run.calls[0][-1]
    assert "IconLocation" not in run.calls[0][-1]


def test_windows_uninstall_removes_what_is_there(tmp_path: Path, launch: Launch) -> None:
    places = places_for("win32", tmp_path, {}, None)
    for path in paths_of("win32", launch, places, autostart_only=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("stub")  # stands in for what PowerShell would write
    removed = uninstall("win32", launch, places)
    assert len(removed) == 4
    assert not any(p.exists() for p in removed)


def test_linux_install_writes_autostart_desktop_and_menu(tmp_path: Path, launch: Launch) -> None:
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    (home / ".config" / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Schreibtisch"\n')
    places = places_for("linux", home, {}, None)
    run = Recorder()
    written = install("linux", launch, places, run)
    autostart = home / ".config" / "autostart" / "marvis.desktop"
    desktop = home / "Schreibtisch" / "marvis.desktop"
    menu = home / ".local" / "share" / "applications" / "marvis.desktop"
    assert set(written) == {autostart, desktop, menu}
    entry = autostart.read_text()
    assert "Name=Marvis" in entry
    assert f'Exec="{launch.python}" -m aos.desktop' in entry
    assert "X-GNOME-Autostart-enabled=true" in entry
    assert "X-GNOME-Autostart" not in menu.read_text()
    assert f"Icon={launch.icon_png}" in desktop.read_text()
    if os.name != "nt":
        assert os.access(desktop, os.X_OK)
    assert run.calls == [["gio", "set", str(desktop), "metadata::trusted", "true"]]
    assert set(uninstall("linux", launch, places)) == {autostart, desktop, menu}
    assert not desktop.exists()


def test_mac_install_writes_a_launch_agent_and_an_app(tmp_path: Path, launch: Launch) -> None:
    home = tmp_path / "home"
    places = places_for("darwin", home, {}, None)
    written = install("darwin", launch, places, Recorder())
    agent = home / "Library" / "LaunchAgents" / "local.aos.marvis.plist"
    app = home / "Desktop" / "Marvis.app"
    menu = home / "Applications" / "Marvis.app"
    assert written == [agent, app, menu]
    assert (menu / "Contents" / "MacOS" / "launcher").is_file()
    loaded = plistlib.loads(agent.read_bytes())
    assert loaded["RunAtLoad"] is True
    assert loaded["ProgramArguments"] == [str(launch.python), "-m", "aos.desktop"]
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "launcher"
    launcher = (app / "Contents" / "MacOS" / "launcher").read_text()
    assert launcher.startswith("#!/bin/sh")
    assert set(uninstall("darwin", launch, places)) == {agent, app, menu}
    assert not app.exists()


def test_mac_autostart_only(tmp_path: Path, launch: Launch) -> None:
    places = places_for("darwin", tmp_path, {}, None)
    written = install("darwin", launch, places, autostart_only=True)
    assert [p.suffix for p in written] == [".plist"]
    assert uninstall("darwin", launch, places, autostart_only=True) == written


@pytest.mark.parametrize("system", ["win32", "linux", "darwin"])
def test_an_install_cleans_up_the_old_voice_app(
    tmp_path: Path, launch: Launch, system: str
) -> None:
    places = places_for(system, tmp_path, {}, None)
    old = paths_of(
        system,
        Launch(launch.python, launch.root, NAME, launch.icon_png, "Voice"),
        places,
        autostart_only=False,
    )
    for path in old:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("stub")
    assert old[0].name.startswith(("Marvis Voice", "marvis-voice", "local.aos.marvis-voice"))
    removed = remove_legacy(system, launch, places)
    assert set(old) <= set(removed)
    assert not any(p.exists() for p in old)


def test_an_install_removes_the_browser_window_opener(tmp_path: Path, launch: Launch) -> None:
    places = places_for("win32", tmp_path, {}, None)
    opener = places.startup / BROWSER_OPENER
    opener.parent.mkdir(parents=True)
    opener.write_text("stub")
    assert opener in remove_legacy("win32", launch, places)
    assert not opener.exists()


def test_the_keeper_restarts_the_service_until_a_quit_or_another_copy(tmp_path: Path) -> None:
    from aos.platforms.windows.startup import keeper_script

    root = tmp_path / "repo"
    python = root / ".venv" / "Scripts" / "python.exe"
    script = keeper_script(python, root)
    lines = script.split("\r\n")
    assert f'shell.Run("""{python}"" ""{root / "run.py"}"" --env live", 0, True)' in script
    flag = root / "data" / "live" / "state" / "quit-requested"
    assert f'flag = "{flag}"' in lines
    loop = lines[lines.index("Do") : lines.index("Loop") + 1]
    assert "  If files.FileExists(flag) Or code = 2 Then Exit Do" in loop
    assert "  WScript.Sleep 30000" in loop
    assert "  If files.FileExists(flag) Then Exit Do" in loop
    # at login: a flag from before this boot is cleared, one from this session keeps it off
    assert "  If files.GetFile(flag).DateLastModified < BootTime() Then" in lines
    assert lines.index("    WScript.Quit") < lines.index("Do")
    assert "LastBootUpTime" in script


def test_install_autostart_writes_the_keeper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aos.platforms.windows import startup

    monkeypatch.setattr(startup, "folder", lambda: tmp_path / "Startup")
    assert startup.installed() is None
    written_to = startup.install(tmp_path / "python.exe", tmp_path)
    assert startup.installed() == written_to
    written = (tmp_path / "Startup" / "PersonalAgentOS.vbs").read_bytes()
    assert b"quit-requested" in written and b"\r\nLoop\r\n" in written
    assert startup.remove() is True and startup.installed() is None
