"""The voice's state machine: the wake gate, then one conversation, then the gate again.

The gate is the local detector (`local_loop`, `wake_engine = "local"`): nothing is sent or
transcribed before a wake. With `wake_engine = "cloud"` it is the loudness and transcript gate.

It runs on its own asyncio loop in a background thread of the service. Mic chunks arrive from
PortAudio's thread (or a phone call's frames) through `feed()`, and the voice goes out through
the `AudioPort` in its parts; the service calls `mute()`, `talk()`, `interrupt()` and
`stop()`, all thread-safe. Do not disturb (`standby`) swaps the wake gate for a resume
gate: nothing opens a conversation until he says the name with "I'm back" (or unmutes, or
the minutes run out), and follow-ups that land meanwhile are held and told afterwards.

Everything outside (transcriber, live connector, service tools, speaker, view) is passed in,
so tests drive it with fakes and no audio, network or GUI.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol

from aos.adapters.system.settings import VoiceAppSettings
from aos.app.devices.wake_client import WakeTurn
from aos.app.identity.talk import TalkIdentity
from aos.app.system.power import OFF_LINE
from aos.app.team.companion import Companion
from aos.domain.team.members import introduces_as
from aos.ports.audio import AudioPort
from aos.voice_app import activity as mark
from aos.voice_app import arbiter, emergency, local_loop, manner
from aos.voice_app.activity import Activity, short
from aos.voice_app.clap import ClapDetector
from aos.voice_app.echo import EchoStage
from aos.voice_app.eyes import Eyes
from aos.voice_app.live import Connector
from aos.voice_app.local_wake import LocalGate, Utterances
from aos.voice_app.look import State
from aos.voice_app.memory import VoiceMemory
from aos.voice_app.quiet_hours import NIGHT_VOLUME, is_quiet
from aos.voice_app.standby import Quiet, has_name, resumes
from aos.voice_app.tools import ServiceDown, Tools
from aos.voice_app.transcribe import TranscribeError
from aos.voice_app.wake import (
    CHIEF,
    Person,
    Segmenter,
    Wake,
    direct_wakes,
    note_segment,
    parse_wake,
    rms,
)

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation

log = logging.getLogger(__name__)
REPEAT_WAKE_S = 5.0
"""In do not disturb, the wake word said twice within this ends it."""

QUEUE_LIMIT = 200
MUTE, STOP = "mute", "stop"
QUIET_TICK_S = 1.0
"""How often the resume gate looks at the clock and the mic icon when no sound arrives."""


class Transcriber(Protocol):
    def transcribe(self, pcm: bytes) -> str: ...


class View(Protocol):
    def show(self, state: State, member: str = "") -> None: ...
    def transcript(self, who: str, text: str) -> None: ...
    def power(self, state: str) -> None: ...


@dataclass
class Parts:
    settings: VoiceAppSettings
    name: str
    """The wake word: the configured assistant name."""
    owner: str
    people: list[Person]
    transcriber: Transcriber
    connector: Connector
    tools: Tools
    audio: AudioPort
    """Sound out (and the echo gate's facts); sound in arrives through `Engine.feed`."""
    activity: Activity
    view: View
    personas: Callable[[str], str] = field(default=lambda _key: "")
    """Member key -> the team's persona text, used when the service cannot be read."""
    zone: str = "UTC"
    """The owner's time zone: the recap's clock, so the voice never works in UTC."""
    memory: VoiceMemory = field(default_factory=VoiceMemory)
    """Recent turns, promised follow-ups and handles kept between conversations."""
    local: LocalGate | None = None
    """The detector on this computer, used when `wake_engine` is "local"."""
    echo: EchoStage | None = None
    """Echo cancellation for the desk mic; None on a call."""
    companion: Companion = field(default_factory=Companion)
    """His choices for the personal assistant's manner."""
    speaker_is_owner: Callable[[], bool] = field(default=lambda: True)
    """False once a check heard someone else or an unknown voice (see `manner`)."""
    identity: TalkIdentity | None = None
    """The desk's speaker check and enrolment phrases; None on a call."""
    eyes: Eyes | None = None
    """The desk's camera; None on a call."""
    turn: WakeTurn = field(default_factory=WakeTurn)
    """Which of his computers answers; asks nobody while no other one is paired."""


Item = bytes | Wake | str


class Engine:
    def __init__(self, parts: Parts) -> None:
        self.parts = parts
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue[Item] | None = None
        self.muted = False
        self.who: str | None = None
        """A chosen member: the wake word alone goes to them instead of the Chief of Staff."""
        self.service_up = True
        self.direct, ignored = direct_wakes(parts.settings.wake_names, parts.people, parts.name)
        """Direct wake names (name -> member key) whose member is on the team."""
        for reason in ignored:
            log.warning("ignored %s", reason)
        self._stopping = False
        self._ignored_wake = 0.0
        self.quiet: Quiet | None = self._load_quiet()
        """Do not disturb, while it lasts (also in the memory file, so a restart keeps it)."""
        self.held: list[tuple[str, str]] = []
        """Follow-ups (text, job to settle) that landed during do not disturb."""
        self.meter_until = 0.0
        """The mic test reads the level until then; nothing is measured otherwise."""
        self.meter_level = 0.0
        self.talking = False
        self.current: Conversation | None = None
        self.greeter: manner.Greeter | None = None
        """Greets him on his return (desk only, off unless he turns it on)."""

    # ------------------------------------------------------------------ thread-safe controls

    def _post(self, item: Item) -> None:
        loop, queue = self.loop, self.queue
        if loop is None or queue is None or loop.is_closed():
            return

        def put() -> None:
            if isinstance(item, bytes) and queue.qsize() >= QUEUE_LIMIT:
                return  # the consumer is stuck: drop audio rather than grow without bound
            queue.put_nowait(item)

        loop.call_soon_threadsafe(put)

    def feed(self, chunk: bytes) -> None:
        if not self.muted:
            if time.monotonic() < self.meter_until:
                self.meter_level = rms(chunk)
            self._post(chunk)
            if self.greeter is not None:
                self.greeter.tick()

    def introduction(self, member: str) -> str:
        return introduces_as(self.parts.name) if member == CHIEF else ""

    def night(self) -> bool:
        """Within the quiet hours."""
        return is_quiet(self.parts.settings.quiet_hours, self.parts.zone)

    def set_volume(self) -> None:
        if hasattr(self.parts.audio, "volume"):
            self.parts.audio.volume = NIGHT_VOLUME if self.night() else 1.0

    def mute(self, muted: bool) -> None:
        self.muted = muted
        if muted:
            self.parts.audio.clear()
            self._post(MUTE)
            self.parts.activity.note(mark.MUTED, "Muted")
            self.parts.view.show(State.MUTED)
        else:
            self.parts.activity.note(mark.MIC, "Unmuted")
            self.end_quiet("the mic icon")
            self._show_idle()

    def talk(self, member: str | None = None) -> None:
        """Open a conversation now, without the wake word."""
        self._post(Wake(member or self.who or CHIEF, ""))

    def greet(self, why: str) -> None:
        """She speaks first, in her own words (a greeting, or "say something")."""
        self._post(manner.greeting_wake(why))

    def interrupt(self) -> None:
        self.parts.audio.clear()

    def stop(self) -> None:
        self._stopping = True
        self.parts.audio.clear()
        self._post(STOP)

    @property
    def stopping(self) -> bool:
        return self._stopping

    # ------------------------------------------------------------------ the loop

    def run(self) -> None:
        """Blocks: run on the engine's own thread."""
        asyncio.run(self.main())

    async def main(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()
        from aos.voice_app.conversation import Conversation

        await self.read_power()
        self._show_idle()
        while not self._stopping:
            try:
                await self._next_talk(Conversation)
            finally:  # however it ended, the other computers may answer again
                self.parts.turn.done()

    async def _next_talk(self, conversation_of: type[Conversation]) -> None:
        wake = await (self.wait_for_resume() if self.quiet else self.wait_for_wake())
        if wake is None:
            return
        if wake.greeting:  # unprompted: nothing at all while off, never the refusal line
            if await self.read_power() == "off":
                return
            wake = replace(wake, opening=await manner.opening(self, wake.greeting))
        elif not await self.allowed(wake):
            return
        self.parts.turn.opened()  # the button, a clap or his return: nobody was asked
        previous = ""
        while wake is not None and not self._stopping:
            conversation = conversation_of(self, wake)
            conversation.switched_from, previous = previous, conversation.member
            self.talking, self.current = True, conversation
            try:
                await conversation.run()
            finally:
                self.talking, self.current = False, None
            wake = conversation.switch_to  # a wake name for another member, mid-talk
        if not self._stopping:
            gate = "do not disturb" if self.quiet else "wake word"
            self.parts.activity.note(mark.IDLE, f"Idle — back to {gate}")
            self._show_idle()

    def _show_idle(self) -> None:
        if self.muted:
            self.parts.view.show(State.MUTED)
        elif self.quiet:
            self.parts.view.show(State.DND)
        elif not self.service_up:
            self.parts.view.show(State.ERROR)
        else:
            self.parts.view.show(State.LISTENING)

    async def next_item(self) -> Item:
        assert self.queue is not None  # noqa: S101 - set in main()
        return await self.queue.get()

    def put_back(self, item: Item) -> None:
        assert self.queue is not None  # noqa: S101 - set in main()
        self.queue.put_nowait(item)

    @property
    def local_wake(self) -> bool:
        return self.parts.settings.wake_engine == "local"

    async def wait_for_wake(self) -> Wake | None:
        """The next wake; None when muted or stopping.

        Local: the detector on this computer. Cloud: cut speech segments and check each.
        """
        if self.local_wake:  # a missing model never falls back to the cloud
            return await local_loop.wait_for_wake(self)
        settings = self.parts.settings
        segmenter = Segmenter(threshold=settings.vad_threshold)
        claps = ClapDetector(settings.clap_threshold, settings.clap_window_s)
        while not self._stopping:
            item = await self.next_item()
            if isinstance(item, Wake):
                return item
            if isinstance(item, str):
                return None
            if settings.clap_wake and self.clapped(claps, item):
                return self.clap_wake()
            segment = segmenter.feed(item)
            if settings.debug_audio:
                note_segment(segmenter, segment)
            if segment is None:
                continue
            wake = await self.check(segment)
            if wake is not None:
                return wake
        return None

    # ------------------------------------------------------------------ do not disturb

    def _load_quiet(self) -> Quiet | None:
        quiet = Quiet.from_dict(self.parts.memory.quiet())
        if quiet is not None and quiet.expired():
            self.parts.memory.clear_quiet()
            return None
        return quiet

    def enter_quiet(self, quiet: Quiet) -> None:
        """Called by the `stand_by` tool; the conversation then closes at once."""
        self.quiet = quiet
        self.parts.memory.keep_quiet(quiet.to_dict())
        self.parts.activity.note(mark.MUTED, f"Do not disturb ({quiet.describe()})")

    def end_quiet(self, how: str) -> None:
        if self.quiet is None:
            return
        self.quiet = None
        self.parts.memory.clear_quiet()
        self.parts.activity.note(mark.MIC, f"Do not disturb ended by {how}")

    def hold(self, text: str, job: str = "") -> None:
        """A follow-up that would have been spoken during do not disturb: told afterwards."""
        self.held.append((text, job))

    def take_held(self) -> list[tuple[str, str]]:
        held, self.held = self.held, []
        return held

    async def wait_for_resume(self) -> Wake | None:
        """The gate during do not disturb: only the name with a resume phrase opens a talk.

        Claps and the plain wake word are ignored, and nothing goes to the live model. Ends
        too when the mic icon unmutes (`end_quiet`) or the minutes run out.
        """
        if self.local_wake:  # only an utterance with the name in it is transcribed
            utterance = Utterances(self.parts.local).feed
            if self.parts.local:
                self.parts.local.reset()
        else:
            utterance = Segmenter(threshold=self.parts.settings.vad_threshold).feed
        while not self._stopping:
            quiet = self.quiet
            if quiet is None:
                return self._after_quiet("")
            if quiet.expired():
                self.end_quiet("the time running out")
                self._show_idle()
                return self._after_quiet("")
            try:
                item = await asyncio.wait_for(self.next_item(), QUIET_TICK_S)
            except TimeoutError:
                continue
            if isinstance(item, str):
                return None
            if isinstance(item, Wake):
                self.parts.activity.note(mark.MUTED, "Do not disturb: not opening a talk")
                continue
            segment = utterance(item)
            said = await self.resume_of(segment) if segment is not None else ""
            if said:
                return self._after_quiet(said)
        return None

    async def resume_of(self, segment: bytes) -> str:
        """What he said when it was the name with a resume phrase (ending it); else ""."""
        if getattr(self.parts.transcriber, "missing", False):
            heard = self.parts.name  # no key: the detector's name alone, so only "twice" counts
        else:
            try:
                heard = await asyncio.to_thread(self.parts.transcriber.transcribe, segment)
            except TranscribeError as failure:
                self.parts.activity.note(mark.WARN, f"Wake check failed: {failure}")
                return ""
        if self.parts.settings.debug_audio:
            log.info("do not disturb heard: %s", heard)
        extra = tuple(self.parts.settings.wake_extra_aliases)
        if arbiter.emergency_in(self, heard):
            # Locally the detector already heard the name; in the cloud the words must have it.
            if self.local_wake or has_name(heard, self.parts.name, extra):
                self.held = []
                await emergency.switch_off(self.parts)
            return ""
        if not resumes(heard, self.parts.name, extra):
            if self.wake_of(heard) is None:
                return ""
            # Called twice in a short time: he plainly wants the voice back.
            now = time.monotonic()
            if now - self._ignored_wake <= REPEAT_WAKE_S:
                self._ignored_wake = 0.0
                self.end_quiet("the wake word said twice")
                self.parts.view.show(State.WAKE, self.display(self.who or CHIEF))
                return heard.strip()
            self._ignored_wake = now
            self.parts.activity.note(mark.MUTED, "Do not disturb: wake word ignored")
            return ""
        self.end_quiet("him saying he is back")
        self.parts.view.show(State.WAKE, self.display(self.who or CHIEF))
        return heard.strip()

    def _after_quiet(self, said: str) -> Wake | None:
        """A talk after do not disturb when he spoke or follow-ups are waiting; else the gate."""
        if said or (self.held and not self.night()):  # nothing unasked in the quiet hours
            return Wake(self.who or CHIEF, said)
        return None

    def clapped(self, claps: ClapDetector, chunk: bytes) -> bool:
        """A double clap in this chunk; claps while the voice plays (or its echo tail) are not."""
        speaker = self.parts.audio
        tail = speaker.latency_s + self.parts.settings.echo_tail_s
        if speaker.playing or speaker.since_end_s() < tail:
            claps.reset()
            return False
        return claps.feed(chunk)

    def clap_wake(self) -> Wake:
        """A double clap opens a conversation exactly like the wake word said alone."""
        member = self.who or CHIEF
        self.parts.activity.note(mark.CLAP, f"Double clap → {self.display(member)}")
        self.parts.view.show(State.WAKE, self.display(member))
        return Wake(member, "")

    async def check(self, segment: bytes) -> Wake | None:
        began = time.monotonic()
        try:
            heard = await asyncio.to_thread(self.parts.transcriber.transcribe, segment)
        except TranscribeError as failure:
            self.parts.activity.note(mark.WARN, f"Wake check failed: {failure}")
            return None
        if self.parts.settings.debug_audio:
            log.info("wake check heard: %s", heard)
        wake = self.wake_of(heard)
        if wake is None:
            return None
        member = wake.member or CHIEF
        if not arbiter.emergency_in(self, heard) and not await arbiter.ours(
            self, member, segment, began
        ):
            return None
        self.parts.activity.note(mark.WAKE, f"Wake word: {self.display(member)}")
        self.parts.view.show(State.WAKE, self.display(member))
        return wake

    def wake_of(self, heard: str) -> Wake | None:
        """The wake in a transcript (gate or mid-talk); a chosen member replaces the chief."""
        extra = tuple(self.parts.settings.wake_extra_aliases)
        wake = parse_wake(heard, self.parts.name, self.parts.people, extra, self.direct)
        if wake is None:
            return None
        member = wake.member or CHIEF
        if wake.member == CHIEF and self.who:
            member = self.who
        return Wake(member, wake.command)

    async def allowed(self, wake: Wake) -> bool:
        """Off means the refusal line, spoken; a stopped service still lets the voice chat."""
        power = await self.read_power()
        if not self.service_up:
            self.parts.activity.note(mark.WARN, "Service not running: chat only, no team")
            return True
        if power != "off":
            return True
        self.parts.activity.note(mark.POWER, "Power is OFF: refusing")
        self.parts.view.show(State.OFF)
        self.parts.audio.clear()  # the wake sound, if it has not played yet
        await self.say_fallback(wake.member or CHIEF, OFF_LINE)
        self._show_idle()
        return False

    async def read_power(self) -> str:
        """The service's power switch ("on", "pausing", "off"), passed to the view."""
        try:
            power = await asyncio.to_thread(self.parts.tools.api.power)
        except ServiceDown:
            self.service_up = False
            self.parts.view.power("service not running")
            return ""
        self.service_up = True
        self.parts.view.power(power)
        return power

    async def say_fallback(self, member: str, text: str) -> None:
        """Speak through the service's voice engine, in the member's own voice where set."""
        self.parts.view.transcript(self.display(member), text)
        try:
            voices = await asyncio.to_thread(self.parts.tools.api.member_voices)
            audio = await asyncio.to_thread(
                self.parts.tools.api.speak, text, voices.get(member, "")
            )
            await asyncio.to_thread(self.parts.audio.play_wav, audio)
        except Exception as failure:  # no voice is not worth crashing over; it is logged
            self.parts.activity.note(mark.WARN, f"Could not speak: {short(str(failure))}")

    def display(self, member: str) -> str:
        """A member's first name for the screen and the log."""
        found = next((p for p in self.parts.people if p.key == member), None)
        return found.name.split()[0] if found and found.name else member
