"""One live conversation with one member, from the wake word until it goes quiet.

The session exists only here. Mic chunks go straight in (no wake word for follow-ups), held
back by the echo gate while the voice plays. Drops and time limits reconnect with the
in-memory resumption handle; three failures in a row fall back, for that turn, to the team's
own path (the transcript to `/api/command`, the reply spoken by the service's voice).
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from aos.voice_app import activity as mark
from aos.voice_app.activity import short
from aos.voice_app.audio import EchoGate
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
from aos.voice_app.persona import TOOLS, greeting_turn, instruction
from aos.voice_app.tool_calls import ToolRunner
from aos.voice_app.tools import ServiceDown
from aos.voice_app.wake import Wake, rms

if TYPE_CHECKING:
    from aos.voice_app.engine import Engine

MAX_FAILURES = 3
FIRST_BACKOFF_S = 3.0
MAX_BACKOFF_S = 60.0
WATCHDOG_S = 30.0
TICK_S = 0.1


class Reconnect(Exception):
    """The server asked us to move (go-away) or the watchdog found a dead session."""


class Quiet(Exception):
    """The server asked us to move while the owner had gone quiet: close, do not reconnect."""


class Switch(Exception):
    """The owner said another member's wake name mid-conversation."""

    def __init__(self, wake: Wake) -> None:
        super().__init__(wake.member)
        self.wake = wake


@dataclass
class Turn:
    """What has been heard and said in the turn so far, shown when it completes."""

    heard: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    woke: bool = False
    """The owner's words this turn started with a wake name (handled once per turn)."""


