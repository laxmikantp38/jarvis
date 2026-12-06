#!/usr/bin/env python3
"""The only supported way to start this system (AD-19).

Idempotent: it works out what is missing, does just that, then starts. Running
it again on a healthy install skips straight to starting. Nothing here destroys
existing data.

    python run.py                     set up if needed, then run
    python run.py --setup-only        prepare everything, do not start
    python run.py --check             report what is and is not ready
    python run.py --env live          run against the live environment
    python run.py --set-secret NAME   store a credential in the OS keychain
    python run.py --register-startup  print the command to start on boot
    python run.py --install-autostart start hidden at every login, restart if it dies
    python run.py --remove-autostart  undo that
    python run.py app                 the dashboard in its own window (app --install: icons)

Standard library only: this must run before any dependency exists.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYPROJECT = ROOT / "pyproject.toml"
CONFIG = ROOT / "config.toml"
CONFIG_EXAMPLE = ROOT / "config.example.toml"
DEPS_MARKER = VENV / ".deps-hash"
MINIMUM_PYTHON = (3, 12)
TASK_NAME = "PersonalAgentOS"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def in_venv() -> bool:
    try:
        return Path(sys.executable).resolve() == venv_python().resolve()
    except OSError:
        return False


def say(message: str) -> None:
    print(f"  {message}")


def fail(message: str) -> None:
    print(f"\n  {message}\n", file=sys.stderr)
    raise SystemExit(1)


def check_python() -> None:
    if sys.version_info < MINIMUM_PYTHON:
        have = ".".join(str(p) for p in sys.version_info[:3])
        want = ".".join(str(p) for p in MINIMUM_PYTHON)
        fail(f"Python {want} or newer is required; this is {have}.")


def ensure_venv() -> bool:
    """Returns True when it created one."""
    if venv_python().exists():
        return False
    say("creating the virtual environment ...")
    subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)  # noqa: S603
    return True


def _dependency_fingerprint() -> str:
    return hashlib.sha256(PYPROJECT.read_bytes()).hexdigest()


def dependencies_current() -> bool:
    if not DEPS_MARKER.exists():
        return False
    return DEPS_MARKER.read_text(encoding="utf-8").strip() == _dependency_fingerprint()


def _preferred_installer() -> list[str]:
    """uv when present, plain pip otherwise, so Python is the only prerequisite."""
    uv = shutil.which("uv")
    if uv:
        return [uv, "pip", "install", "--python", str(venv_python()), "-e", ".[dev]"]
    return [str(venv_python()), "-m", "pip", "install", "--quiet", "-e", ".[dev]"]


def ensure_dependencies() -> bool:
    if dependencies_current():
        return False
    say("installing dependencies (first run takes a minute) ...")
    subprocess.run(_preferred_installer(), check=True, cwd=ROOT)  # noqa: S603
    DEPS_MARKER.write_text(_dependency_fingerprint(), encoding="utf-8")
    return True


FRONTEND = ROOT / "frontend"
FRONTEND_DIST = FRONTEND / "dist"
FRONTEND_MARKER = FRONTEND_DIST / ".source-hash"
_FRONTEND_SKIP = {"node_modules", "dist", ".dist-build"}
NPM_TIMEOUT = 600


def _frontend_fingerprint() -> str:
    """A hash of the interface's sources, so a build only happens when they changed."""
    digest = hashlib.sha256()
    for folder, dirs, files in os.walk(FRONTEND):
        dirs[:] = sorted(d for d in dirs if d not in _FRONTEND_SKIP)  # never descend into them
        for name in sorted(files):
            path = Path(folder) / name
            digest.update(path.relative_to(FRONTEND).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def frontend_current() -> bool:
    try:
        return FRONTEND_MARKER.read_text(encoding="utf-8").strip() == _frontend_fingerprint()
    except OSError:
        return False


def _npm(npm: str, *args: str) -> None:
    subprocess.run([npm, *args], check=True, cwd=FRONTEND, timeout=NPM_TIMEOUT)  # noqa: S603


def _build_into(npm: str, out: Path) -> None:
    """Install and build into `out`, falling back to `npm install` when `npm ci` fails."""
    if (FRONTEND / "package-lock.json").exists():
        try:
            _npm(npm, "ci", "--no-audit", "--no-fund")
        except subprocess.CalledProcessError:
            say("npm ci failed (lockfile out of step); trying npm install ...")
            _npm(npm, "install", "--no-audit", "--no-fund")
    else:
        _npm(npm, "install", "--no-audit", "--no-fund")
    _npm(npm, "run", "build", "--", "--outDir", str(out), "--emptyOutDir")


def ensure_frontend() -> bool:
    """Build the interface when Node is present and its sources changed.

    Without Node the last build is served; with none, / says the interface is not built.
    The build goes to a temporary folder and replaces `dist` only when it succeeds,
    so a failed build never removes the last good one or stops the service starting.
    """
    if not (FRONTEND / "package.json").exists():
        return False
    try:
        if frontend_current():
            return False
        npm = shutil.which("npm")
        if shutil.which("node") is None or npm is None:
            say("Node is not installed: serving the last interface build (if any)")
            return False
        say("building the interface ...")
        staging = FRONTEND / ".dist-build"
        shutil.rmtree(staging, ignore_errors=True)
        _build_into(npm, staging)
        (staging / ".source-hash").write_text(_frontend_fingerprint(), encoding="utf-8")
        _swap_in(staging, FRONTEND_DIST)
    except (subprocess.SubprocessError, OSError) as failure:
        say(f"the interface build failed ({failure}); serving the last build, if any")
        shutil.rmtree(FRONTEND / ".dist-build", ignore_errors=True)
        return False
    return True


def _swap_in(staging: Path, target: Path) -> None:
    """Put a finished build in place without ever leaving the interface with no build.

    The served folder is never renamed or removed: on Windows the running service and
    virus scanners hold it open, and a refused rename halfway through left no build at
    all. The new files are copied over the old ones instead, `index.html` last, so the
    page only points at the new assets once they are all there. Stale hashed assets
    left behind are harmless.
    """
    target.mkdir(exist_ok=True)
    index = staging / "index.html"
    for item in staging.iterdir():
        if item == index:
            continue
        if item.is_dir():
            shutil.copytree(item, target / item.name, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target / item.name)
    if index.exists():
        shutil.copy2(index, target / "index.html")
    shutil.rmtree(staging, ignore_errors=True)


def ensure_config() -> bool:
    if CONFIG.exists():
        return False
    if not CONFIG_EXAMPLE.exists():
        fail("config.example.toml is missing; cannot scaffold configuration.")
    shutil.copyfile(CONFIG_EXAMPLE, CONFIG)
    say(f"created {CONFIG.name} from the example - review it when you get a moment")
    # Said once, at setup, because it is the one limitation that will otherwise
    # look like a bug at 06:00 one morning (NFR-20).
    print()
    say("One thing to know: scheduled nudges only fire while this machine is")
    say("running. If it is off overnight, I will tell you what you missed when")
    say("it comes back. To have them fire after a reboot without you logging")
    say("in, run: python run.py --register-startup")
    print()
    return True


def report_config_drift() -> bool:
    """Tell the user when an upgrade added settings their file does not have.

    config.toml is machine state and is never overwritten, so new options are
    otherwise invisible: the defaults quietly apply and a feature looks broken.
    """
    if not CONFIG.exists() or not CONFIG_EXAMPLE.exists():
        return False

    current = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    shipped = tomllib.loads(CONFIG_EXAMPLE.read_text(encoding="utf-8"))
    missing = sorted(set(shipped) - set(current))
    if not missing:
        return False

    say(f"new settings are available and your config.toml does not have them: {', '.join(missing)}")
    say(f"compare it against {CONFIG_EXAMPLE.name} when you get a moment")
    return True


def ensure_directories(environment: str) -> bool:
    made = False
    for directory in (ROOT / "data" / environment / "state", ROOT / "logs" / environment):
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            made = True
    return made


def ensure_migrations(environment: str) -> bool:
    """Bring the schema up to date. Forward-only, and safe on a live database.

    A failed migration leaves the previous version in place rather than a
    half-migrated system.
    """
    before = _schema_revision(environment)
    result = subprocess.run(  # noqa: S603
        [str(venv_python()), "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=dict(os.environ, AOS_ENVIRONMENT=environment),
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "no detail reported"
        fail("Schema migration failed; nothing was changed." + chr(10) + "  " + detail)
    return _schema_revision(environment) != before


def _schema_revision(environment: str) -> str | None:
    import sqlite3

    database = ROOT / "data" / environment / "aos.db"
    if not database.exists():
        return None
    try:
        with sqlite3.connect(database) as connection:
            row = connection.execute("select version_num from alembic_version").fetchone()
    except sqlite3.Error:
        return None
    return str(row[0]) if row else None


def setup(environment: str) -> None:
    check_python()
    steps = [
        ensure_venv(),
        ensure_dependencies(),
        ensure_frontend(),
        ensure_config(),
        ensure_directories(environment),
        ensure_migrations(environment),
        report_config_drift(),
    ]
    if any(steps):
        say("setup complete")


def report(environment: str) -> int:
    checks = [
        ("python >= 3.12", sys.version_info >= MINIMUM_PYTHON),
        ("virtual environment", venv_python().exists()),
        ("dependencies installed", dependencies_current()),
        ("config.toml present", CONFIG.exists()),
        ("data directory", (ROOT / "data" / environment).exists()),
        ("schema migrated", _schema_revision(environment) is not None),
    ]
    print()
    for label, ok in checks:
        print(f"  {'ok     ' if ok else 'MISSING'}  {label}")
    print()
    return 0 if all(ok for _, ok in checks) else 1


def _startup_command() -> str:
    quote = chr(34)
    escaped = chr(92) + quote
    target = escaped + str(venv_python()) + escaped
    script = escaped + str(ROOT / "run.py") + escaped
    user = os.environ.get("USERNAME", "%USERNAME%")
    return (
        f"schtasks /Create /TN {quote}{TASK_NAME}{quote} /SC ONSTART /RL HIGHEST /F "
        f"/TR {quote}{target} {script} --env live{quote} "
        f"/RU {quote}{user}{quote} /RP *"
    )


def register_startup() -> int:
    """Windows Task Scheduler, not NSSM: NSSM has had no stable release in over a decade."""
    if os.name != "nt":
        fail("Startup registration is Windows-only for now.")
    print()
    say("Run this once, in an ELEVATED terminal:")
    print()
    print(f"    {_startup_command()}")
    print()
    say("It prompts for your Windows password. That is what lets the task run when")
    say("nobody is logged in, which is what makes the 06:00 nudge fire after an")
    say("overnight reboot. Windows stores it, this project never sees it.")
    print()
    say("Prefer not to store it? Use /SC ONLOGON and drop /RU and /RP. The trade is")
    say("that nudges only fire once you have logged in.")
    print()
    return 0


def start(environment: str, module: str, extra: list[str]) -> int:
    if in_venv():
        from importlib import import_module

        sys.argv = [module, *extra]
        entry = import_module(f"{module}.__main__")
        return int(entry.main() or 0)
    env = dict(os.environ, AOS_ENVIRONMENT=environment)
    result = subprocess.run(  # noqa: S603
        [str(venv_python()), "-m", module, *extra], cwd=ROOT, env=env, check=False
    )
    return result.returncode


def _startup_folder() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _launcher() -> Path:
    return _startup_folder() / f"{TASK_NAME}.vbs"


def install_autostart() -> int:
    """Start at login, hidden, in his own desktop session.

    The Startup folder needs no administrator and no stored password, and it
    runs inside the interactive session - which is what lets screenshots and
    on-screen notifications work. The loop restarts the service if it dies;
    the single-instance lock makes a second copy exit at once, so the loop
    cannot pile copies up.
    """
    if os.name != "nt":
        fail("Autostart is Windows-only for now.")
    quote = chr(34) * 2
    command = f"{quote}{venv_python()}{quote} {quote}{ROOT / 'run.py'}{quote} --env live"
    script = "\r\n".join(
        [
            'Set shell = CreateObject("WScript.Shell")',
            f'shell.CurrentDirectory = "{ROOT}"',
            "Do",
            f'  shell.Run "{command}", 0, True',
            "  WScript.Sleep 30000",
            "Loop",
        ]
    )
    _startup_folder().mkdir(parents=True, exist_ok=True)
    _launcher().write_text(script + "\r\n", encoding="utf-8")
    say(f"installed: {_launcher()}")
    say("it starts hidden at every login. Logs are in logs/live.")
    say("for the app window, also run: python run.py app --install")
    return 0


def _app_opener() -> Path:
    """The old browser window opener: only removed now, the desktop app replaced it."""
    return _startup_folder() / f"{TASK_NAME}-App.vbs"


def remove_autostart() -> int:
    _app_opener().unlink(missing_ok=True)
    if _launcher().exists():
        _launcher().unlink()
        say("removed. It will not start at login any more.")
    else:
        say("it was not installed.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start the personal agent.")
    parser.add_argument("--env", choices=["dev", "live"], help="which environment to run")
    parser.add_argument("--setup-only", action="store_true", help="prepare, do not start")
    parser.add_argument("--check", action="store_true", help="report readiness and exit")
    parser.add_argument("--set-secret", metavar="NAME", help="store a credential")
    parser.add_argument("--forget-secret", metavar="NAME", help="revoke a credential")
    parser.add_argument("--show-config", action="store_true", help="print effective settings")
    parser.add_argument("--backup", action="store_true", help="take a backup now")
    parser.add_argument(
        "--restore-drill",
        action="store_true",
        help="restore the latest backup to a scratch copy and verify it",
    )
    parser.add_argument(
        "--register-startup",
        action="store_true",
        help="print the command that makes this start on boot",
    )
    parser.add_argument(
        "--install-autostart", action="store_true", help="start hidden at every login"
    )
    parser.add_argument("--remove-autostart", action="store_true", help="stop starting at login")
    parser.add_argument(
        "operator_command", nargs=argparse.REMAINDER, help="eval|say|telegram-login|app"
    )
    return parser


CLI = "aos.entrypoints.cli"
SERVICE = "aos.entrypoints.service"


def configured_environment() -> str:
    """Which environment config.toml selects.

    This must agree with what the service itself resolves, or setup migrates
    one database while the service opens another and the first query fails on
    a table that was never created. The flag and the variable still win, in
    that order, so a one-off run against the other environment is possible.
    """
    config = ROOT / "config.toml"
    if not config.exists():
        return "dev"
    try:
        with config.open("rb") as handle:
            value = tomllib.load(handle).get("environment")
    except (OSError, tomllib.TOMLDecodeError):
        return "dev"
    return value if value in {"dev", "live"} else "dev"


def main() -> int:
    args = build_parser().parse_args()
    environment = args.env or os.environ.get("AOS_ENVIRONMENT") or configured_environment()

    if args.operator_command[:1] == ["app"]:  # the window's own light process: no migrations
        check_python(), ensure_venv(), ensure_dependencies()
        return start(environment, "aos.desktop", args.operator_command[1:])
    early = {"register_startup": register_startup, "install_autostart": install_autostart}
    for flag, action in {**early, "remove_autostart": remove_autostart}.items():
        if getattr(args, flag):
            return action()
    if args.check:
        return report(environment)

    setup(environment)

    if args.setup_only:
        say("ready. Start it with: python run.py")
        return 0
    if args.set_secret:
        return start(environment, CLI, ["set-secret", args.set_secret])
    if args.forget_secret:
        return start(environment, CLI, ["forget-secret", args.forget_secret])
    flags = {"show_config": "config", "backup": "backup", "restore_drill": "restore-drill"}
    for flag, command in flags.items():
        if getattr(args, flag):
            return start(environment, CLI, [command])
    if args.operator_command[:1] in (["eval"], ["say"], ["telegram-login"]):
        return start(environment, CLI, args.operator_command)
    return start(environment, SERVICE, [])


if __name__ == "__main__":
    raise SystemExit(main())
