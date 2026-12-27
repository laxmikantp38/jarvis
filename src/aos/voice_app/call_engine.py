"""The same live conversation on a Telegram call: his phone in place of the PC mic and speaker.

What differs from the desktop: there is no wake gate (he answered, so the Chief of Staff speaks
first with "Yes sir, <name> here."); saying a wake name ("Mona") switches member exactly as at
the PC; and the call ends when he hangs up, after 30 s of quiet (with "I'll be here if you need
me, sir.") or at a hard cap of 15 minutes. When the live connection is lost, the service's own
voice says so on the call, the call ends and the hooks send him a text. Everything else
(persona, voice style, tools, claim rules, echo gate, reconnects) is the desktop engine's code.

The engine is the `LiveTalk` the call adapter drives: `hear()` takes his audio, `hang_up()`
ends it, `converse()` runs it on the call's own event loop.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from aos.voice_app import activity as mark
from aos.voice_app.activity import short
from aos.voice_app.conversation import Conversation
from aos.voice_app.engine import Engine, Parts
from aos.voice_app.live import AudioOut, Event, Setup
from aos.voice_app.look import State
from aos.voice_app.standby import Quiet
from aos.voice_app.wake import CHIEF, Wake

log = logging.getLogger(__name__)

QUIET_S = 30.0
LIMIT_S = 15 * 60.0
GOODBYE_WAIT_S = 12.0
"""The longest the goodbye may take before the call is ended anyway."""
AFTER_GOODBYE_S = 0.6
GOODBYE = "I'll be here if you need me, sir."
LOST_LINE = "Sorry sir, I lost my connection, I'll message you instead."

HUNG_UP = "he hung up"
QUIET = "quiet for 30 s"
TIME_LIMIT = "15-minute limit"
LOST = "connection lost"
OFF = "switched off"
CRASHED = "voice error"
ENDED = "ended"
STOOD_BY = "asked not to be disturbed"

CALL_STYLE = """This is a Telegram phone call with him, not the PC microphone.
- Keep every reply short: it is a phone line.
- You cannot approve, decline, publish or post anything on the call. If he asks, tell him to
  reply "yes" and the approval id in Telegram; approvals_waiting says what is waiting.
- You cannot shut the assistant down on the call: never call quit_app. If he asks, tell him to
  use Quit in the app on his PC."""


def opening_turn(name: str) -> str:
    return f'(He just answered your Telegram call. Say exactly: "Yes sir, {name} here." Then wait.)'


MEMBER_STYLE = """This is a Telegram phone call with him, not the PC microphone. You called him
about your plan or idea waiting for his approval: have a short, real discussion.
- Keep every reply short: it is a phone line. Plain words, no lists, no data dumps.
- Answer his questions from your own data (ask_team with your own key reaches your tools).
- He may approve, refuse, ask a question or ask for changes. Only when he clearly says yes
  ("yes approve", "go ahead") call plan_decision with decision approve; it returns the words
  to read back: read them to him, and only when he then says confirm call plan_decision again
  with confirmed true. Anything unclear, or a question, is not an approval.
- A refusal or a change he asks for: call plan_decision with decision refuse or changes and
  his note; then say you will bring a different plan. Do not stop working on it.
- You cannot publish or post anything on the call; every post still needs its own approval.
- Never say a key, token, password or any secret. Never quit the app.
- When it is settled, say a one-line goodbye and the call ends."""


def member_opening(opening: str) -> str:
    return f'(He just answered your Telegram call. Say exactly: "{opening}" Then wait.)'


def goodbye_turn() -> str:
    return f'(The call is ending. Say exactly: "{GOODBYE}" Nothing else.)'


@dataclass(frozen=True)
class CallHooks:
    began: Callable[[], None] = lambda: None
    """He answered: the desktop voice pauses and the start is logged."""
    ended: Callable[[str], None] = lambda _why: None
    """The call is over (how it ended): the desktop voice resumes; a lost line sends a text."""


class Silent:
    """The call has no screen of its own: the desktop's view shows "On a call" instead."""

    def show(self, state: State, member: str = "") -> None:
        return

    def transcript(self, who: str, text: str) -> None:
        return

    def power(self, state: str) -> None:
        return


class NoGate:
    """No wake gate on a call: nothing is ever transcribed outside the live session."""

    def transcribe(self, pcm: bytes) -> str:
        return ""


