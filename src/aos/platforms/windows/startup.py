"""The service's keeper on Windows: the Startup-folder script that starts it hidden and restarts it.

`python run.py --install-autostart` writes it; the desktop app runs it when the service is down.
It loops: run the service and wait for it to end, then wait 30 s and run it again. Three things
end the loop instead:

- the quit flag (`data/<env>/state/quit-requested`, written by Quit) is there after a run ends or
  after the wait: the owner switched everything off;
- the run ended with exit code 2: another copy already holds the instance lock, and that copy has
  its own keeper, so this one is not needed;
- at the start, a flag written since this boot: the owner quit in this session and has not opened
  the app again (opening it clears the flag first). A flag older than the boot is cleared.

Standard library only: `run.py` writes the script before any dependency exists.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from aos.common.paths import QUIT_FLAG

LAUNCHER = "PersonalAgentOS.vbs"
LOCK_HELD = 2
"""The service's exit code when another copy holds the instance lock."""
RESTART_MS = 30000


def quit_flag(root: Path, environment: str) -> Path:
    return root / "data" / environment / "state" / QUIT_FLAG


def keeper_script(python: Path, root: Path, environment: str = "live") -> str:
    """The VBScript text, with Windows line endings."""
    command = f'"""{python}"" ""{root / "run.py"}"" --env {environment}"'
    lines = [
        "' Keeps the service running: starts it hidden at login and again 30 s after it exits.",
        "' A quit (the flag file below) or another running copy (exit code 2) ends the loop.",
        'Set shell = CreateObject("WScript.Shell")',
        'Set files = CreateObject("Scripting.FileSystemObject")',
        f'shell.CurrentDirectory = "{root}"',
        f'flag = "{quit_flag(root, environment)}"',
        "If files.FileExists(flag) Then",
        "  If files.GetFile(flag).DateLastModified < BootTime() Then",
        "    files.DeleteFile flag, True",
        "  Else",
        "    WScript.Quit",
        "  End If",
        "End If",
        "Do",
        f"  code = shell.Run({command}, 0, True)",
        f"  If files.FileExists(flag) Or code = {LOCK_HELD} Then Exit Do",
        f"  WScript.Sleep {RESTART_MS}",
        "  If files.FileExists(flag) Then Exit Do",
        "Loop",
        "",
        "Function BootTime()",
        '  Set found = GetObject("winmgmts:\\\\.\\root\\cimv2").ExecQuery('
        '"Select LastBootUpTime From Win32_OperatingSystem")',
        "  For Each item In found",
        "    t = item.LastBootUpTime",
        "  Next",
        "  BootTime = DateSerial(Left(t, 4), Mid(t, 5, 2), Mid(t, 7, 2)) + "
        "TimeSerial(Mid(t, 9, 2), Mid(t, 11, 2), Mid(t, 13, 2))",
        "End Function",
    ]
    return "\r\n".join(lines) + "\r\n"


def folder() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def installed() -> Path | None:
    """The login script, when it is there."""
    found = folder() / LAUNCHER
    return found if found.is_file() else None


def install(python: Path, root: Path) -> Path:
    """The Startup folder needs no administrator and no stored password, and it runs inside the
    interactive session, which is what lets screenshots and on-screen notifications work."""
    target = folder() / LAUNCHER
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(keeper_script(python, root), encoding="utf-8", newline="")
    return target


def remove() -> bool:
    (folder() / "PersonalAgentOS-App.vbs").unlink(missing_ok=True)  # the old browser opener
    found = installed()
    if found is None:
        return False
    found.unlink()
    return True


def command(launcher: Path) -> list[str]:
    """Runs the installed keeper now, as login does."""
    return ["wscript.exe", str(launcher)]


def spawn_options() -> dict[str, Any]:
    """Hidden, and not ended by a Ctrl-C meant for the starter."""
    if sys.platform != "win32":
        return {}
    return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}


def local_paths(text: str, root: Path, home: Path) -> str:
    """The example config already has Windows folders."""
    del root, home
    return text


def boot_help(python: Path, root: Path, task: str) -> list[str]:
    """Task Scheduler, not NSSM: NSSM has had no stable release in over a decade."""
    quote = chr(34)
    escaped = chr(92) + quote
    target = escaped + str(python) + escaped
    script = escaped + str(root / "run.py") + escaped
    user = os.environ.get("USERNAME", "%USERNAME%")
    line = (
        f"schtasks /Create /TN {quote}{task}{quote} /SC ONSTART /RL HIGHEST /F "
        f"/TR {quote}{target} {script} --env live{quote} "
        f"/RU {quote}{user}{quote} /RP *"
    )
    return [
        "Run this once, in an ELEVATED terminal:",
        "",
        f"  {line}",
        "",
        "It prompts for your Windows password. That is what lets the task run when",
        "nobody is logged in, which is what makes the 06:00 nudge fire after an",
        "overnight reboot. Windows stores it, this project never sees it.",
        "",
        "Prefer not to store it? Use /SC ONLOGON and drop /RU and /RP. The trade is",
        "that nudges only fire once you have logged in.",
    ]
