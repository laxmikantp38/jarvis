"""One live conversation with one member, from the wake word until it goes quiet.

The session exists only here. Mic chunks go straight in (no wake word for follow-ups), held
back by the echo gate while the voice plays. Drops and time limits reconnect with the
in-memory resumption handle; three failures in a row fall back, for that turn, to the team's
own path (the transcript to `/api/command`, the reply spoken by the service's voice).

On the desk, sound alone never keeps a talk open (a call or a room is loud): only being
answered does, so speech the voice stays silent on lets it close. `stand_by` ends the talk at
once, after at most the short acknowledgement already on its way. What happens on the mic side
(being talked over, stop words, going quiet) is `listening`.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from aos.app.team.facts import live_block
from aos.voice_app import activity as mark
from aos.voice_app import computer_tools, eyes, local_wake, manner, stopwords, story_time
from aos.voice_app.activity import short
from aos.voice_app.listening import TURN_GRACE_S, Listening
from aos.voice_app.live import (
    AudioOut,
    Event,
    GoAway,
    HeardText,
    Interrupted,
    Resumable,
    SaidText,
    Session,
    Setup,
    ToolCall,
    TurnComplete,
    close_code,
    refused_handle,
    refused_option,
    voice_or_default,
)
from aos.voice_app.look import State
from aos.voice_app.memory import OWNER, RecapSources, recap
from aos.voice_app.persona import TOOLS, greeting_turn, instruction
from aos.voice_app.tool_calls import ToolRunner
from aos.voice_app.tools import ServiceDown
from aos.voice_app.turns import Quiet, Reconnect, Switch, Turn
from aos.voice_app.wake import Wake

if TYPE_CHECKING:
    from aos.voice_app.engine import Engine

__all__ = ["TURN_GRACE_S", "Conversation"]

MAX_FAILURES = 3
FIRST_BACKOFF_S = 3.0
MAX_BACKOFF_S = 60.0
WATCHDOG_S = 30.0
TICK_S = 0.1
SWITCH_TURNS = 6
"""Turns the new member is told when the talk is passed on by name."""


class Conversation(Listening):
    max_failures = MAX_FAILURES
    """Failed connections in a row before the fallback; a phone call gives up sooner."""
    channel = "desk"
    """Which kind of session a kept handle belongs to (a call's instruction differs)."""
    sound_is_owner = False
    """Whether loud mic sound alone counts as him speaking (a phone line has only him)."""

    def __init__(self, engine: Engine, wake: Wake) -> None:
        self.engine = engine
        self.parts = engine.parts
        self.member = wake.member or "chief"
        self.name = engine.display(self.member)
        self.unanswered = wake.command or ""
        """The last thing the owner said that has no reply yet: resent after a dead session,
        and the text of the fallback turn."""
        self.capture = wake.capture
        """A local wake's audio: what he said with the name, sent once the session is up."""
        self.pending_text = wake.command or wake.opening
        if not (self.pending_text or wake.capture):
            self.pending_text = greeting_turn()
        self.named = wake.capture is not None
        """This turn began with a local wake, so the name in its transcript is handled."""
        held = [] if self.withheld() else engine.take_held()
        self.held_jobs = [job for _text, job in held if job]
        """Follow-ups held during do not disturb: told first, settled once sent."""
        if held:
            news = "\n".join(text for text, _job in held)
            self.pending_text = f"{news}\n{wake.command}" if wake.command else news
        self.session: Session | None = None
        self.last_activity = time.monotonic()
        """When he woke it or was last answered: the room's sound or words alone do not count."""
        self.waiting_since: float | None = None
        self.turn = Turn()
        self.tools = ToolRunner(self)
        self._listening_setup()
        self.switched_from = ""
        """The member who was talking before he called this one by name."""
        self.spoken_as = ""
        """Her mode as this session was last told it."""
        self.handle = self.parts.memory.handle(self.handle_key)
        """The latest resumable session handle: in memory only, never written anywhere. The
        last conversation's, when it is recent, so a new wake carries straight on."""
        self.switch_to: Wake | None = None
        """Set when the owner woke another member: the engine opens that conversation next."""
        self.opening: asyncio.Task[None] | None = None
        self.speaker_ready = False

    # ------------------------------------------------------------------ setup

    @property
    def handle_key(self) -> str:
        return f"{self.channel}:{self.member}"

    async def setup(self) -> Setup:
        settings = self.parts.settings
        persona, title = await asyncio.to_thread(self._persona)
        memory = await asyncio.to_thread(self._recap)
        wanted = manner.voice_for(self)
        voice = voice_or_default(wanted)
        if wanted and voice != wanted:
            self.parts.activity.note(mark.WARN, f"Voice {wanted!r} unknown; using {voice}")
        full = instruction(
            persona, f"{self.name} ({title})" if title else self.name, self.parts.owner, memory
        )
        facts = await asyncio.to_thread(live_block)  # holds back private work by itself
        full = "\n\n".join(p for p in (full, facts, manner.addition(self), eyes.note(self)) if p)
        if self.switched_from:
            full = f"{full}\n\n{self._handover()}"
        tools = story_time.offered(self, TOOLS)
        return Setup(
            model=settings.live_model,
            instruction=full,
            voice=voice,
            tools=computer_tools.offered(tools, others=self.parts.turn.shared),
            handle="" if self.withheld() else self.handle,
            proactive=settings.proactive_audio,
        )

    def _handover(self) -> str:
        turns = [] if self.withheld() else self.parts.memory.turns()[-SWITCH_TURNS:]
        said = [f"- {t.get('who', '')}: {t.get('text', '')}" for t in turns]
        head = (
            f"He has just switched to you from {self.engine.display(self.switched_from)} "
            "in the same talk. The last turns:"
        )
        return "\n".join([head, *said])

    def _recap(self) -> str:
        """Earlier turns, promises, reminders and his memory: a fresh session starts from them."""
        if self.withheld():
            return ""
        try:
            zone = ZoneInfo(self.parts.zone)
        except (ValueError, KeyError):
            zone = ZoneInfo("UTC")
        names = {p.key: p.name.split()[0] for p in self.parts.people if p.name}
        sources = RecapSources(
            self.parts.memory, self.parts.tools.api, zone, self.parts.owner, names
        )
        return recap(sources)

    def _persona(self) -> tuple[str, str]:
        try:
            found = self.parts.tools.api.member(self.member)
            return str(found.get("brief", "")), str(found.get("title", ""))
        except ServiceDown:
            return self.parts.personas(self.member), ""

    # ------------------------------------------------------------------ run

    async def run(self) -> None:
        """The speaker stream exists only during a conversation, like the session.

        It opens in a thread while the live connection is made, not before it.
        """
        speaker = self.parts.audio
        if self.switched_from:
            self.handle = ""  # an older session of theirs knows nothing of this talk
        if self.stop_word(self.unanswered) == stopwords.EMERGENCY:
            await self.emergency()
            return
        self.engine.set_volume()
        desk = self.channel != "call"
        async with computer_tools.ducked(self.parts.tools.api, desk):
            self.opening = asyncio.create_task(asyncio.to_thread(speaker.open))
            try:
                await self.with_speaker_check(self.converse())
            finally:
                if self.echo is not None:
                    self.echo.stop()
                with contextlib.suppress(Exception):
                    await self.opening
                speaker.close()

    async def _speaker_up(self) -> bool:
        """Waits for the speaker opened in parallel; False (with the reason) when it failed."""
        if self.speaker_ready or self.opening is None:
            return True
        speaker = self.parts.audio
        try:
            await self.opening
        except Exception as failure:  # AudioUnavailable: say why, end this conversation
            self.parts.activity.note(mark.WARN, short(str(failure), 160))
            return False
        self.speaker_ready = True
        if self.echo is not None:
            self.echo.start(speaker.latency_s)
        self.gate.latency_s = speaker.latency_s
        self.parts.activity.note(
            mark.SPEAKER,
            f"Output latency {speaker.latency_s * 1000:.0f} ms → echo tail "
            f"{self.gate.total_tail_s * 1000:.0f} ms",
        )
        return True

    async def converse(self) -> None:
        setup = await self.setup()
        failures, backoff = 0, FIRST_BACKOFF_S
        self.parts.view.show(State.LISTENING, self.name)
        self.hint("listening")
        while not self.engine.stopping and self.standing_by_at is None:  # never reconnect then
            self.parts.activity.note(mark.CONNECTING, "Connecting…")
            try:
                async with self.parts.connector.connect(setup) as session:
                    self.parts.activity.note(mark.CONNECTED, f"Connected ({setup.model})")
                    failures, backoff = 0, FIRST_BACKOFF_S
                    self._count_connected()
                    if not await self._speaker_up():
                        return
                    async with eyes.seeing(self, session):
                        if await self.pump(session, setup):
                            return
            except Quiet:
                return
            except Switch as to:
                self.switch_to = to.wake
                return
            except Reconnect as why:
                self.parts.activity.note(mark.RECONNECT, f"Reconnecting ({why})")
                self._count_reconnect()
                setup = await self._next(setup)
                continue
            except Exception as failure:  # websocket drops, refusals, timeouts
                retry = self._adjusted(setup, failure)
                if retry is not None:
                    setup = retry
                    continue
                failures += 1
                if failures >= self.max_failures:
                    await self.fallback()
                    return
                code = close_code(failure)
                self.parts.activity.note(mark.RECONNECT, f"Reconnecting in {backoff:.0f}s ({code})")
                self._count_reconnect()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, MAX_BACKOFF_S)
                setup = await self._next(setup)
            finally:
                self.session = None

    def _count_connected(self) -> None:
        if self.capture and not self.capture.sent and self.parts.local:
            self.parts.local.counters.connected(self.capture)

    def _count_reconnect(self) -> None:
        if self.parts.local:
            self.parts.local.counters.reconnected()

    async def _next(self, setup: Setup) -> Setup:
        """Resume with the handle; without one the new session gets a fresh recap, this talk
        included, so a drop does not wipe what was just said."""
        if self.handle and not self.withheld():
            return replace(setup, handle=self.handle)
        fresh = await self.setup()
        return replace(fresh, optional=setup.optional)

    def _adjusted(self, setup: Setup, failure: BaseException) -> Setup | None:
        """A refused handle is dropped once; refused optional settings are left out."""
        if setup.handle and refused_handle(failure):
            self.parts.activity.note(mark.WARN, "Resumption handle refused; starting fresh")
            self.handle = ""
            self.parts.memory.drop_handle(self.handle_key)
            return replace(setup, handle="")
        if setup.optional and refused_option(failure):
            self.parts.activity.note(mark.WARN, "Optional live settings refused; without them")
            return replace(setup, optional=False)
        return None

    async def pump(self, session: Session, setup: Setup) -> bool:
        """Run one connection. True when the conversation is over (idle, muted or stopping)."""
        self.session = session
        if self.pending_text:
            await self.send_text(self.pending_text)
            self.pending_text = ""
            for job in self.held_jobs:
                self.parts.memory.settle(job)
            self.held_jobs = []
        if await local_wake.replay(self, session):
            return True
        receiver = asyncio.create_task(self.receive(session))
        sender = asyncio.create_task(self.send(session))
        try:
            finished, _ = await asyncio.wait(
                {receiver, sender}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            for running in (receiver, sender):
                running.cancel()
            for running in (receiver, sender):
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await running
        if receiver in finished:
            receiver.result()  # re-raises the drop or Reconnect
            raise ConnectionError("the live connection closed")
        return sender.result()

    async def send_text(self, text: str) -> None:
        if self.session is None or self.standing_by_at is not None:
            return
        self.hush = False
        await self.session.send_text(self.with_aside(text))
        self.waiting_since = time.monotonic()

    # ------------------------------------------------------------------ mic -> session

    async def send(self, session: Session) -> bool:
        """Forward mic chunks; returns True when the conversation should end."""
        while True:
            try:
                item = await asyncio.wait_for(self.engine.next_item(), TICK_S)
            except TimeoutError:
                item = None
            if isinstance(item, str):
                return True  # muted or stopping
            self._track_playback()
            if self._stood_by():
                return True
            if self.emergency_due():
                await self.emergency()
                return True
            if isinstance(item, bytes) and self.standing_by_at is None:
                await self._forward(session, item)
            if await self.should_end():
                return True
            if self.waiting_since and time.monotonic() - self.waiting_since > WATCHDOG_S:
                self.pending_text = self.unanswered
                raise Reconnect("no reply in 30 s")

    async def should_end(self) -> bool:
        """Checked every tick: the desktop ends a conversation once he has gone quiet."""
        if (over := await story_time.tick(self)) is not None:
            return over
        if not self._idle():
            return False
        await self.closing_sound()
        return True

    # ------------------------------------------------------------------ session -> speaker

    async def receive(self, session: Session) -> None:
        async for event in session.events():
            await self.on_event(event)

    async def on_event(self, event: Event) -> None:
        now = time.monotonic()
        if self._after_stand_by(event, now):
            return
        if isinstance(event, AudioOut):
            self._audio_out(event.data, now)
        elif isinstance(event, Interrupted):
            self.generating, self.late_since = False, 0.0
            self.parts.audio.clear()
        elif isinstance(event, HeardText):
            self._hearing(event.text, now)
            await self._heard(event.text, now)
        elif isinstance(event, SaidText):
            self._answered(now)
            if not self._silenced():
                self.turn.said.append(event.text)
        elif isinstance(event, ToolCall):
            self._tool_call(event, now)
        elif isinstance(event, TurnComplete):
            self.generating, self.late_since = False, 0.0
            self._finish_turn()
        elif isinstance(event, Resumable):
            self.handle = event.handle  # in memory only, and only when marked resumable
            self.parts.memory.keep_handle(self.handle_key, event.handle)
        elif isinstance(event, GoAway):
            raise Quiet if self._idle() else Reconnect("server time limit")

    def _audio_out(self, data: bytes, now: float) -> None:
        self._answered(now)
        self.generating = True
        if self._silenced():
            return
        self.cut = False
        if not self.speaking:
            self.parts.view.show(State.SPEAKING, self.name)
        self.parts.audio.play(data)

    def _hearing(self, text: str, now: float) -> None:
        """A word of his: the follow-up time is extended, and the screen says listening."""
        if not text.strip():
            return
        self.heard_at = now
        if self.phase == "follow_up" and not self.speaking:
            self.parts.view.show(State.LISTENING, self.name)
            self.hint("listening")

    def _tool_call(self, call: ToolCall, now: float) -> None:
        self._answered(now)
        if not self.emergency_at:  # he is stopping everything: nothing new starts
            self.tools.start(call)

    def _answered(self, _now: float) -> None:
        self.waiting_since = None  # the reply does not count as the owner speaking

    async def _heard(self, text: str, now: float) -> None:
        """The owner's own words: the only thing besides their voice that keeps the talk open."""
        self.turn.heard.append(text)
        if text.strip():
            if self.turn.started is None:
                self.turn.started = now
            if not self.check_stop():
                await self._rewake()

    async def _rewake(self) -> None:
        """A wake name mid-conversation: another member's opens theirs; our own is answered."""
        if self.turn.woke:
            return
        wake = self.engine.wake_of("".join(self.turn.heard))
        if wake is None or (self.named and not local_wake.switches(self, wake)):
            return
        self.turn.woke = True
        self.last_activity = time.monotonic()  # he called it by name: surely talking to it
        member = wake.member or "chief"
        self.parts.activity.note(mark.WAKE, f"Wake word: {self.engine.display(member)}")
        self.parts.view.show(State.WAKE, self.engine.display(member))
        if member != self.member:
            if self.named and self.capture:  # their talk gets his own voice, not half a line
                self.capture.sent, self.capture.command = False, True
                raise Switch(Wake(member, "", capture=self.capture))
            raise Switch(Wake(member, wake.command))
        if not wake.command:
            await self.send_text(greeting_turn())

    def _finish_turn(self) -> None:
        heard = "".join(self.turn.heard).strip()
        said = "".join(self.turn.said).strip()
        if heard:
            self.unanswered = heard
            self.parts.view.transcript("You", heard)
            self.parts.activity.note(mark.TALK, f"You: {short(heard)}")
            self.parts.memory.add_turn(self.member, OWNER, heard)
        stopped = self.stop_word(heard)
        if stopped:  # nothing is owed, and the talk stays open
            self.unanswered = ""
            self.last_activity = time.monotonic()
            if stopped == stopwords.EMERGENCY:
                self.emergency_at = time.monotonic()
        if said:
            if heard:
                self.last_activity = time.monotonic()  # he was answered: he was talking to it
            self.unanswered = ""
            self.parts.memory.add_turn(self.member, self.name, said)
            self.parts.view.transcript(self.name, said)
            self.parts.activity.note(mark.VOICE, f"{self.name}: {short(said)}")
        manner.finished(self, heard, said)
        self.turn = Turn()
        self.named = self.named and not heard
        if self.phase == "processing" and not self.speaking:  # nothing was said back
            self.parts.view.show(State.LISTENING, self.name)
            self.hint("follow_up")

    # ------------------------------------------------------------------ fallback

    async def fallback(self) -> None:
        """Live failed three times: this turn goes the team's own way, then back to the gate."""
        if self.standing_by_at is not None:
            return  # standing by: nothing more is said
        self.parts.activity.note(mark.WARN, "Live unavailable; answering through the team")
        self.unanswered = self.unanswered or await local_wake.request_in(self)
        if not self.unanswered or self.withheld():
            await self.engine.say_fallback(self.member, "Sorry, I lost the connection.")
            return
        self.parts.view.show(State.THINKING, self.name)
        result: dict[str, Any] = await asyncio.to_thread(
            self.parts.tools.ask_team, self.member, self.unanswered
        )
        reply = str(result.get("reply") or result.get("reason") or "No reply came back.")
        if result.get("status") == "unverified" and result.get("state"):
            reply = "It's still running; I'll message you when it's done."
        await self.engine.say_fallback(self.member, reply)
