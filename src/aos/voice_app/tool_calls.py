"""The live voice's tool calls, each one a call to the service, run without blocking the audio.

`ask_team` answers within 8 s when the member is quick. When not, it answers "still running"
(so the voice says, in a sentence, that the work is under way) and keeps polling; the real
reply is passed into the session as a tool update when it lands, or after two minutes a
"still running, I'll message you" line. The conversation stays open while a call is pending.
`stand_by` is not a service call: it starts do not disturb and closes the talk, with no result
sent back (so the model has nothing to answer); follow-ups that land then are held for later.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from aos.voice_app import activity as mark
from aos.voice_app import computer_tools, story_time
from aos.voice_app.activity import short
from aos.voice_app.live import ToolCall
from aos.voice_app.look import State
from aos.voice_app.standby import STAND_BY
from aos.voice_app.tools import (
    ASK_LIMIT_S,
    REMINDERS,
    SLOW_S,
    STILL_WORKING,
    WORKSPACE_NAMES,
    Result,
    ServiceDown,
    ServiceSlow,
    Tools,
    failed,
    reminder_request,
    reminder_saved,
    unverified,
    workspace_key,
)
from aos.voice_app.wake import CHIEF, find_member

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation

UNREACHABLE = "the team is unreachable: the service is not running"
SESSION_WAIT_S = 15.0
QUIT_SPEECH_S = 3.0
"""Time for "Shutting down, sir." to play before the service is told to stop."""
NOT_ON_A_CALL = (
    "shutting down is not possible on a phone call: tell him to use Quit in the app on his PC"
)
ASK_FIRST = 'not confirmed: ask him "Shut down everything, sir?" and call again only after his yes'


def target_of(args: dict[str, Any]) -> str:
    """What a tool was about, in a few words of his (for "close it", "do it again")."""
    keys = ("member", "request", "text", "query", "about")
    return short(" ".join(str(args[k]) for k in keys if args.get(k)), 80)


class ToolRunner:
    def __init__(self, conversation: Conversation) -> None:
        self.conversation = conversation
        self.parts = conversation.parts
        self.tasks: set[asyncio.Task[None]] = set()

    @property
    def busy(self) -> bool:
        return bool(self.tasks)

    def cancel(self) -> None:
        """Emergency stop: nothing more is waited for or delivered."""
        for task in list(self.tasks):
            task.cancel()

    def _track(self, task: asyncio.Task[None]) -> None:
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def start(self, call: ToolCall) -> None:
        if call.name == STAND_BY:
            args = ", ".join(str(v) for v in call.args.values())
            self.parts.activity.note(mark.CALL, f"{call.name}({short(args, 60)})")
            self.conversation.stand_by(call.args)
            return
        self._track(asyncio.create_task(self.run(call)))

    async def run(self, call: ToolCall) -> None:
        began = time.monotonic()
        args = ", ".join(str(v) for v in call.args.values())
        self.parts.activity.note(mark.CALL, f"{call.name}({short(args, 60)})")
        self.parts.view.show(State.THINKING, self.conversation.name)
        self.conversation.hint("executing")
        if call.name in computer_tools.NAMES:
            target = computer_tools.target_of(call.name, call.args)
        else:
            target = target_of(call.args)
        self.parts.memory.acted(call.name, target, "running")
        try:
            refused = self.parts.identity.refuses(call.name) if self.parts.identity else ""
            result = failed(reason=refused) if refused else await self.result(call)
        except Exception as failure:  # a tool must answer something, never hang the voice
            result = failed(reason=short(str(failure), 200))
        took = time.monotonic() - began
        self.parts.memory.acted(call.name, target, str(result.get("status", "")))
        self.parts.activity.note(
            mark.RESULT,
            f"{call.name} ({took:.1f} s) → {short(json.dumps(result, ensure_ascii=False))}",
        )
        session = self.conversation.session
        if session is not None and self.conversation.standing_by_at is None:
            aside = self.conversation.with_aside("")
            await session.send_tool_result(call, {**result, "aside": aside} if aside else result)

    async def result(self, call: ToolCall) -> Result:
        if call.name in computer_tools.NAMES:
            return await computer_tools.run(self, call)
        tools = self.parts.tools
        if call.name == "ask_team":
            return await self.ask_team(call.args)
        if call.name == "set_reminder":
            return await self.set_reminder(call.args)
        if call.name in {"remember", "recall"}:
            return await self.memory(call.name, call.args)
        if call.name == "team_hold":
            return await asyncio.to_thread(tools.team_hold, str(call.args.get("do", "")))
        if call.name == "quit_app":
            return await self.quit_app(call.args)
        if call.name == "plan_decision":
            if self.conversation.channel != "call" or self.conversation.member == "chief":
                return failed(reason="a decision can only be given on a call about a plan")
            args = call.args
            return await asyncio.to_thread(
                tools.plan_decision,
                self.conversation.member,
                str(args.get("decision", "")),
                str(args.get("note", "")),
                bool(args.get("confirmed", False)),
            )
        if call.name == "team_updates":
            args = call.args
            said = str(args.get("member", "")).strip()
            found = find_member(said.lower().split()[0], self.parts.people) if said else ""
            return await asyncio.to_thread(
                tools.team_updates,
                found or said,
                str(args.get("about", "")),
                str(args.get("workspace", "")),
            )
        simple = {
            "team_status": tools.team_status,
            "approvals_waiting": tools.approvals_waiting,
            "system_power": tools.system_power,
            story_time.NAME: lambda: story_time.run(self.conversation, call.args),
        }
        if call.name not in simple:
            return failed(reason=f"no tool named {call.name}")
        return await asyncio.to_thread(simple[call.name])

    async def memory(self, name: str, args: dict[str, Any]) -> Result:
        """remember / recall: the owner's memory in the service (Personal unless named)."""
        tools = self.parts.tools
        workspace = str(args.get("workspace", ""))
        if name == "remember":
            text, kind = str(args.get("text", "")), str(args.get("kind", ""))
            return await asyncio.to_thread(tools.remember, text, kind, workspace)
        return await asyncio.to_thread(tools.recall, str(args.get("query", "")), workspace)

    async def quit_app(self, args: dict[str, Any]) -> Result:
        """Never on a Telegram call, never unconfirmed; the goodbye plays first."""
        if self.conversation.channel == "call":
            return failed(reason=NOT_ON_A_CALL)
        if args.get("confirmed") is not True:
            return failed(reason=ASK_FIRST)
        await asyncio.sleep(QUIT_SPEECH_S)
        return await asyncio.to_thread(self.parts.tools.quit_app)

    def member_of(self, said: str) -> str:
        word = said.strip().lower().split()[0] if said.strip() else ""
        keys = {p.key for p in self.parts.people}
        if word in keys:
            return word
        return find_member(word, self.parts.people) or CHIEF

    async def set_reminder(self, args: dict[str, Any]) -> Result:
        """Saved directly by the service; wording it cannot read goes to the assistant, and
        is then done only when her reply confirms the saved item."""
        text = str(args.get("text", "")).strip()
        when = str(args.get("when", "")).strip()
        if not (text and when):
            return failed(reason="the reminder needs both what and when")
        call = args.get("call") is True
        saved = await asyncio.to_thread(self.parts.tools.remind, text, when, call)
        if saved is not None:
            return saved
        request = {"member": REMINDERS, "request": reminder_request(text, when)}
        return await self.ask_team(request, tool="set_reminder", check=reminder_saved)

    async def ask_team(
        self,
        args: dict[str, Any],
        tool: str = "ask_team",
        check: Callable[[Result], Result] | None = None,
    ) -> Result:
        member = self.member_of(str(args.get("member", "")))
        request = str(args.get("request", "")).strip()
        if not request:
            return failed(reason="no request was given")
        space = WORKSPACE_NAMES.get(workspace_key(str(args.get("workspace", ""))), "")
        if space and space.lower() not in request.lower():
            request = f"{request} (for {space})"
        tools: Tools = self.parts.tools
        try:
            started = await asyncio.to_thread(tools.start_job, member, request)
            if not started.job:
                return Tools.answered(started)
            result = await asyncio.to_thread(tools.wait_job, member, started.job, SLOW_S)
        except ServiceSlow:
            return unverified(state="still working", note=STILL_WORKING)
        except ServiceDown:
            return failed(reason=UNREACHABLE)
        if result.get("state") != "still running":
            return check(result) if check else result
        self.parts.memory.promise(started.job, member, request)
        self._track(asyncio.create_task(self.follow_up(member, started.job, tool, check)))
        return unverified(
            state="still running",
            job=started.job,
            note="say in one short sentence that it is under way; the reply follows",
        )

    async def follow_up(
        self,
        member: str,
        job: str,
        tool: str = "ask_team",
        check: Callable[[Result], Result] | None = None,
    ) -> None:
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
            if check:
                result = check(result)
            facts = ", ".join(f"{k}={v}" for k, v in result.items())
            text = f"(Tool update: {tool} result from {name}: {facts}. Tell him now.)"
        self.parts.activity.note(mark.RESULT, f"{tool} follow-up → {short(text)}")
        engine = self.conversation.engine
        if engine.quiet is not None:  # do not disturb: told when it ends
            engine.hold(text, job if result.get("state") != "still running" else "")
            return
        delivered = await self._deliver(text)
        if delivered and result.get("state") != "still running":
            self.parts.memory.settle(job)  # told; otherwise the next session's recap says it

    async def _deliver(self, text: str) -> bool:
        """Into the current session; a reconnect in progress is waited out briefly."""
        stop = time.monotonic() + SESSION_WAIT_S
        while self.conversation.session is None and time.monotonic() < stop:
            await asyncio.sleep(0.2)
        if self.conversation.engine.quiet is not None or self.conversation.withheld():
            self.conversation.engine.hold(text)
            return False
        if self.conversation.session is None:
            return False
        await self.conversation.send_text(text)
        return True
