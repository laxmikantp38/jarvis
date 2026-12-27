"""The desk: opening things, the screen, power, toasts and the clipboard.

Split from the system tools only to keep both modules readable. The same rule
holds: none of these decides whether it may run. Shutdown and restart carry a
60 second delay as a second wall, because the one approval tap that matters
most is the one sent by mistake, and `system.power cancel` can still undo it.

Anything that could outlive the call (an app, a balloon tip, a lock screen) is
spawned detached, so the tick loop never waits on a window someone has to close.
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aos.adapters.execution.filesystem import Confined
from aos.adapters.execution.system_tools import (
    SHORT_TIMEOUT_SECONDS,
    run_process,
    trimmed,
)
from aos.app.execution.launch_guard import (
    PROGRAM_ENDINGS,
    has_program_ending,
    is_path,
    is_risky_open,
    is_web,
    runs_commands,
)
from aos.platforms import part
from aos.ports.execution import ToolResult

log = logging.getLogger(__name__)

machine = part("machine")


def _spawn(args: list[str], env: dict[str, str] | None = None) -> None:
    """Start and walk away. Raises OSError if it cannot start at all."""
    subprocess.Popen(  # noqa: S603 - list args, no shell; approved upstream
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        env=env,
        **machine.DETACHED,
    )


def _opened(what: str, verb: str = "opened") -> ToolResult:
    return ToolResult(ok=True, outputs={"opened": what}, landed=(f"{verb} {what}",))


@dataclass(frozen=True)
class OpenThing:
    """A URL, a file or folder under the roots, or an app by name."""

    roots: tuple[Path, ...]

    @property
    def name(self) -> str:
        return "system.open"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        target = inputs.get("target", "").strip()
        if not target:
            return ToolResult(ok=False, error="no target given", stage="inputs")
        try:
            if is_web(target):
                webbrowser.open(target)
                return _opened(target)
            if is_path(target):
                path = Confined(self.roots).resolve(target)
                if not path.exists():
                    return ToolResult(ok=False, error=f"{path} does not exist", stage="open")
                _not_hidden(inputs, str(path), runs=os.name != "nt" and _executable(path))
                machine.shell_open(str(path))
                return _opened(str(path))
            return _launch(target, inputs)
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")
        except (OSError, ValueError) as failure:
            return ToolResult(ok=False, error=f"could not open {target}: {failure}", stage="open")


def _executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _not_hidden(inputs: dict[str, str], found: str, *, runs: bool = False) -> None:
    """What was found is judged again: a harmless name may lead to a script, by a link or by a
    file of that name lying in the working folder. The name is what his approval rests on."""
    if (runs or has_program_ending(found)) and not is_risky_open(inputs):
        msg = f"that opens {found}, which can run commands; give that file so he can approve it"
        raise PermissionError(msg)


def _launch(app: str, inputs: dict[str, str]) -> ToolResult:
    """Detached, so the app outlives the call and never ties up the tick loop."""
    raw_args = inputs.get("args", "")
    for planted in (Path(app + ending) for ending in PROGRAM_ENDINGS):
        if planted.exists():  # Windows looks in the working folder first
            _not_hidden(inputs, str(planted))
    args = shlex.split(raw_args, posix=os.name != "nt") if raw_args else []
    exe = shutil.which(app)
    if exe is None:
        # Not on PATH, but the system may still know it by name (chrome, excel, Safari).
        machine.open_app(app, args)
        return _opened(app, "started")
    if runs_commands(exe) or not exe.lower().endswith(".exe"):
        _not_hidden(inputs, exe, runs=runs_commands(exe))
    _spawn([exe, *args])
    return _opened(exe, "started")


@dataclass(frozen=True)
class Screenshot:
    out_dir: Path

    @property
    def name(self) -> str:
        return "system.screenshot"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        del inputs
        from PIL import ImageGrab  # noqa: PLC0415 - Pillow is heavy; only pay for it here

        try:
            image = ImageGrab.grab(all_screens=True)
            self.out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
            path = (self.out_dir / f"screenshot-{stamp}.png").resolve()
            image.save(path, format="PNG")
        except OSError as failure:
            # A locked workstation has no desktop to grab, and says so this way.
            return ToolResult(ok=False, error=f"could not grab the screen: {failure}", stage="grab")
        return ToolResult(
            ok=True,
            outputs={"file": str(path), "size": f"{image.width}x{image.height}"},
            landed=(f"saved {path.name}",),
        )


@dataclass(frozen=True)
class Power:
    @property
    def name(self) -> str:
        return "system.power"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        action = inputs.get("action", "").strip().lower()
        args = machine.POWER.get(action)
        if args is None:
            known = "|".join(machine.POWER)
            return ToolResult(ok=False, error=f"action must be one of {known}", stage="inputs")

        log.warning("power action: %s", action)
        if action in machine.FIRE_AND_FORGET:
            try:
                _spawn(args)
            except OSError as failure:
                return ToolResult(ok=False, error=str(failure), stage="spawn")
            return ToolResult(ok=True, outputs={"action": action}, landed=(f"{action} sent",))

        result = run_process(args, timeout=SHORT_TIMEOUT_SECONDS)
        if not result.ok:
            return result
        undo = f"in {machine.SHUTDOWN_DELAY_SECONDS}s; send action=cancel to stop it"
        note = {
            "cancel": "pending shutdown or restart cancelled",
            "restart": f"restarting {undo}",
            "shutdown": f"shutting down {undo}",
        }[action]
        return ToolResult(ok=True, outputs={"action": action, "note": note}, landed=(note,))


@dataclass(frozen=True)
class Notify:
    @property
    def name(self) -> str:
        return "system.notify"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        text = inputs.get("text", "").strip()
        if not text:
            return ToolResult(ok=False, error="no text given", stage="inputs")
        title = inputs.get("title", "").strip() or "Assistant"
        try:
            machine.notify(title[:60], text[:250])
        except OSError as failure:
            return ToolResult(ok=False, error=f"no way to notify: {failure}", stage="spawn")
        return ToolResult(ok=True, outputs={"shown": text[:250]}, landed=("notification shown",))


@dataclass(frozen=True)
class Clipboard:
    """With text, sets the clipboard; without, reads it."""

    @property
    def name(self) -> str:
        return "system.clipboard"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        text = inputs.get("text", "")
        result: ToolResult
        if text:
            result = machine.write_clipboard(text)
            if not result.ok:
                return result
            return ToolResult(
                ok=True,
                outputs={"chars": str(len(text))},
                landed=(f"copied {len(text)} chars to the clipboard",),
            )

        result = machine.read_clipboard()
        if not result.ok:
            return result
        content = result.outputs.get("stdout", "").removesuffix("\r\n").removesuffix("\n")
        return ToolResult(ok=True, outputs={"text": trimmed(content) or "(clipboard is empty)"})
