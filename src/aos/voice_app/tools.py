"""The running service's local HTTP API, and the tools the live voice may call.

Standard library only. Every change goes through the same loopback guard as the browser
interface (an Origin of the interface itself), so the service applies its own permissions.
Team requests are sent as "@<member> <request>": that form always reaches the member as
free text, so nothing said by voice can be taken as "approve", "publish" or another command.

Tool results are facts, in English: a `status` of done, unverified or failed plus short
key=value fields. The voice says them in the owner's language and never reads them raw.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

TIMEOUT_S = 8.0
COMMAND_TIMEOUT_S = 60.0
"""Handing a request to a member runs a model; fallbacks can take tens of seconds."""
CHANNEL = "voice-app"
POLL_S = 2.0
ASK_LIMIT_S = 120.0
SLOW_S = 8.0
REPLY_CHARS = 1200
UPDATE_ITEMS = 6
MIN_WORD = 3
HOUR_MIN = 60
TWO_DAYS_H = 48
RESULT_CHARS = 260
WORKSPACE_NAMES = {"ghumr": "GHUMR", "bazaar": "GHUMR Bazaar", "railzy": "Railzy"}
OPEN_STATES = frozenset(
    {"created", "assigned", "planning", "in_progress", "waiting_input", "under_review", "paused"}
)

Result = dict[str, Any]

PERSONAL = "personal"
"""The workspace for his own life: routine, people, preferences, what he asks to keep."""
MEMORY_KINDS = frozenset({"fact", "preference", "note", "task", "decision"})
MEMORY_CHARS = 1000
RECALL_LIMIT = 8

REMINDERS = "assistant"
# Her reply confirms a saved item only when it says so, names a time, and asks nothing back.
_SAVED = re.compile(r"\b(saved|set|added|scheduled|created)\b", re.IGNORECASE)
_A_TIME = re.compile(r"\b\d{1,2}([:.]\d{2})?\s*(am|pm)\b|\b\d{1,2}[:.]\d{2}\b", re.IGNORECASE)
_NOT_SAVED = re.compile(r"\b(not|cannot|failed|unable|already passed)\b|n't\b|\?", re.IGNORECASE)


def reminder_request(text: str, when: str) -> str:
    """The instruction to the assistant: one reminder, saved exactly, confirmed with its time."""
    return (
        f"Create this reminder exactly: {text.strip()} at {when.strip()} (owner's local time, "
        "IST). Use routine.add with deliver=call if he asked to be called or woken, else "
        "deliver=voice. Reply in English with the exact saved time and date."
    )


def reminder_saved(result: Result) -> Result:
    """Done only when her reply confirms a saved item; anything else is unverified."""
    if result.get("status") == "failed":  # her model can fail after the item was saved
        return {**result, "note": "it may still have been saved: he can check the Alarms page"}
    if result.get("status") != "done":
        return result
    reply = str(result.get("reply", ""))
    if _SAVED.search(reply) and _A_TIME.search(reply) and not _NOT_SAVED.search(reply):
        return result
    return unverified(
        job=result.get("job", ""),
        reply=reply,
        note="her reply does not confirm a saved reminder: do not say it is set",
    )


class ServiceDown(RuntimeError):
    """The service did not answer; the team cannot be reached."""


class ServiceSlow(ServiceDown):
    """The service is up but did not answer in time: the request is most likely still running."""


class Refused(ServiceDown):
    """The service is up and answered no (a 4xx): the message says why."""


STILL_WORKING = (
    "the team is still working on it; the answer will land in the chat thread, "
    "say you will update him when it arrives - do not say anything failed or is down"
)


def done(**facts: Any) -> Result:
    return {"status": "done", **facts}


def unverified(**facts: Any) -> Result:
    return {"status": "unverified", **facts}


def failed(**facts: Any) -> Result:
    return {"status": "failed", **facts}


class ServiceApi:
    def __init__(self, base: str, timeout: float = TIMEOUT_S) -> None:
        self.base = base.rstrip("/")
        self._timeout = timeout

    def _open(
        self, path: str, body: dict[str, Any] | None = None, timeout: float | None = None
    ) -> bytes:
        headers = {"Accept": "application/json", "User-Agent": "aos-voice/1.0"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers |= {"Content-Type": "application/json", "Origin": self.base}
        request = urllib.request.Request(  # noqa: S310 - our own loopback service
            self.base + path, data=data, headers=headers, method="POST" if data else "GET"
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self._timeout) as response:  # noqa: S310
                return bytes(response.read())
        except urllib.error.HTTPError as refusal:
            detail = refusal.read().decode("utf-8", "replace")[:200]
            kind = Refused if 400 <= refusal.code < 500 else ServiceDown  # noqa: PLR2004
            raise kind(f"HTTP {refusal.code}: {detail}") from refusal
        except TimeoutError as failure:
            raise ServiceSlow("the service is slow to answer") from failure
        except (urllib.error.URLError, OSError) as failure:
            if isinstance(getattr(failure, "reason", None), TimeoutError):
                raise ServiceSlow("the service is slow to answer") from failure
            raise ServiceDown("the service is not running") from failure

    def get(self, path: str) -> Any:
        return json.loads(self._open(path).decode("utf-8"))

    def post(self, path: str, body: dict[str, Any], timeout: float | None = None) -> Any:
        return json.loads(self._open(path, body, timeout).decode("utf-8"))

    def power(self) -> str:
        return str(self.get("/api/system/power").get("state", "on"))

    def power_off(self) -> None:
        """The header switch's "off"; turning it on again is done by hand."""
        self.post("/api/system/power", {"state": "off"})

    def team(self) -> list[dict[str, Any]]:
        return list(self.get("/api/team").get("members", []))

    def member(self, key: str) -> dict[str, Any]:
        return dict(self.get(f"/api/team/{urllib.parse.quote(key)}"))

    def board(self, project: str = "") -> dict[str, Any]:
        query = f"?project={urllib.parse.quote(project)}" if project else ""
        return dict(self.get(f"/api/tasks/board{query}"))

    def approvals(self) -> list[dict[str, Any]]:
        return list(self.get("/api/approvals").get("pending", []))

    def command(self, text: str) -> dict[str, Any]:
        body = {"text": text, "voice": True, "channel": CHANNEL}
        return dict(self.post("/api/command", body, COMMAND_TIMEOUT_S))

    def job(self, job_id: str) -> dict[str, Any]:
        return dict(self.get(f"/api/tasks/job/{urllib.parse.quote(job_id)}"))

    def reply_to(self, member: str, job_id: str) -> str:
        """The member's message in their thread for that job, if it has landed."""
        query = urllib.parse.urlencode({"member": member, "limit": 30})
        messages = self.get(f"/api/conversation?{query}").get("messages", [])
        for message in reversed(messages):
            if message.get("job") == job_id and message.get("speaker") != "you":
                return str(message.get("text", ""))
        return ""

    def speak(self, text: str, voice: str = "") -> bytes:
        """Spoken by the service's own voice engine (ElevenLabs first); WAV bytes."""
        return self._open("/api/voice/speak", {"text": text[:900], "voice": voice})

    def member_voices(self) -> dict[str, str]:
        return dict(self.get("/api/voice/profile").get("members", {}))

    def quit(self) -> str:
        """Stop the whole service (the app's Quit); the reply comes before it goes."""
        body = {"confirm": True, "source": "voice"}
        return str(self.post("/api/system/quit", body).get("message", ""))

    def remind(self, text: str, when: str, call: bool) -> dict[str, Any]:
        """Save a reminder in his own words, with no model involved."""
        body = {"text": text, "when": when, "call": call}
        return dict(self.post("/api/reminders/spoken", body))

    def alarms(self) -> dict[str, Any]:
        return dict(self.get("/api/alarms"))

    def memories(self, workspace: str, query: str = "", limit: int = 10) -> list[dict[str, Any]]:
        """A workspace's memory: entries matching the query, or pinned then newest."""
        params = urllib.parse.urlencode({"q": query, "limit": limit})
        path = f"/api/workspaces/{urllib.parse.quote(workspace)}/memory?{params}"
        return list(self.get(path).get("entries", []))

    def remember(self, workspace: str, text: str, kind: str) -> str:
        path = f"/api/workspaces/{urllib.parse.quote(workspace)}/memory"
        return str(self.post(path, {"text": text, "kind": kind}).get("message", ""))


