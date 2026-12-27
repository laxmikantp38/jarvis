"""Each operating system's folder offers the same things, and the shared code finds its own."""

from __future__ import annotations

import ast
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

from aos import platforms
from aos.platforms import part, posix

SYSTEMS = ("windows", "mac", "linux")
FOLDER = Path(platforms.__file__).parent
MODULES = (
    "machine", "desktop", "startup", "app_install", "window", "calls", "lock", "shutdown",
    "capabilities",
)  # fmt: skip
OWN = {"desktop"}  # each window adapter has its own helpers; all meet the Desktop port


def _public(path: Path) -> dict[str, list[str]]:
    """The functions a module offers, with their inputs, read without importing it: Windows'
    modules cannot load here."""
    found = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.FunctionDef) and node.col_offset <= 4:
            inputs = [a.arg for a in (*node.args.args, *node.args.kwonlyargs)]
            if not node.name.startswith("_") and "self" not in inputs:
                found[node.name] = inputs
    return found


def _constants(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        names |= {t.id for t in targets if isinstance(t, ast.Name) and t.id.isupper()}
    return names


@pytest.mark.parametrize("module", MODULES)
def test_every_system_has_the_module(module: str) -> None:
    assert all((FOLDER / system / f"{module}.py").is_file() for system in SYSTEMS)


@pytest.mark.parametrize("module", [m for m in MODULES if m not in OWN])
def test_every_system_offers_the_same_functions(module: str) -> None:
    offers = {system: _public(FOLDER / system / f"{module}.py") for system in SYSTEMS}
    common = set.intersection(*(set(o) for o in offers.values()))
    needed = {
        "machine": {"run_script", "notify", "read_clipboard", "write_clipboard", "shell_open",
                    "open_app", "beep", "idle_seconds", "prepare", "ffprobe_folders"},
        "startup": {"installed", "install", "remove", "command", "spawn_options",
                    "local_paths", "boot_help"},
        "app_install": {"places", "real_desktop", "paths", "legacy", "install"},
        "window": {"icon_for", "dress", "zoom", "own_entry", "gui_python", "console_python"},
        "calls": {"library"},
        "lock": {"try_lock", "unlock"},
        "shutdown": {"watch"},
        "capabilities": {"capabilities"},
    }[module]  # fmt: skip
    assert needed <= common
    for name in needed:
        assert len({tuple(offers[s][name]) for s in SYSTEMS}) == 1, name


def test_every_machine_has_the_same_facts() -> None:
    wanted = {
        "COMPUTER", "SYSTEM", "SCRIPT_LANGUAGE", "POWER", "FIRE_AND_FORGET", "UNKILLABLE",
        "DETACHED", "FONT_DIRS", "FONT_NAMES", "TAILSCALE", "SHUTDOWN_DELAY_SECONDS",
    }  # fmt: skip
    for system in SYSTEMS:
        assert wanted <= _constants(FOLDER / system / "machine.py"), system


def test_the_system_picks_the_folder() -> None:
    assert [platforms.os_name(s) for s in ("win32", "darwin", "linux")] == list(SYSTEMS)
    power = part("machine").POWER
    assert set(power) == {"lock", "sleep", "restart", "shutdown", "cancel"}


def test_this_computer_runs_a_script_and_reports_a_failure(tmp_path: Path) -> None:
    machine = part("machine")
    ran = machine.run_script("echo hello", timeout=60, cwd=tmp_path)
    assert ran.ok and ran.outputs["stdout"].strip() == "hello"
    assert not machine.run_script("exit 3", timeout=60).ok


def test_the_example_config_gets_this_computers_folders() -> None:
    text = 'roots = ["D:/projects", "C:/Users/him/Desktop"]\nassistant = "D:/projects/repo"'
    local = posix.local_paths(text, Path("/home/me/code/helper"), Path("/home/me"))
    assert (
        local == 'roots = ["/home/me/code", "/home/me/Desktop"]\nassistant = "/home/me/code/helper"'
    )


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script")
class TestKeeper:
    def _run(self, root: Path, code: int, boot: str = "0") -> list[str]:
        """The real script with a fake service that notes each start and ends with `code`."""
        python = root / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text(f'#!/bin/sh\necho run >> "{root}/runs"\n[ -f "{root}/last" ] && '
                          f'exit 2\ntouch "{root}/last"\nexit {code}\n')  # fmt: skip
        python.chmod(0o755)
        modified = "stat -f %m" if sys.platform == "darwin" else "stat -c %Y"
        script = posix.keeper_script(root, "live", f"echo {boot}", modified)
        path = root / "keeper.sh"
        posix.write_keeper(path, script.replace(f"sleep {posix.RESTART_S}", "sleep 0"))
        subprocess.run(["/bin/sh", str(path)], check=True, timeout=20)  # noqa: S603
        runs = root / "runs"
        return runs.read_text().split() if runs.exists() else []

    def test_a_crash_is_restarted_and_another_copy_ends_the_loop(self, tmp_path: Path) -> None:
        assert self._run(tmp_path, code=1) == ["run", "run"]

    def test_a_quit_in_this_session_keeps_it_off_and_an_older_one_does_not(
        self, tmp_path: Path
    ) -> None:
        flag = tmp_path / "data" / "live" / "state" / "quit-requested"
        flag.parent.mkdir(parents=True)
        flag.write_text("quit")
        assert self._run(tmp_path, code=1) == []
        assert self._run(tmp_path, code=1, boot="99999999999") == ["run", "run"]
        assert not flag.exists()


def test_mac_login_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aos.platforms.mac import startup

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(startup, "build_app", lambda _root: tmp_path / "service")
    assert startup.installed() is None and startup.remove() is False
    agent = plistlib.loads(startup.install(tmp_path / "python", tmp_path).read_bytes())
    assert agent["RunAtLoad"] is True
    assert agent["ProgramArguments"] == [str(tmp_path / "service"), str(startup.installed())]
    assert startup.remove() is True and startup.installed() is None


def test_the_mac_service_app_says_why_it_uses_the_camera() -> None:
    """macOS ends the service when it opens the camera without this."""
    from aos.platforms.mac import startup

    info = plistlib.loads(startup.app_info("Name"))
    assert info["NSCameraUsageDescription"] and info["NSMicrophoneUsageDescription"]
    source = Path(startup.__file__).with_name(startup.SOURCE).read_text(encoding="utf-8")
    assert "AVMediaTypeVideo" in source


@pytest.mark.skipif(sys.platform != "darwin", reason="builds a Mac app")
def test_the_mac_service_app_asks_for_the_microphone_and_is_built_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aos.platforms.mac import startup

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".env").write_text("# name\nASSISTANT_NAME=Marvis\n")
    program = startup.build_app(tmp_path)
    if program is None:
        pytest.skip("no compiler here")
    info = plistlib.loads((startup.app_folder() / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleName"] == "Marvis" and "Marvis" in info["NSMicrophoneUsageDescription"]
    built = program.stat().st_mtime_ns
    assert startup.build_app(tmp_path) == program and program.stat().st_mtime_ns == built


def test_linux_login_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aos.platforms.linux import startup

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    entry = startup.install(tmp_path / "python", tmp_path).read_text()
    assert f'Exec=/bin/sh "{startup.installed()}"' in entry
    assert startup.remove() is True and startup.installed() is None