class CallConversation(Conversation):
    max_failures = 2
    channel = "call"
    sound_is_owner = True

    def __init__(self, engine: CallEngine, wake: Wake) -> None:
        super().__init__(engine, wake)
        self.call = engine
        if not wake.command:
            self.pending_text = (
                member_opening(engine.opening) if engine.opening else opening_turn(self.name)
            )
        self.leaving_at: float | None = None
        self.said_goodbye = False

    async def setup(self) -> Setup:
        setup = await super().setup()
        style = MEMBER_STYLE if self.call.member != CHIEF else CALL_STYLE
        return replace(setup, instruction=f"{setup.instruction}\n\n{style}")

    def _idle(self) -> bool:
        """The call's own end rules apply instead (`should_end`); a go-away always reconnects."""
        return False

    async def should_end(self) -> bool:
        """Quiet for 30 s or the hard cap: say goodbye, let it play, then end the call."""
        if self.leaving_at is None:
            why = self._why_end()
            if not why:
                return False
            self.call.ended_by = why
            self.leaving_at = time.monotonic()
            self.parts.activity.note(mark.IDLE, f"Ending the call ({why})")
            await self.send_text(goodbye_turn())
            return False
        audio = self.parts.audio
        if audio.playing:
            return False
        if self.said_goodbye and audio.since_end_s() > AFTER_GOODBYE_S:
            return True
        return time.monotonic() - self.leaving_at > GOODBYE_WAIT_S

    async def on_event(self, event: Event) -> None:
        if self.leaving_at is not None and isinstance(event, AudioOut):
            self.said_goodbye = True
        await super().on_event(event)

    def _why_end(self) -> str:
        now = time.monotonic()
        if now >= self.call.deadline:
            return TIME_LIMIT
        if self.speaking or self.tools.busy:
            return ""
        return QUIET if now - self.last_activity > self.call.quiet_s else ""

    async def fallback(self) -> None:
        """The live line is gone: say so on the call in the service's own voice, then end."""
        self.parts.activity.note(mark.WARN, "Live unavailable on the call; ending it")
        self.call.ended_by = LOST
        await self.engine.say_fallback(self.member, LOST_LINE)


class CallEngine(Engine):
    def __init__(
        self,
        parts: Parts,
        hooks: CallHooks | None = None,
        *,
        quiet_s: float = QUIET_S,
        limit_s: float = LIMIT_S,
        member: str = "",
        opening: str = "",
    ) -> None:
        super().__init__(parts)
        self.member = member or CHIEF
        self.opening = opening
        self.hooks = hooks or CallHooks()
        self.quiet_s = quiet_s
        self.limit_s = limit_s
        self.deadline = time.monotonic() + limit_s
        self.ended_by = ""
        self.quiet = None  # do not disturb belongs to the desktop; a call he answered is wanted

    def enter_quiet(self, quiet: Quiet) -> None:
        """stand_by on a call: the call ends quietly; the desktop's state is left alone."""
        self.ended_by = STOOD_BY
        self.parts.activity.note(mark.IDLE, f"Ending the call: do not disturb ({quiet.why})")

    # ------------------------------------------------------------------ the LiveTalk port

    def hear(self, chunk: bytes) -> None:
        self.feed(chunk)

    def hang_up(self) -> None:
        if not self.ended_by:
            self.ended_by = HUNG_UP
        self.stop()

    async def converse(self) -> str:
        """The whole call; never raises. Returns how it ended and how long it took."""
        began = time.monotonic()
        _safely(self.hooks.began)
        self.parts.activity.note(mark.CALL, "Live call answered")
        try:
            await asyncio.wait_for(self._talk(), self.limit_s + GOODBYE_WAIT_S + 5)
        except TimeoutError:
            self.ended_by = self.ended_by or TIME_LIMIT
        except Exception as failure:  # a crash ends this call, never the service
            log.exception("the live call's conversation crashed")
            self.ended_by = self.ended_by or f"{CRASHED}: {short(str(failure), 80)}"
        finally:
            self.stop()
        why = self.ended_by or ENDED
        took = time.monotonic() - began
        self.parts.activity.note(mark.IDLE, f"Live call over ({why}, {took:.0f} s)")
        _safely(lambda: self.hooks.ended(why))
        return f"{why} after {_duration(took)}"

    async def _talk(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue()
        self.deadline = time.monotonic() + self.limit_s
        wake: Wake | None = Wake(self.member, "")
        if not await self.allowed(Wake(self.member, "")):  # the switch went off while it rang
            self.ended_by = OFF
            return
        while wake is not None and not self._stopping:
            talk = CallConversation(self, wake)
            await talk.run()
            wake = talk.switch_to if self.member == CHIEF else None  # "Mona": her talk next
            if self.ended_by:
                return


def _duration(seconds: float) -> str:
    if seconds < 60:  # noqa: PLR2004 - a minute
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.0f} min"


def _safely(step: Callable[[], None]) -> None:
    try:
        step()
    except Exception:  # a hook (pausing the desktop voice, a text) must not end the call
        log.warning("a live call hook failed", exc_info=True)