@dataclass(frozen=True, slots=True)
class Started:
    job: str
    lines: str


@dataclass
class Clock:
    now: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


class Tools:
    """The tools, each one plain call to the service."""

    def __init__(self, api: ServiceApi, clock: Clock | None = None) -> None:
        self.api = api
        self.clock = clock or Clock()

    def remind(self, text: str, when: str, call: bool) -> Result | None:
        """Saved directly by the service; None when the wording needs the assistant."""
        try:
            answer = self.api.remind(text, when, call)
        except ServiceSlow:
            return unverified(note="the service is slow: do not say it is set, or that it failed")
        except Refused as refusal:
            return failed(reason=str(refusal)[:200])
        except ServiceDown:
            return failed(reason="the service is not running")
        if answer.get("ok"):
            facts = {"saved": str(answer.get("item", ""))}
            if answer.get("already"):
                facts["already"] = "it was already set; nothing was added"
            if answer.get("note"):
                facts["note"] = str(answer["note"])
            return done(**facts)
        if answer.get("understood"):
            return failed(reason=str(answer.get("message", "refused")))
        return None

    def start_job(self, member: str, request: str) -> Started:
        answer = self.api.command(f"@{member} {request.strip()}")
        lines = " ".join(str(x) for x in answer.get("lines", []))
        return Started(job=str(answer.get("job", "")), lines=lines)

    def wait_job(self, member: str, job_id: str, limit_s: float) -> Result:
        """Poll until the job leaves the open states or `limit_s` passes."""
        stop = self.clock.now() + limit_s
        while True:
            job = self.api.job(job_id)
            state = str(job.get("status", ""))
            if state not in OPEN_STATES:
                return self._finished(member, job_id, state, str(job.get("result", "")))
            if self.clock.now() >= stop:
                return unverified(state="still running", job=job_id)
            self.clock.sleep(POLL_S)

    def _finished(self, member: str, job_id: str, state: str, result: str) -> Result:
        if state == "waiting_approval":
            return unverified(state="waiting on the owner's approval in the app", job=job_id)
        if state != "completed":
            return failed(state=state or "unknown", job=job_id, reason=result[:300])
        reply = self.api.reply_to(member, job_id) or result
        return done(job=job_id, reply=reply[:REPLY_CHARS])

    def ask_team(self, member: str, request: str, limit_s: float = ASK_LIMIT_S) -> Result:
        """Start the job and wait for its reply; the whole call, for the fallback path."""
        try:
            started = self.start_job(member, request)
            if not started.job:
                return self.answered(started)
            return self.wait_job(member, started.job, limit_s)
        except ServiceSlow:
            return unverified(state="still working", note=STILL_WORKING)
        except ServiceDown:
            return failed(reason="the team is unreachable: the service is not running")

    @staticmethod
    def answered(started: Started) -> Result:
        """The service answered at once without starting a job (a question back, or off)."""
        if not started.lines:
            return failed(reason="the request was not taken")
        return unverified(reply=started.lines[:REPLY_CHARS], note="no job was started")

    def team_status(self) -> Result:
        try:
            members = self.api.team()
        except ServiceDown:
            return failed(reason="the team is unreachable: the service is not running")
        facts = {}
        for m in members:
            current = m.get("current") or {}
            doing = m.get("doing") or current.get("title") or "nothing"
            facts[str(m.get("key"))] = f"{m.get('name')}: {m.get('state', 'idle')}, {doing}"[:160]
        return done(**facts)

    def team_updates(self, member: str = "", about: str = "", workspace: str = "") -> Result:
        """Open and recently finished work from the task board, with results: no one is asked."""
        try:
            board = self.api.board(workspace_key(workspace))
        except ServiceDown:
            return failed(reason="the service is not running")
        jobs = [j for j in board.get("jobs", []) if _is_member(j, member)]
        words = [w for w in re.findall(r"\w+", about.lower()) if len(w) >= MIN_WORD]
        if words:
            hits = [j for j in jobs if any(w in _job_text(j) for w in words)]
            jobs = hits or jobs
        now = time.time()
        running = [_job_line(j, now) for j in jobs if j.get("open")][:UPDATE_ITEMS]
        finished = [j for j in jobs if not j.get("open")]
        finished.sort(key=lambda j: str(j.get("finished_at") or ""), reverse=True)
        recent = [_job_line(j, now, result=True) for j in finished[:UPDATE_ITEMS]]
        return done(
            running="; ".join(running) or "nothing running",
            finished=" | ".join(recent) or "nothing finished yet",
            note="times are how long ago; answer from these facts now, do not ask anyone",
        )

    def approvals_waiting(self) -> Result:
        try:
            pending = self.api.approvals()
        except ServiceDown:
            return failed(reason="the service is not running")
        items = [f"{p.get('action', '')} ({p.get('left_minutes', '?')} min left)" for p in pending]
        return done(
            count=len(items),
            items="; ".join(items[:5]) or "none",
            note="approving is only possible in the app, never by voice",
        )

    def plan_decision(self, member: str, decision: str, note: str, confirmed: bool) -> Result:
        """His spoken decision on a member's plan or idea; the service checks it and, for a
        yes, insists on the read-back and his confirmation before it counts."""
        try:
            answer = self.api.post(
                "/api/growth/spoken-decision",
                {"member": member, "decision": decision, "note": note, "confirmed": confirmed},
            )
        except ServiceDown:
            return failed(reason="the service is not running")
        except (urllib.error.URLError, ValueError, OSError) as failure:
            return failed(reason=f"could not record it: {failure}")
        return (
            done(**{k: v for k, v in dict(answer).items() if k != "ok"})
            if answer.get("ok")
            else failed(reason=str(answer.get("message", "refused")))
        )

    def system_power(self) -> Result:
        try:
            return done(power=self.api.power())
        except ServiceDown:
            return failed(reason="the service is not running")

    def team_hold(self, do: str) -> Result:
        if do not in {"pause", "resume"}:
            return failed(reason="say pause or resume")
        try:
            state = self.api.post("/api/talking", {"do": do})
        except (ServiceDown, Refused) as failure:
            return failed(reason=str(failure)[:200])
        return done(team=str(state.get("text", "")))

    def quit_app(self) -> Result:
        """Everything stops a moment after this answers; there is nothing left to say."""
        try:
            self.api.quit()
        except ServiceDown as failure:
            return failed(reason=str(failure)[:200])
        return done(note="the service is shutting down now; say nothing more")

    def remember(self, text: str, kind: str = "", workspace: str = "") -> Result:
        """Saved in a workspace's memory (Personal unless named), as the owner's own words."""
        body = " ".join(text.split())[:MEMORY_CHARS]
        if not body:
            return failed(reason="nothing to remember was given")
        space = workspace.strip().lower() or PERSONAL
        sort = kind.strip().lower() if kind.strip().lower() in MEMORY_KINDS else "fact"
        try:
            self.api.remember(space, body, sort)
        except Refused as refusal:
            if "already remembered" in str(refusal):
                return done(saved=body, note="it was already remembered")
            return failed(reason=str(refusal)[:200])
        except ServiceDown:
            return failed(reason="the memory is unreachable: the service is not running")
        return done(saved=body, workspace=space)

    def recall(self, query: str = "", workspace: str = "") -> Result:
        """What was remembered: matches for the query, else the newest notes."""
        space = workspace.strip().lower() or PERSONAL
        note = ""
        try:
            found = self.api.memories(space, query.strip(), RECALL_LIMIT)
            if not found and query.strip():
                found = self.api.memories(space, "", RECALL_LIMIT)
                note = "nothing matched; these are the newest notes"
        except Refused as refusal:
            return failed(reason=str(refusal)[:200])
        except ServiceDown:
            return failed(reason="the memory is unreachable: the service is not running")
        lines = [f"{e.get('text', '')} ({str(e.get('created_at', ''))[:10]})" for e in found]
        facts: Result = {"count": len(lines), "entries": "; ".join(lines) or "nothing remembered"}
        return done(**facts, note=note) if note else done(**facts)


