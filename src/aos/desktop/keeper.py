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

from pathlib import Path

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
