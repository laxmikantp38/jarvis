"""The voice's side of the companion: her manner in a live talk, and the greeting on return.

`Parts.speaker_is_owner` says whether the person talking may be the owner: the speaker check
(`wiring.build`) makes it False once it heard somebody else, and she is Professional until that
changes. Not checked is not the same as unknown: she stays as she is. A change during a talk
comes through `speaker_moved(engine)`.

The greeting is off unless he turns it on. It has no worker of its own: the mic's chunks tick
it, and it looks at the computer's idle time every few seconds.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from aos.app.system.presence import idle_seconds
from aos.common.timeutil import utc_now
from aos.domain.notification.policy import TimeWindow
from aos.domain.team.companion import AWAY_S, RETURNED_S, Mode, speaking_style
from aos.domain.team.introduction import introduces_as
from aos.domain.team.members import ASSISTANT, CHIEF
from aos.voice_app.tools import ServiceDown
from aos.voice_app.wake import Wake

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation
    from aos.voice_app.engine import Engine

TICK_EVERY_S = 10.0
HER_NAME = "mona"


# --------------------------------------------------------------------------- in a talk


def addition(conversation: Conversation) -> str:
    """Added to the live instruction: how the member sounds, and for her how she talks now."""
    lines = [speaking_style(conversation.member)]
    if conversation.member == ASSISTANT:
        _switch(conversation, conversation.unanswered)  # a transcribed wake carries the words
        owner = conversation.parts.speaker_is_owner()
        conversation.spoken_as = _mode(conversation, owner)
        conversation.mode_note = ""  # this instruction already says it
        lines.append(_manner(conversation, owner))
    elif conversation.member == CHIEF:
        lines.append(introduces_as(conversation.parts.name).strip())
    return "\n\n".join(line for line in lines if line)


def voice_for(conversation: Conversation) -> str:
    """The live voice: her pick from the settings page, else the configured one."""
    picked = ""
    if conversation.member == ASSISTANT:
        picked = str(conversation.parts.companion.settings()["voice"])
    return picked or conversation.parts.settings.voices.get(conversation.member, "")


def finished(conversation: Conversation, heard: str, said: str) -> None:
    """One turn done: a mode he asked for, and what she said (not to be said the same again)."""
    _switch(conversation, heard)
    if said and conversation.member == ASSISTANT:
        conversation.parts.companion.replied(said)


async def speaker_changed(conversation: Conversation) -> None:
    """Who is talking changed mid-talk: she is told with his next words, not at once, when
    that changes her manner (a note of its own could make her speak)."""
    if conversation.member != ASSISTANT:
        return
    owner = conversation.parts.speaker_is_owner()
    mode = _mode(conversation, owner)
    if mode == conversation.spoken_as:
        return
    conversation.spoken_as = mode
    conversation.mode_note = (
        "(System note, not from him; do not reply to it or mention it. From now on: "
        f"{_manner(conversation, owner)})"
    )


def speaker_moved(engine: Engine) -> None:
    """For speaker recognition, from any thread: the speaker changed during a talk."""
    loop, talk = engine.loop, engine.current
    if loop is not None and talk is not None and not loop.is_closed():
        asyncio.run_coroutine_threadsafe(speaker_changed(talk), loop)


def _manner(conversation: Conversation, owner: bool) -> str:
    return conversation.parts.companion.manner(
        on_call=conversation.channel == "call",
        owner_speaking=owner,
        private=not conversation.withheld(),
    )


def _mode(conversation: Conversation, owner: bool) -> Mode:
    return conversation.parts.companion.effective(
        on_call=conversation.channel == "call", owner_speaking=owner
    )


def _switch(conversation: Conversation, heard: str) -> None:
    """Only he switches, and only her: she is being talked to, or is named."""
    parts = conversation.parts
    if not heard or not parts.speaker_is_owner():
        return
    if conversation.member != ASSISTANT and HER_NAME not in heard.lower():
        return
    words = " ".join(w for w in heard.split() if w.strip(",.!?").lower() != parts.name.lower())
    done = parts.companion.heard(words, HER_NAME)
    if done:
        parts.activity.note("MODE", f"Companion: {done.replace('_', ' ')}")


# --------------------------------------------------------------------------- the greeting


class Greeter:
    """Once, when he is back after a long break in the day. `tick` is cheap and safe to call
    from the audio thread; it only says when, `opening` gives her the facts to say it with."""

    def __init__(
        self,
        engine: Engine,
        idle: Callable[[], float | None] = idle_seconds,
        clock: Callable[[], float] = time.time,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self.engine = engine
        self._idle, self._clock, self._now = idle, clock, now
        self._ticked = clock()
        self.away_s = 0.0
        self.camera_owner_seen: Callable[[], bool] | None = None
        """Hook for a camera greeting (off; see `camera_greeting_allowed`). Never called."""

    def tick(self) -> None:
        now = self._clock()
        gap = now - self._ticked
        if gap < TICK_EVERY_S:
            return
        self._ticked = now
        if not self.engine.parts.companion.settings()["greetings"]:
            self.away_s = 0.0
            return
        idle = self._idle()
        if idle is None:
            return
        if gap >= AWAY_S:  # the computer slept, or the mic was closed that long
            self.away_s = max(self.away_s, gap)
        if idle >= AWAY_S:
            self.away_s = max(self.away_s, idle)
            return
        if self.away_s and idle < RETURNED_S:
            away, self.away_s = self.away_s, 0.0  # once per return, allowed or not
            if self.allowed():
                self.engine.greet(f"he is back after about {_span(away)} away")

    def allowed(self) -> bool:
        """Never in quiet hours, do not disturb, a talk, a call, quiet mode or while muted."""
        engine = self.engine
        chosen = engine.parts.companion.settings()
        if engine.muted or engine.talking or engine.quiet is not None or engine.night():
            return False
        if chosen["mode"] == Mode.QUIET.value:
            return False
        try:
            local = self._now().astimezone(ZoneInfo(engine.parts.zone))
            return TimeWindow.parse(chosen["greet_hours"]).contains(local.time())
        except (ValueError, KeyError):
            return False


def _span(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes} minutes" if minutes < 90 else f"{round(minutes / 60)} hours"  # noqa: PLR2004


async def opening(engine: Engine, why: str) -> str:
    """What she is told when she speaks first: the facts, and no words to say."""
    return await asyncio.to_thread(_facts, engine, why)


def _facts(engine: Engine, why: str) -> str:
    parts = engine.parts
    try:
        local = utc_now().astimezone(ZoneInfo(parts.zone))
    except (ValueError, KeyError):
        local = utc_now()
    facts = [f"It is {local:%A}, {local:%H:%M}."]
    held = parts.identity is not None and parts.identity.withholds_private()
    turns = [] if held else parts.memory.turns()
    if turns:
        since = utc_now() - datetime.fromisoformat(turns[-1]["at"])
        facts.append(f"You last talked about {_span(since.total_seconds())} ago.")
    if not held:
        upcoming = _next_reminder(parts.tools.api)
        facts.append(f"Next on his day: {upcoming}." if upcoming else "Nothing is coming up.")
    return (
        f"(System note, not from him: {why}. {' '.join(facts)} Speak first, in your own words, "
        "one or two short sentences; no stock phrases, and do not read this note out.)"
    )


def _next_reminder(api: Any) -> str:
    try:
        found = api.alarms().get("alarms", [])
    except (ServiceDown, AttributeError, OSError, ValueError):
        return ""
    due = sorted(
        (str(a["next_due_at"]), f"{a.get('title', '')} at {a.get('next_local', '')}")
        for a in found
        if a.get("enabled") and a.get("next_due_at")
    )
    return due[0][1] if due else ""


def greeting_wake(why: str) -> Wake:
    return Wake(ASSISTANT, "", greeting=why)