class Conversation:
    def __init__(self, engine: Engine, wake: Wake) -> None:
        self.engine = engine
        self.parts = engine.parts
        self.member = wake.member or "chief"
        self.name = engine.display(self.member)
        self.unanswered = wake.command or ""
        """The last thing the owner said that has no reply yet: resent after a dead session,
        and the text of the fallback turn."""
        self.pending_text = wake.command or greeting_turn()
        self.session: Session | None = None
        self.last_activity = time.monotonic()
        """When the owner last spoke (the wake counts): only their speech resets it."""
        self.waiting_since: float | None = None
        self.turn = Turn()
        self.tools = ToolRunner(self)
        settings = self.parts.settings
        self.gate = EchoGate(
            tail_s=settings.echo_tail_s,
            latency_s=self.parts.speaker.latency_s,
            barge_in=settings.barge_in,
            barge_threshold=settings.barge_threshold,
        )
        self.speaking = False
        self.handle = ""
        """The latest resumable session handle: in memory only, never written anywhere."""
        self.switch_to: Wake | None = None
        """Set when the owner woke another member: the engine opens that conversation next."""
        self.opening: asyncio.Task[None] | None = None
        self.speaker_ready = False

    # ------------------------------------------------------------------ setup

    async def setup(self) -> Setup:
        settings = self.parts.settings
        persona, title = await asyncio.to_thread(self._persona)
        wanted = settings.voices.get(self.member, "")
        voice = voice_or_default(wanted)
        if wanted and voice != wanted:
            self.parts.activity.note(mark.WARN, f"Voice {wanted!r} unknown; using {voice}")
        full = instruction(
            persona, f"{self.name} ({title})" if title else self.name, self.parts.owner
        )
        return Setup(
            model=settings.live_model,
            instruction=full,
            voice=voice,
            tools=TOOLS,
            proactive=settings.proactive_audio,
        )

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
        speaker = self.parts.speaker
        self.opening = asyncio.create_task(asyncio.to_thread(speaker.open))
        try:
            await self.converse()
        finally:
            with contextlib.suppress(Exception):
                await self.opening
            speaker.close()

    async def _speaker_up(self) -> bool:
        """Waits for the speaker opened in parallel; False (with the reason) when it failed."""
        if self.speaker_ready or self.opening is None:
            return True
        speaker = self.parts.speaker
        try:
            await self.opening
        except Exception as failure:  # AudioUnavailable: say why, end this conversation
            self.parts.activity.note(mark.WARN, short(str(failure), 160))
            return False
        self.speaker_ready = True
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
        while not self.engine.stopping:
            self.parts.activity.note(mark.CONNECTING, "Connecting…")
            try:
                async with self.parts.connector.connect(setup) as session:
                    self.parts.activity.note(mark.CONNECTED, f"Connected ({setup.model})")
                    failures, backoff = 0, FIRST_BACKOFF_S
                    if not await self._speaker_up():
                        return
                    if await self.pump(session, setup):
                        return
            except Quiet:
                return
            except Switch as to:
                self.switch_to = to.wake
                return
            except Reconnect as why:
                self.parts.activity.note(mark.RECONNECT, f"Reconnecting ({why})")
                setup = replace(setup, handle=self.handle or setup.handle)
                continue
            except Exception as failure:  # websocket drops, refusals, timeouts
                retry = self._adjusted(setup, failure)
                if retry is not None:
                    setup = retry
                    continue
                failures += 1
                if failures >= MAX_FAILURES:
                    await self.fallback()
                    return
                code = close_code(failure)
                self.parts.activity.note(mark.RECONNECT, f"Reconnecting in {backoff:.0f}s ({code})")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, MAX_BACKOFF_S)
                setup = replace(setup, handle=self.handle or setup.handle)
            finally:
                self.session = None

    def _adjusted(self, setup: Setup, failure: BaseException) -> Setup | None:
        """A refused handle is dropped once; refused optional settings are left out."""
        if setup.handle and refused_handle(failure):
            self.parts.activity.note(mark.WARN, "Resumption handle refused; starting fresh")
            self.handle = ""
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
        if self.session is None:
            return
        await self.session.send_text(text)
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
            if isinstance(item, bytes):
                await self._forward(session, item)
            if self._idle():
                return True
            if self.waiting_since and time.monotonic() - self.waiting_since > WATCHDOG_S:
                self.pending_text = self.unanswered
                raise Reconnect("no reply in 30 s")

    async def _forward(self, session: Session, chunk: bytes) -> None:
        speaker = self.parts.speaker
        level = rms(chunk)
        if not self.gate.allows(level, speaker.playing, speaker.since_end_s()):
            return
        if level >= self.parts.settings.vad_threshold and not speaker.playing:
            self.last_activity = time.monotonic()  # the owner speaking, not the voice's echo
        await session.send_audio(chunk)

    def _track_playback(self) -> None:
        playing = self.parts.speaker.playing
        if playing == self.speaking:
            return
        self.speaking = playing
        if not playing:
            # The owner gets the full idle window to answer once the voice stops.
            self.last_activity = time.monotonic()
            busy = self.tools.busy
            self.parts.view.show(State.THINKING if busy else State.LISTENING, self.name)

    def _idle(self) -> bool:
        if self.speaking or self.tools.busy:
            return False
        quiet = time.monotonic() - self.last_activity
        return quiet > self.parts.settings.idle_close_s

    # ------------------------------------------------------------------ session -> speaker

    async def receive(self, session: Session) -> None:
        async for event in session.events():
            await self.on_event(event)

    async def on_event(self, event: Event) -> None:
        now = time.monotonic()
        if isinstance(event, AudioOut):
            self._answered(now)
            if not self.speaking:
                self.parts.view.show(State.SPEAKING, self.name)
            self.parts.speaker.play(event.data)
        elif isinstance(event, Interrupted):
            self.parts.speaker.clear()
        elif isinstance(event, HeardText):
            await self._heard(event.text, now)
        elif isinstance(event, SaidText):
            self._answered(now)
            self.turn.said.append(event.text)
        elif isinstance(event, ToolCall):
            self._answered(now)
            self.tools.start(event)
        elif isinstance(event, TurnComplete):
            self._finish_turn()
        elif isinstance(event, Resumable):
            self.handle = event.handle  # in memory only, and only when marked resumable
        elif isinstance(event, GoAway):
            raise Quiet if self._idle() else Reconnect("server time limit")

    def _answered(self, _now: float) -> None:
        self.waiting_since = None  # the reply does not count as the owner speaking

    async def _heard(self, text: str, now: float) -> None:
        """The owner's own words: the only thing besides their voice that keeps the talk open."""
        self.turn.heard.append(text)
        if text.strip():
            self.last_activity = now
            await self._rewake()

    async def _rewake(self) -> None:
        """A wake name mid-conversation: another member's opens theirs; our own is answered."""
        if self.turn.woke:
            return
        wake = self.engine.wake_of("".join(self.turn.heard))
        if wake is None:
            return
        self.turn.woke = True
        member = wake.member or "chief"
        self.parts.activity.note(mark.WAKE, f"Wake word: {self.engine.display(member)}")
        self.parts.view.show(State.WAKE, self.engine.display(member))
        if member != self.member:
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
        if said:
            self.unanswered = ""
            self.parts.view.transcript(self.name, said)
            self.parts.activity.note(mark.VOICE, f"{self.name}: {short(said)}")
        self.turn = Turn()

    # ------------------------------------------------------------------ fallback

    async def fallback(self) -> None:
        """Live failed three times: this turn goes the team's own way, then back to the gate."""
        self.parts.activity.note(mark.WARN, "Live unavailable; answering through the team")
        if not self.unanswered:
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
