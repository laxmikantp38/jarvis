"""Starting the service at login on a Mac, and keeping it running.

`python run.py --install-autostart` writes a LaunchAgent, a small app (`service_app.m`: macOS gives
the microphone to an app, never to a script) and the keeper script that app runs. The script
starts the service, starts it again 30 s after it ends, and stops for a quit or when another copy
is running: the same rules as on Windows. Standard library only: `run.py` uses it before any
dependency exists.
"""

from __future__ import annotations

import plistlib
import shutil
import subprocess
from pathlib import Path
from typing import Any

from aos.platforms import posix

LABEL = "local.aos.service"
SOURCE = "service_app.m"
BUILD_S = 120
SCRIPT = "aos-keeper.sh"
BOOT = "sysctl -n kern.boottime | sed 's/^{ sec = \\([0-9]*\\).*/\\1/'"
MODIFIED = "/usr/bin/stat -f %m"
SEARCH = ("/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")
"""A login start gets almost no PATH; these are where git, node and ffmpeg usually are."""


def agent_file() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def script_file() -> Path:
    return Path.home() / ".aos" / SCRIPT


def installed() -> Path | None:
    return script_file() if agent_file().is_file() and script_file().is_file() else None


def app_folder() -> Path:
    return Path.home() / ".aos" / "Service.app"


def display_name(root: Path) -> str:
    """The configured name, read here because no dependency may exist yet."""
    settings = root / ".env"
    lines = settings.read_text(encoding="utf-8").splitlines() if settings.is_file() else []
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == "AOS_AGENT_NAME" and value.strip():
            return value.strip().strip("\"'")
    return "Assistant"


def app_info(name: str) -> bytes:
    return plistlib.dumps(
        {
            "CFBundleName": name,
            "CFBundleDisplayName": name,
            "CFBundleIdentifier": LABEL,
            "CFBundleExecutable": "service",
            "CFBundlePackageType": "APPL",
            "LSUIElement": True,
            "NSMicrophoneUsageDescription": f"{name} listens for its name and hears what you say.",
            # Without this macOS ends the whole service the moment it opens the camera.
            "NSCameraUsageDescription": f"{name} sees you while you talk, when the camera is on.",
            "NSAppleEventsUsageDescription": f"{name} opens and controls apps when you ask.",
        }
    )


def build_app(root: Path) -> Path | None:
    """The app's program, built once; None when this Mac has no compiler.

    An unchanged app is left alone: macOS ties the microphone and camera permissions to this
    exact build.
    """
    contents = app_folder() / "Contents"
    program, info = contents / "MacOS" / "service", contents / "Info.plist"
    kept, source = contents / "Resources" / SOURCE, Path(__file__).with_name(SOURCE)
    wanted = app_info(display_name(root))
    same = all(p.is_file() for p in (program, info, kept)) and (
        info.read_bytes() == wanted and kept.read_bytes() == source.read_bytes()
    )
    if same:
        return program
    for path in (program, kept):
        path.parent.mkdir(parents=True, exist_ok=True)
    info.write_bytes(wanted)
    shutil.copyfile(source, kept)
    build = ["/usr/bin/xcrun", "clang", "-O2", "-fobjc-arc", "-framework", "Foundation",
             "-framework", "AVFoundation", "-o", str(program), str(source)]  # fmt: skip
    sign = ["/usr/bin/codesign", "--force", "--sign", "-", str(app_folder())]
    try:
        for step in (build, sign):
            subprocess.run(step, check=True, capture_output=True, timeout=BUILD_S)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        kept.unlink(missing_ok=True)  # not finished: the next install tries again
        return None
    return program


def agent(root: Path, home: Path, program: Path | None = None) -> bytes:
    log = str(root / "logs" / "autostart.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [str(program or "/bin/sh"), str(script_file())],
            "ExitTimeOut": 30,
            "WorkingDirectory": str(root),
            "RunAtLoad": True,
            "ProcessType": "Interactive",
            "EnvironmentVariables": {
                "PATH": ":".join([str(home / ".local" / "bin"), *SEARCH]),
                "LANG": "en_US.UTF-8",
            },
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def install(python: Path, root: Path) -> Path:
    del python  # the script runs the project's own
    (root / "logs").mkdir(exist_ok=True)
    posix.write_keeper(script_file(), posix.keeper_script(root, "live", BOOT, MODIFIED))
    agent_file().parent.mkdir(parents=True, exist_ok=True)
    program = build_app(root)
    if program is None:
        print("  The voice will not hear you: this needs Apple's command line tools.")  # noqa: T201
        print("  Run xcode-select --install, then this again.")  # noqa: T201
    agent_file().write_bytes(agent(root, Path.home(), program))
    return agent_file()


def remove() -> bool:
    found = agent_file().is_file()
    agent_file().unlink(missing_ok=True)
    script_file().unlink(missing_ok=True)
    shutil.rmtree(app_folder(), ignore_errors=True)
    return found


def command(launcher: Path) -> list[str]:
    """Runs the installed keeper now, as login does: through launchd, so that the service's own
    app starts it and keeps its microphone permission."""
    del launcher
    load = f'launchctl bootstrap "gui/$(id -u)" "{agent_file()}" 2>/dev/null'
    return ["/bin/sh", "-c", f'{load}; launchctl kickstart "gui/$(id -u)/{LABEL}"']


def spawn_options() -> dict[str, Any]:
    return {"start_new_session": True}


def local_paths(text: str, root: Path, home: Path) -> str:
    return posix.local_paths(text, root, home)


def boot_help(python: Path, root: Path, task: str) -> list[str]:
    del python, root, task
    return [
        "On a Mac it starts when you log in, not before: the microphone, the screen and",
        "your saved keys belong to your login. Run: python run.py --install-autostart",
    ]
