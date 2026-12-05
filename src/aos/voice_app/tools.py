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
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

TIMEOUT_S = 8.0
CHANNEL = "voice-app"
POLL_S = 2.0
ASK_LIMIT_S = 120.0
SLOW_S = 8.0
REPLY_CHARS = 1200
OPEN_STATES = frozenset(
    {"created", "assigned", "planning", "in_progress", "waiting_input", "under_review", "paused"}
)

Result = dict[str, Any]


class ServiceDown(RuntimeError):
    """The service did not answer; the team cannot be reached."""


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

    def _open(self, path: str, body: dict[str, Any] | None = None) -> bytes:
        headers = {"Accept": "application/json", "User-Agent": "aos-voice/1.0"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers |= {"Content-Type": "application/json", "Origin": self.base}
        request = urllib.request.Request(  # noqa: S310 - our own loopback service
            self.base + path, data=data, headers=headers, method="POST" if data else "GET"
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310
                return bytes(response.read())
        except urllib.error.HTTPError as refusal:
            detail = refusal.read().decode("utf-8", "replace")[:200]
            raise ServiceDown(f"HTTP {refusal.code}: {detail}") from refusal
        except (urllib.error.URLError, TimeoutError, OSError) as failure:
            raise ServiceDown("the service is not running") from failure

    def get(self, path: str) -> Any:
        return json.loads(self._open(path).decode("utf-8"))

    def post(self, path: str, body: dict[str, Any]) -> Any:
        return json.loads(self._open(path, body).decode("utf-8"))

    def power(self) -> str:
        return str(self.get("/api/system/power").get("state", "on"))

    def team(self) -> list[dict[str, Any]]:
        return list(self.get("/api/team").get("members", []))

    def member(self, key: str) -> dict[str, Any]:
        return dict(self.get(f"/api/team/{urllib.parse.quote(key)}"))

    def approvals(self) -> list[dict[str, Any]]:
        return list(self.get("/api/approvals").get("pending", []))

    def command(self, text: str) -> dict[str, Any]:
        return dict(self.post("/api/command", {"text": text, "voice": True, "channel": CHANNEL}))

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


@dataclass(frozen=True, slots=True)
class Started:
    job: str
    lines: str


@dataclass
class Clock:
    now: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


class Tools:
    """The four tools, each one plain call to the service."""

    def __init__(self, api: ServiceApi, clock: Clock | None = None) -> None:
        self.api = api
        self.clock = clock or Clock()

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

    def system_power(self) -> Result:
        try:
            return done(power=self.api.power())
        except ServiceDown:
            return failed(reason="the service is not running")
