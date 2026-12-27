"""The live voice's quick computer tools: short declarations, their mapping onto
`POST /api/computer/act`, and the player's volume while a talk is open.

A call that takes longer than a few seconds answers "starting" at once and passes the real
result into the talk when it lands. Only status=done is success.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Mapping
from typing import TYPE_CHECKING, Any

from aos.voice_app.live import ToolCall
from aos.voice_app.tools import (
    Refused,
    Result,
    ServiceApi,
    ServiceDown,
    ServiceSlow,
    done,
    failed,
    unverified,
)

if TYPE_CHECKING:
    from aos.voice_app.tool_calls import ToolRunner

log = logging.getLogger(__name__)

SOURCE = "voice-app"
STARTING_S = 3.0
ACT_TIMEOUT_S = 130.0
"""Past the player's own limit, so a slow start still reports."""
STARTING_NOTE = "say 'starting it' in a few words; the result follows"


def _tool(name: str, description: str, *required: str, **fields: str) -> dict[str, Any]:
    declared: dict[str, Any] = {"name": name, "description": description}
    if fields:
        declared["parameters"] = {
            "type": "object",
            "properties": {k: {"type": "string", "description": v} for k, v in fields.items()},
            "required": list(required),
        }
    return declared


COMPUTER_TOOLS: list[dict[str, Any]] = [
    _tool(
        "play_media",
        "Play music or video on his PC.",
        "query",
        query="what to play, with year and language words",
        kind="song, playlist or video",
    ),
    _tool(
        "control_media",
        "Control what is playing. 'Another one' is next.",
        "action",
        action="pause, resume, next, previous, volume, mute or status",
        value="volume: 0-100, up or down",
    ),
    _tool("open_app", "Open an app on his PC.", "app", app="app name"),
    _tool(
        "window",
        "Minimise, maximise, focus, snap or close an app's window.",
        "action",
        app="app name; empty for 'it'",
        action="minimise, maximise, restore, focus, snap_left, snap_right, move_monitor, close",
    ),
    _tool(
        "browse",
        "Your browser window: open a site, search, tabs, back, scroll, close.",
        "action",
        action="open, search, tabs, back, forward, reload, scroll or close",
        value="address, search words, scroll direction, or tab number ('close 2')",
    ),
    _tool(
        "find_file",
        "Find files on his PC, the largest ones, or disk space.",
        query="words of the name",
        type="image, video, audio, document or an extension",
        since="7d, 24h or a date",
        what="find (default), large or disk",
    ),
    _tool("computer_status", "His PC's load, or a screenshot.", what="system or screenshot"),
]
NAMES = frozenset(t["name"] for t in COMPUTER_TOOLS)
WHICH = {
    "type": "string",
    "description": "only when he names another computer: its name, e.g. mac, office",
}


def offered(tools: list[dict[str, Any]], *, others: bool) -> list[dict[str, Any]]:
    """The declarations, with "which computer" only while another one is paired."""
    if not others:
        return tools
    return [_with_computer(t) if t["name"] in NAMES else t for t in tools]


def _with_computer(tool: dict[str, Any]) -> dict[str, Any]:
    parameters = tool["parameters"]
    properties = {**parameters["properties"], "computer": WHICH}
    return {**tool, "parameters": {**parameters, "properties": properties}}


def _computer(args: Mapping[str, Any]) -> str:
    return str(args.get("computer") or "").strip()[:60]


def request_for(name: str, args: Mapping[str, Any]) -> tuple[str, dict[str, str]]:
    """The registered tool and inputs for one voice call; the service decides what may run."""
    given = {k: str(v).strip() for k, v in args.items() if v is not None and str(v).strip()}

    def only(*keys: str) -> dict[str, str]:
        return {k: given[k] for k in keys if k in given}

    if name == "play_media":
        return "media.play", only("query", "kind")
    if name == "control_media":
        return "media.control", only("action", "value")
    if name == "open_app":
        return "desktop.open", only("app")
    if name == "window":
        return "desktop.window", {"app": "", **only("app", "action")}
    if name == "browse":
        return _browse(given.get("action", "").lower(), given.get("value", ""))
    if name == "find_file":
        what = given.get("what", "").lower()
        if what == "large":
            return "files.large", {}
        if what == "disk":
            return "files.usage", {}
        return "files.find", only("query", "type", "since")
    shot = given.get("what", "").lower().startswith("screen")
    return ("system.screenshot" if shot else "system.info"), {}


