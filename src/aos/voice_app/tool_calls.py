"""The live voice's tool calls, each one a call to the service, run without blocking the audio.

`ask_team` answers within 8 s when the member is quick. When not, it answers "still running"
(so the voice says, in a sentence, that the work is under way) and keeps polling; the real
reply is passed into the session as a tool update when it lands, or after two minutes a
"still running, I'll message you" line. The conversation stays open while a call is pending.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any

from aos.voice_app import activity as mark
from aos.voice_app.activity import short
from aos.voice_app.live import ToolCall
from aos.voice_app.look import State
from aos.voice_app.tools import ASK_LIMIT_S, SLOW_S, Result, ServiceDown, Tools, failed, unverified
from aos.voice_app.wake import CHIEF, find_member

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation

UNREACHABLE = "the team is unreachable: the service is not running"
SESSION_WAIT_S = 15.0


class ToolRunner:
    def __init__(self, conversation: Conversation) -> None:
        self.conversation = conversation
        self.parts = conversation.parts
        self.tasks: set[asyncio.Task[None]] = set()

    @property
    def busy(self) -> bool:
        return bool(self.tasks)

    def _track(self, task: asyncio.Task[None]) -> None:
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def start(self, call: ToolCall) -> None:
        self._track(asyncio.create_task(self.run(call)))

    async def run(self, call: ToolCall) -> None:
        began = time.monotonic()
        args = ", ".join(str(v) for v in call.args.values())
        self.parts.activity.note(mark.CALL, f"{call.name}({short(args, 60)})")
        self.parts.view.show(State.THINKING, self.conversation.name)
        try:
            result = await self.result(call)
        except Exception as failure:  # a tool must answer something, never hang the voice
            result = failed(reason=short(str(failure), 200))
        took = time.monotonic() - began
        self.parts.activity.note(
            mark.RESULT,
            f"{call.name} ({took:.1f} s) → {short(json.dumps(result, ensure_ascii=False))}",
        )
        session = self.conversation.session
        if session is not None:
            await session.send_tool_result(call, result)

    async def result(self, call: ToolCall) -> Result:
        tools = self.parts.tools
        if call.name == "ask_team":
            return await self.ask_team(call.args)
        simple = {
            "team_status": tools.team_status,
            "approvals_waiting": tools.approvals_waiting,
            "system_power": tools.system_power,
        }
        if call.name not in simple:
            return failed(reason=f"no tool named {call.name}")
        return await asyncio.to_thread(simple[call.name])

    def member_of(self, said: str) -> str:
        word = said.strip().lower().split()[0] if said.strip() else ""
        keys = {p.key for p in self.parts.people}
        if word in keys:
            return word
        return find_member(word, self.parts.people) or CHIEF

    async def ask_team(self, args: dict[str, Any]) -> Result:
        member = self.member_of(str(args.get("member", "")))
        request = str(args.get("request", "")).strip()
        if not request:
            return failed(reason="no request was given")
        tools: Tools = self.parts.tools
        try:
            started = await asyncio.to_thread(tools.start_job, member, request)
            if not started.job:
                return Tools.answered(started)
            result = await asyncio.to_thread(tools.wait_job, member, started.job, SLOW_S)
        except ServiceDown:
            return failed(reason=UNREACHABLE)
        if result.get("state") != "still running":
            return result
        self._track(asyncio.create_task(self.follow_up(member, started.job)))
        return unverified(
            state="still running",
            job=started.job,
            note="say in one short sentence that it is under way; the reply follows",
        )

    async def follow_up(self, member: str, job: str) -> None:
        tools: Tools = self.parts.tools
        name = self.conversation.engine.display(member)
        try:
            result = await asyncio.to_thread(tools.wait_job, member, job, ASK_LIMIT_S - SLOW_S)
        except ServiceDown:
            result = failed(reason=UNREACHABLE)
        if result.get("state") == "still running":
            text = (
                f"(Tool update: {name}'s work is still running after two minutes. Tell him it "
                "is still running and that you will message him when it is done.)"
            )
        else:
            facts = ", ".join(f"{k}={v}" for k, v in result.items())
            text = f"(Tool update: ask_team result from {name}: {facts}. Tell him now.)"
        self.parts.activity.note(mark.RESULT, f"ask_team follow-up → {short(text)}")
        await self._deliver(text)

    async def _deliver(self, text: str) -> None:
        """Into the current session; a reconnect in progress is waited out briefly."""
        stop = time.monotonic() + SESSION_WAIT_S
        while self.conversation.session is None and time.monotonic() < stop:
            await asyncio.sleep(0.2)
        await self.conversation.send_text(text)
