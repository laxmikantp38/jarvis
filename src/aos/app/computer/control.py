"""The one way a short command from voice, chat or Telegram acts on this computer.

A fixed allow-list of low-risk tools, each run through `Executor.run` like the team's own calls
(action record, levels). Typing, clicking, filling, the shell, power, killing, publishing and
everything at L3 are not on it. A call that needs approval asks for one and runs only after he
grants it in the app or on Telegram; nothing spoken or typed here counts as the yes.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from aos.app.computer.result import (
    DONE,
    NEEDS_APPROVAL,
    REFUSED,
    UNVERIFIED,
    evidence_of,
    status_of,
)
from aos.app.execution.browser_guard import url_for_log
from aos.app.execution.executor import Executor, Pending
from aos.domain.execution.action import Action
from aos.domain.execution.approval import Channel, Request
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolDisabled, UnregisteredTool

log = logging.getLogger(__name__)

ALLOWED = frozenset(
    {
        "desktop.open",
        "desktop.window",
        "browser.open",
        "browser.search",
        "browser.tabs",
        "browser.go",
        "browser.scroll",
        "browser.close",
        "media.play",
        "media.control",
        "files.find",
        "files.large",
        "files.usage",
        "system.info",
        "system.screenshot",
    }
)
UNHELD = frozenset({"files.find", "files.large", "files.usage", "system.info", "browser.close"})
"""Reading and closing stay available while switched off or on standby."""
NOT_ALLOWED = "that is not a quick computer command; ask the team for it"
OFF = "computer control is switched off (Desktop Control page)"
ASK = "needs your approval in the app or on Telegram"
LAST_AGE_S = 1800.0
MAX_INPUT = 500
RECENT = 20
LOOK_BACK = 200


@dataclass(frozen=True, slots=True)
class Outcome:
    status: str
    tool: str
    evidence: str
    took_ms: int = 0
    stage: str = ""
    approval_id: str = ""

    def as_json(self) -> dict[str, object]:
        return {
            "status": self.status,
            "tool": self.tool,
            "evidence": self.evidence,
            "took_ms": self.took_ms,
            "stage": self.stage,
            "approval_id": self.approval_id,
        }


@dataclass(frozen=True, slots=True)
class Last:
    """What "it" and "another one" point at."""

    kind: str
    """media, browser or app."""
    target: str
    at: float


class Switch:
    """Computer control on or off, kept in a small file so it survives a restart."""

    def __init__(self, path: Path | None, default: bool = True) -> None:
        self._path = path
        self.on = default
        if path is None or not path.is_file():
            return
        try:
            self.on = default and json.loads(path.read_text(encoding="utf-8"))["on"] is True
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("could not read %s; computer control stays off", path, exc_info=True)
            self.on = False

    def set(self, on: bool) -> None:
        self.on = on
        if self._path is None:
            return
        temporary = self._path.with_name(self._path.name + ".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps({"on": on}), encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError:
            log.error("could not save the computer control switch", exc_info=True)


def _nothing() -> None:
    return None


@dataclass
class ComputerControl:
    executor: Executor
    switch: Switch
    held: Callable[[], str | None] = _nothing
    """Why nothing may act here now (switched off, standby); None when it may."""
    player_open: Callable[[], bool] = lambda: False
    silence: Callable[[], str] = lambda: ""
    """Pause the music and cancel a running browser call; says what it did."""
    ask_owner: Callable[[Request], None] = lambda _: None
    tell: Callable[[str], None] = lambda _: None
    talk_volume: int = 20
    folders: tuple[str, ...] = ()
    capabilities: Callable[[], list[dict[str, object]]] = list
    clock: Callable[[], float] = time.monotonic
    _running: dict[str, dict[str, object]] = field(default_factory=dict)
    _waiting: dict[str, tuple[str, dict[str, str], str]] = field(default_factory=dict)
    _last: Last | None = None
    _ducked_from: int | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _duck_lock: threading.Lock = field(default_factory=threading.Lock)

    # --- one call -----------------------------------------------------------------------------

    def act(
        self,
        tool: str,
        inputs: Mapping[str, str],
        source: str = "app",
        granted: Channel | None = None,
    ) -> Outcome:
        """`granted`: his yes to exactly this call, given on the main computer (`app/devices`)."""
        began = self.clock()
        tool, wanted = self._resolved(tool, dict(inputs))

        def outcome(status: str, evidence: str, **extra: str) -> Outcome:
            took = int((self.clock() - began) * 1000)
            return Outcome(status, tool, evidence, took, **extra)

        if tool not in ALLOWED:
            return outcome(REFUSED, self._refuse(tool, {}, NOT_ALLOWED), stage="not_allowed")
        problem = self.bad_inputs(tool, wanted)
        if problem:
            return outcome(REFUSED, self._refuse(tool, {}, problem), stage="inputs")
        if not self.switch.on:
            return outcome(REFUSED, self._refuse(tool, wanted, OFF), stage="switched_off")
        if tool not in UNHELD and (why := self.held()):
            return outcome(REFUSED, self._refuse(tool, wanted, why), stage="held")
        try:
            level = self.executor.registry.usable(tool).level_for(wanted)
        except (UnregisteredTool, ToolDisabled) as refusal:
            return outcome(REFUSED, self._refuse(tool, wanted, str(refusal)), stage="disabled")
        target = _target(tool, wanted)
        if level >= Level.HIGH_RISK:
            return outcome(REFUSED, self._refuse(tool, wanted, NOT_ALLOWED), stage="not_allowed")
        approval = ""
        if level.needs_approval:
            if granted is None:
                return self._ask(tool, wanted, target, outcome)
            approval = self.executor.request(tool, wanted, target).id
            self.executor.decide(approval, granted=True, via=granted)
        action = self._run(tool, wanted, target, source, approval)
        if isinstance(action, Pending):
            return outcome(NEEDS_APPROVAL, ASK, approval_id=action.request.id)
        status = status_of(action)
        self._remember(tool, wanted, target, status)
        return outcome(status, evidence_of(action), stage=action.stage)

    def _run(
        self, tool: str, inputs: dict[str, str], target: str, source: str, approval: str = ""
    ) -> Action | Pending:
        key = uuid4().hex[:8]
        with self._lock:
            self._running[key] = {
                "tool": tool,
                "target": target,
                "source": source,
                "since": self.clock(),
            }
        try:
            return self.executor.run(tool, inputs, target, approval_id=approval or None)
        finally:
            with self._lock:
                self._running.pop(key, None)

    def _resolved(self, tool: str, inputs: dict[str, str]) -> tuple[str, dict[str, str]]:
        """ "close it" with no app named: the browser when that was last, else that app."""
        if tool != "desktop.window" or inputs.get("app", "").strip():
            return tool, inputs
        last = self.last()
        if last is None:
            return tool, inputs
        if last.kind == "app":
            return tool, {**inputs, "app": last.target}
        if inputs.get("action", "").strip().lower() == "close":
            return "browser.close", {}
        return tool, inputs

    def bad_inputs(self, tool: str, inputs: Mapping[str, object]) -> str:
        try:
            spec = self.executor.registry.get(tool)
        except UnregisteredTool as unknown:
            return str(unknown)
        unknown_keys = set(inputs) - {*spec.inputs, *spec.optional}
        if unknown_keys:
            return f"{tool} does not take {', '.join(sorted(unknown_keys))}"
        if any(not isinstance(v, str) or len(v) > MAX_INPUT for v in inputs.values()):
            return "inputs are short pieces of text"
        return ""

    def _refuse(self, tool: str, inputs: dict[str, str], why: str) -> str:
        self.executor.refuse(tool, inputs, why)
        return why

    def _ask(
        self, tool: str, inputs: dict[str, str], target: str, outcome: Callable[..., Outcome]
    ) -> Outcome:
        asked = self.executor.ask(tool, inputs, target)
        if not isinstance(asked, Pending):
            return outcome(REFUSED, asked.error)
        with self._lock:
            self._waiting[asked.request.id] = (tool, inputs, target)
        try:
            self.ask_owner(asked.request)
        except Exception:  # it still shows on the Approvals page
            log.warning("could not send the approval", exc_info=True)
        return outcome(NEEDS_APPROVAL, ASK, approval_id=asked.request.id)

    def decided(self, request: Request, *, granted: bool) -> None:
        """An approval of one of these calls was answered: run it now, or forget it."""
        with self._lock:
            waiting = self._waiting.pop(request.id, None)
        if waiting is None or not granted:
            return
        threading.Thread(
            target=self.run_approved, args=(request.id, *waiting), daemon=True
        ).start()

    def run_approved(
        self, approval_id: str, tool: str, inputs: dict[str, str], target: str
    ) -> None:
        try:
            why = OFF if not self.switch.on else (None if tool in UNHELD else self.held())
            if why:
                self.tell(f"{target}: {self._refuse(tool, inputs, why)}")
                return
            action = self.executor.run(tool, inputs, target, approval_id=approval_id)
            if isinstance(action, Action):
                status = status_of(action)
                self._remember(tool, inputs, target, status)
                self.tell(f"{target}: {status}, {evidence_of(action)}")
        except Exception:
            log.warning("the approved command %s did not run", approval_id, exc_info=True)

    # --- "it" ---------------------------------------------------------------------------------

    def last(self) -> Last | None:
        found = self._last
        if found is None or self.clock() - found.at > LAST_AGE_S:
            return None
        return found

    def _remember(self, tool: str, inputs: dict[str, str], target: str, status: str) -> None:
        if status not in (DONE, UNVERIFIED):
            return
        if tool == "media.control" and inputs.get("action") == "volume":
            self._ducked_from = None  # he set it himself: nothing to restore
        closed = tool == "desktop.window" and inputs.get("action") == "close"
        if closed or tool == "browser.close":
            self._last = None
        elif tool.startswith("media."):
            keep = self._last.target if self._last and tool == "media.control" else target
            self._last = Last("media", keep, self.clock())
        elif tool.startswith("browser."):
            self._last = Last("browser", target, self.clock())
        elif tool in ("desktop.open", "desktop.window"):
            self._last = Last("app", inputs.get("app", ""), self.clock())

    # --- music while talking ------------------------------------------------------------------

    def duck(self, on: bool) -> bool:
        """Lower the player while a talk is open, restore it after; silent when nothing plays."""
        with self._duck_lock:
            try:
                return self._lower() if on else self._restore()
            except Exception:
                log.info("could not change the volume for a talk", exc_info=True)
                return False

    def _lower(self) -> bool:
        if self._ducked_from is not None or not self._may_duck():
            return False
        state = self._media({"action": "status"}).outputs
        volume = state.get("volume", "")
        if state.get("playing") != "yes" or state.get("muted") == "yes" or not volume.isdigit():
            return False
        if int(volume) <= self.talk_volume:
            return False
        self._media({"action": "volume", "value": str(self.talk_volume)})
        self._ducked_from = int(volume)
        return True

    def _restore(self) -> bool:
        was, self._ducked_from = self._ducked_from, None
        if was is None or not self._may_duck():
            return False
        self._media({"action": "volume", "value": str(was)})
        return True

    def _may_duck(self) -> bool:
        return self.switch.on and not self.held() and self.player_open()

    def _media(self, inputs: dict[str, str]) -> Action:
        action = self.executor.run("media.control", inputs, "volume while talking")
        if not isinstance(action, Action):
            msg = "media.control needs approval"
            raise RuntimeError(msg)
        return action

    # --- stop and what the page shows ---------------------------------------------------------

    def stop(self) -> str:
        """The Stop button and the emergency stop: pause the music, cancel a browser call."""
        self._ducked_from = None
        with self._lock:
            self._waiting.clear()
        try:
            return self.silence() or "Nothing was playing or running in the browser."
        except Exception:
            log.warning("could not stop the browser", exc_info=True)
            return "The browser did not answer the stop."

    def running(self) -> list[dict[str, object]]:
        with self._lock:
            found = list(self._running.values())
        now = self.clock()
        return [
            {
                "tool": r["tool"],
                "target": r["target"],
                "source": r["source"],
                "seconds": int(now - float(str(r["since"]))),
            }
            for r in found
        ]

    def recent(self) -> list[dict[str, object]]:
        """The newest computer actions from the action record, the team's included."""
        rows: list[dict[str, object]] = []
        for action in self.executor.actions.recent(LOOK_BACK):
            if action.tool not in ALLOWED or action.inputs.get("action") == "status":
                continue
            rows.append(
                {
                    "id": action.id,
                    "at": action.finished_at.isoformat(),
                    "tool": action.tool,
                    "status": status_of(action),
                    "evidence": evidence_of(action),
                    "took_ms": action.duration_ms,
                }
            )
            if len(rows) == RECENT:
                break
        return rows

    def view(self) -> dict[str, object]:
        return {
            "enabled": self.switch.on,
            "held": self.held() or "",
            "running": self.running(),
            "recent": self.recent(),
            "capabilities": self.capabilities(),
            "folders": list(self.folders),
        }


def _target(tool: str, inputs: Mapping[str, str]) -> str:
    """What the call is about, for the record and the screen (an address without its query)."""
    shown = {**inputs, "url": url_for_log(inputs["url"])} if inputs.get("url") else dict(inputs)
    words = [shown.get(k, "") for k in ("action", "app", "query", "url", "direction", "value")]
    said = " ".join(w for w in words if w).strip()
    return said[:120] or tool