def _browse(action: str, value: str) -> tuple[str, dict[str, str]]:
    if action == "open":
        return "browser.open", {"url": value}
    if action == "search":
        return "browser.search", {"query": value}
    if action in ("back", "forward", "reload"):
        return "browser.go", {"action": action}
    if action == "scroll":
        return "browser.scroll", {"direction": value.lower() or "down"}
    if action == "close":
        return "browser.close", {}
    words = value.lower().split()
    verb = next((w for w in words if w in ("list", "switch", "close")), "")
    number = next((w for w in words if w.isdigit()), "")
    inputs = {"action": verb or ("switch" if number else "list")}
    return "browser.tabs", {**inputs, "tab": number} if number else inputs


def target_of(name: str, args: Mapping[str, Any]) -> str:
    """What the call was about, for the last_action note ("another one", "close it")."""
    tool, inputs = request_for(name, args)
    words = [inputs.get(k, "") for k in ("action", "app", "query", "url", "direction", "value")]
    where = f" on {_computer(args)}" if _computer(args) else ""
    return (" ".join(w for w in words if w) or tool)[:80] + where


def act(api: ServiceApi, name: str, args: Mapping[str, Any]) -> Result:
    tool, inputs = request_for(name, args)
    body: dict[str, Any] = {"tool": tool, "inputs": inputs, "source": SOURCE}
    if _computer(args):  # found by name, allowed and approved by the service, as for his chat
        body["computer"] = _computer(args)
    try:
        answer = dict(api.post("/api/computer/act", body, ACT_TIMEOUT_S))
    except ServiceSlow:
        return unverified(state="still working", note="do not say it is done, or that it failed")
    except Refused as refusal:
        return failed(reason=str(refusal)[:200])
    except ServiceDown:
        return failed(reason="the service is not running")
    return result_of(answer)


def result_of(answer: Mapping[str, Any]) -> Result:
    status, evidence = str(answer.get("status", "")), str(answer.get("evidence", ""))
    took = round(int(answer.get("took_ms", 0)) / 1000, 1)
    if status == "done":
        return done(evidence=evidence, took_s=took)
    if status == "unverified":
        return unverified(evidence=evidence, took_s=took, note="not confirmed: do not say done")
    if status == "needs_approval":
        return unverified(
            state="needs his approval",
            note="say it needs approval in the app or on Telegram; a spoken yes does not count",
        )
    return failed(reason=evidence or "it was refused", took_s=took)


async def run(runner: ToolRunner, call: ToolCall) -> Result:
    """The result, or "starting" when it is slow; the real one then follows as a tool update."""
    api = runner.parts.tools.api
    task = asyncio.create_task(asyncio.to_thread(act, api, call.name, call.args))
    finished, _ = await asyncio.wait({task}, timeout=STARTING_S)
    if finished:
        return task.result()
    runner._track(asyncio.create_task(_follow(runner, call, task)))
    return unverified(state="starting", note=STARTING_NOTE)


async def _follow(runner: ToolRunner, call: ToolCall, task: asyncio.Task[Result]) -> None:
    result = await task
    status = str(result.get("status", ""))
    runner.parts.memory.acted(call.name, target_of(call.name, call.args), status)
    facts = ", ".join(f"{k}={v}" for k, v in result.items())
    text = f"(Tool update: {call.name} result: {facts}. Tell him now.)"
    await runner._deliver(text)


async def duck(api: ServiceApi, on: bool) -> None:
    """A talk opened or ended. Silent when there is no player or no service."""
    try:
        await asyncio.to_thread(api.post, "/api/computer/duck", {"on": on})
    except (ServiceDown, ValueError):
        log.debug("the volume was left as it is", exc_info=True)


@contextlib.asynccontextmanager
async def ducked(api: ServiceApi, wanted: bool) -> AsyncIterator[None]:
    """The player turned down for the length of a talk. Turning it down is never waited for
    before the talk starts, and a failure either way never reaches the talk."""
    if not wanted:
        yield
        return
    lowered = asyncio.create_task(duck(api, True))
    try:
        yield
    finally:
        with contextlib.suppress(Exception):
            await lowered
        with contextlib.suppress(Exception):
            await duck(api, False)


async def stop(api: ServiceApi) -> None:
    """His spoken emergency stop: the music pauses and a running browser call is cancelled."""
    try:
        await asyncio.to_thread(api.post, "/api/computer/stop", {})
    except (ServiceDown, ValueError):
        log.warning("could not stop the browser", exc_info=True)