def workspace_key(said: str) -> str:
    """ghumr, bazaar or railzy from how he named it; empty for every workspace."""
    text = said.strip().lower()
    if not text or text in {"all", "every", "everything"}:
        return ""
    if "bazaar" in text or "bazar" in text:
        return "bazaar"
    if "rail" in text:
        return "railzy"
    return "ghumr" if re.search(r"g\w*m\w*r|घ", text) else (text if text in WORKSPACE_NAMES else "")


def _is_member(job: dict[str, Any], said: str) -> bool:
    if not said:
        return True
    text = said.strip().lower()
    fields = (job.get("member"), job.get("member_name"))
    return any(text == str(f).lower() or text in str(f).lower() for f in fields if f)


def _job_text(job: dict[str, Any]) -> str:
    return " ".join(str(job.get(k) or "") for k in ("title", "brief", "result", "project")).lower()


def _ago(stamp: str, now: float) -> str:
    try:
        then = datetime.fromisoformat(stamp).timestamp()
    except ValueError:
        return ""
    minutes = max(0, int((now - then) // HOUR_MIN))
    if minutes < HOUR_MIN:
        return f"{minutes} min ago"
    hours = minutes // HOUR_MIN
    return f"{hours} h ago" if hours < TWO_DAYS_H else f"{hours // 24} days ago"


def _job_line(job: dict[str, Any], now: float, *, result: bool = False) -> str:
    who = str(job.get("member_name") or job.get("member") or "someone").split()[0]
    space = job.get("project_name") or "general"
    line = f"{who} [{space}]: {job.get('title', '')} ({job.get('status', '')}"
    when = _ago(str(job.get("finished_at") or job.get("started_at") or ""), now)
    line += f", {when})" if when else ")"
    if result and job.get("result"):
        line += f" -> {str(job['result'])[:RESULT_CHARS]}"
    return line
