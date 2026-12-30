"""The mic side of a talk: what is sent, being talked over, stop words and going quiet.

With echo cancellation (desk only) the mic stays open over the voice: about 150 ms of his
speech stops it, what he said from the start is sent, and the late audio of that reply is
dropped. Without it, the echo gate holds the mic while the voice plays, as before. "Stop"
alone silences the voice and keeps the talk open; "emergency stop" also cancels what is
running and switches the whole system off. A call keeps its own rules.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from collections.abc import Awaitable
from typing import TYPE_CHECKING, Any

from aos.voice_app import activity as mark
from aos.voice_app import local_wake, standby, stopwords
from aos.voice_app.audio import EchoGate
from aos.voice_app.barge import Interrupter
from aos.voice_app.echo import Cleaned, EchoStage
from aos.voice_app.emergency import switch_off
from aos.voice_app.live import AudioOut, Event, Session
from aos.voice_app.look import State
from aos.voice_app.wake import rms

if TYPE_CHECKING:
    from aos.voice_app.engine import Engine, Parts
    from aos.voice_app.story_time import StoryTime
    from aos.voice_app.tool_calls import ToolRunner
from aos.voice_app.turns import Turn

TURN_GRACE_S = 10.0
"""Words he has just said keep the talk open this long while the reply is on its way."""
SPEAKING_S = 2.0
"""The follow-up time does not run out this soon after a word of his."""
PROCESSING_S = 1.0
ACK_S = 1.0
"""After stand_by: only audio already on its way in this time (the "Okay, sir.") plays."""
STAND_BY_CAP_S = 3.0
PRE_ROLL_CHUNKS = 10
"""About 0.6 s: what he said before it was clear he was speaking."""
LATE_S = 5.0
"""The longest the rest of an interrupted reply is waited for and dropped."""
SETTLE_S = 0.6
""""Emergency stop" must stay the whole turn this long before anything is switched off."""
CHIME_WAIT_S = 0.6


class Listening:
    engine: Engine
    parts: Parts
    name: str
    channel: str
    sound_is_owner: bool
    capture: Any
    named: bool
    turn: Turn
    tools: ToolRunner
    speaker_ready: bool
    last_activity: float

    def _listening_setup(self) -> None:
        settings = self.parts.settings
        self.desk = self.channel == "desk"
        self.echo: EchoStage | None = self.parts.echo if self.desk else None
        cancels = self.echo is not None and self.echo.available
        self.barge = cancels and settings.barge_in is not False
        self.interrupter = Interrupter(settings.interrupt_level)
        self.gate = EchoGate(
            tail_s=settings.echo_tail_s,
            latency_s=self.parts.audio.latency_s,
            barge_in=settings.barge_in is True and not cancels,
            barge_threshold=settings.barge_threshold,
        )
        self.speaking = False
        self.was_busy = False
        self.phase = ""
        self.heard_at = -math.inf
        self.preroll: deque[bytes] = deque(maxlen=PRE_ROLL_CHUNKS)
        self.cut = False
        """He talked over the voice: the mic flows although its echo tail is not over."""
        self.generating = False
        self.late_since = 0.0
        """When he cut a reply still being made: its remaining audio is dropped."""
        self.hush = False
        """The turn is a stop word: nothing is said back."""
        self.mode_note = ""
        """How she talks from now on, waiting to go along with his next words."""
        self.emergency_at = 0.0
        self.story: StoryTime | None = None
        self.standing_by_at: float | None = None
        """When stand_by was called: the talk ends now, and nothing more is sent or said."""

    def hint(self, phase: str) -> None:
        """The finer state for the screen (listening, processing, executing, follow_up)."""
        self.phase = phase
        show = getattr(self.parts.view, "hint", None)
        if show is not None:
            show(phase)

    # ------------------------------------------------------------------ mic -> session

    async def _forward(self, session: Session, chunk: bytes) -> None:
        speaker = self.parts.audio
        level = rms(chunk)
        if self.barge and isinstance(chunk, Cleaned):
            chunks = self._over_voice(chunk)
        elif self.gate.allows(level, speaker.playing, speaker.since_end_s()):
            chunks = [chunk]
        else:
            return
        if not chunks:
            return
        loud = level >= self.parts.settings.vad_threshold and not speaker.playing
        if loud and self.sound_is_owner:
            self.last_activity = time.monotonic()  # the owner speaking, not the voice's echo
        for part in chunks:
            if self.named and self.capture:
                self.capture.keep(part)  # "<name> team <member>": they get the whole request
            await self.send_sound(session, part)
        if loud and not (self.generating or self.hush):  # inside his turn, not one of its own
            aside = self.with_aside("")
            if aside:
                await session.send_text(aside)

    async def send_sound(self, session: Session, part: bytes) -> None:
        """His sound to the live session, and the same sound to the speaker check."""
        await session.send_audio(part)
        if self.parts.identity is not None:
            self.parts.identity.heard(part)

    # ------------------------------------------------------------------ who is speaking

    def with_aside(self, text: str) -> str:
        """`text` with the waiting notes (who speaks, her manner) in front; each goes once."""
        speaker = self.parts.identity.take_note() if self.parts.identity else ""
        notes, self.mode_note = [speaker, self.mode_note, text], ""
        return "\n".join(n for n in notes if n)

    async def with_speaker_check(self, talk: Awaitable[None]) -> None:
        """The check lives as long as the talk; its model is let go afterwards."""
        identity = self.parts.identity
        if identity is None:
            await talk
            return
        identity.opened()
        try:
            await talk
        finally:
            await asyncio.to_thread(identity.closed)

    def withheld(self) -> bool:
        """`[identity] guard_private`: private things wait for the owner's recognised voice."""
        return self.parts.identity is not None and self.parts.identity.withholds_private()

    def _over_voice(self, chunk: Cleaned) -> list[bytes]:
        """What to send with the mic open: nothing while the voice plays, until he speaks."""
        speaker = self.parts.audio
        playing = speaker.playing or speaker.since_end_s() < self.gate.total_tail_s
        if not playing:
            self.cut = False
        if self.cut or not playing:
            self.preroll.clear()
            self.interrupter.reset()
            return [chunk]
        self.preroll.append(chunk)
        if not self.interrupter.feed(chunk.frames):
            return []
        self.interrupted_by_him()
        held = list(self.preroll)
        self.preroll.clear()
        return held

    def interrupted_by_him(self) -> None:
        self.parts.audio.clear()
        self.cut = True
        if self.generating:
            self.late_since = time.monotonic()
        self.parts.activity.note(mark.TALK, "Interrupted: listening")
        self.parts.view.show(State.LISTENING, self.name)
        self.hint("listening")

    def _silenced(self) -> bool:
        """Whether the voice's audio is to be dropped now."""
        if self.late_since and time.monotonic() - self.late_since > LATE_S:
            self.late_since = 0.0
        return self.hush or bool(self.late_since)

    # ------------------------------------------------------------------ stop words

    def stop_word(self, text: str) -> str:
        if not self.desk:
            return ""
        extra = tuple(self.parts.settings.wake_extra_aliases)
        return stopwords.kind(text, self.parts.name, extra)

    def check_stop(self) -> str:
        """Judged as the words arrive; the voice stops at once, and speaks again when the
        sentence turns out to be more than the word."""
        said = self.stop_word("".join(self.turn.heard))
        self.hush = bool(said)
        if said != stopwords.EMERGENCY:
            self.emergency_at = 0.0
        if said:
            self.parts.audio.clear()
            if said == stopwords.EMERGENCY and not self.emergency_at:
                self.emergency_at = time.monotonic() + SETTLE_S
        return said

    def emergency_due(self) -> bool:
        return bool(self.emergency_at) and time.monotonic() >= self.emergency_at

    async def emergency(self) -> None:
        """Voice off, running tools cancelled, the whole system switched off (on by hand)."""
        self.emergency_at = 0.0
        self.hush = True
        self.parts.audio.clear()
        self.tools.cancel()
        await switch_off(self.parts)

    # ------------------------------------------------------------------ going quiet

    def _track_playback(self) -> None:
        busy = self.tools.busy
        if self.was_busy and not busy:
            self.last_activity = time.monotonic()
        self.was_busy = busy
        playing = self.parts.audio.playing
        if playing != self.speaking:
            self.speaking = playing
            if not playing:
                # The owner gets the full follow-up time once the voice stops.
                self.last_activity = time.monotonic()
                self.parts.view.show(State.THINKING if busy else State.LISTENING, self.name)
                self.hint("executing" if busy else "follow_up")
        elif (
            not (playing or busy)
            and self.turn.heard
            and not self.hush
            and self.phase != "processing"
            and time.monotonic() - self.heard_at > PROCESSING_S
        ):
            self.parts.view.show(State.THINKING, self.name)
            self.hint("processing")

    def _idle(self) -> bool:
        if self.speaking or self.tools.busy or self.story is not None:
            return False
        now = time.monotonic()
        if self.turn.started is not None and now - self.turn.started < TURN_GRACE_S:
            return False  # he is speaking or waiting for the reply
        if now - self.heard_at < SPEAKING_S:
            return False
        return now - self.last_activity > self.parts.settings.follow_up_window_s

    async def closing_sound(self) -> None:
        """A soft sound when the follow-up time is over: the wake word is needed again."""
        if not (self.parts.settings.follow_up_sound and self.speaker_ready):
            return
        if self.engine.night():
            return
        self.parts.audio.play(local_wake.closing_chime())
        until = time.monotonic() + CHIME_WAIT_S
        while self.parts.audio.playing and time.monotonic() < until:
            await asyncio.sleep(0.05)

    # ------------------------------------------------------------------ do not disturb

    def stand_by(self, args: dict[str, Any]) -> None:
        """The stand_by tool: do not disturb starts and this talk closes at once."""
        if self.standing_by_at is not None or self.hush:  # "chup" alone only stops the voice
            return
        until = str(args.get("until", "")).strip()
        minutes = standby.minutes_of(args.get("minutes"))
        self.engine.enter_quiet(standby.Quiet.starting(minutes, until))
        self.standing_by_at = time.monotonic()

    def _stood_by(self) -> bool:
        """True once the acknowledgement has played (or the cap passed): the talk is over."""
        if self.standing_by_at is None:
            return False
        waited = time.monotonic() - self.standing_by_at
        if waited > STAND_BY_CAP_S:
            self.parts.audio.clear()
            return True
        return waited > ACK_S and not self.parts.audio.playing

    def _after_stand_by(self, event: Event, now: float) -> bool:
        """Standing by, every event is dropped but the acknowledgement already on its way."""
        if self.standing_by_at is None:
            return False
        if isinstance(event, AudioOut) and now - self.standing_by_at < ACK_S:
            self.parts.audio.play(event.data)
        return True
