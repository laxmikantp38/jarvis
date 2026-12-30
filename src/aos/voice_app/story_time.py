"""A long story aloud: told part after part for the time he asked, then she asks him.

A live reply is a few minutes at most and the model has no clock, so the time is kept here. The
`story_time` tool starts it; each time a part ends, a system note asks for the next one. When the
time is up she asks whether to go on or end. No answer means he is asleep: the talk closes
without a sound. A stop word ends the story at once. At bedtime, and under a
business story, soft music plays (`sleep_music`); it fades away before the talk closes.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date
from itertools import count
from typing import TYPE_CHECKING, Any

from aos.domain.team.business_stories import of_the_day, real_story
from aos.domain.team.members import ASSISTANT
from aos.voice_app.sleep_music import FADE_OUT_S, SleepMusic

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation

NAME = "story_time"
MINUTES = 15.0
LONGEST = 60.0
BREATH_S = 2.0
"""Between two parts, so he can say something."""
HEARD_S = 6.0
"""After his last word, before the story goes on by itself."""
ANSWER_S = 45.0
"""For his answer to "go on or end?"; then he is taken to be asleep."""
START_S = 8.0
"""For her to begin a part before she could be asked for another."""
QUICK_FADE_S = 1.5
NEAR_END_S = 180.0
_told = count()
"""How many real stories she was given since the start: the next one is always another."""

DECLARATION: dict[str, Any] = {
    "name": NAME,
    "description": "Keeps the time of a long story told aloud. Call do=start before a bedtime, "
    "business or long story. When he is asked and says go on: do=continue. When he wants it "
    "over, or says good night: do=end. For a business or motivating story: business=true on "
    "start gives you a real one with its true facts, and do=next gives another. "
    "Music on or off during a story: do=music.",
    "parameters": {
        "type": "object",
        "properties": {
            "do": {"type": "string", "enum": ["start", "continue", "next", "end", "music"]},
            "minutes": {"type": "number", "description": "only when he gave a length (default 15)"},
            "business": {"type": "boolean", "description": "a real business story"},
            "music": {
                "type": "boolean",
                "description": "soft sleep music under it: true only at bedtime (his or a "
                "child's) or for a business story, else false; false when he does not want it",
            },
        },
        "required": ["do"],
    },
}


@dataclass
class StoryTime:
    until: float
    told_at: float
    """When she was last told to go on."""
    music: SleepMusic | None = None
    asked_at: float | None = None
    business: bool = False


def offered(talk: Conversation, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only she tells stories, and a phone call has its own time limit."""
    return [*tools, DECLARATION] if talk.member == ASSISTANT and talk.desk else tools


def run(talk: Conversation, args: dict[str, Any]) -> dict[str, Any]:
    do = str(args.get("do", ""))
    if do == "end":
        _over(talk, FADE_OUT_S)
        return {"status": "done", "note": "say a short, soft good night and nothing more"}
    if do == "music" and talk.story is not None:
        playing = _music(talk, talk.story, args.get("music") is True)
        return {"status": "done", "music": playing, "note": "go on with the story"}
    if do == "next" and talk.story is not None:
        talk.story.business = True
        return {"status": "done", "real_story": _real(), "note": "tell this one now, part by part"}
    if do not in {"start", "continue", "next"}:
        return {"status": "failed", "reason": "do is start, continue, next, end, or music"}
    try:
        minutes = float(args.get("minutes") or MINUTES)
    except (TypeError, ValueError):
        minutes = MINUTES
    minutes = min(max(minutes, 1.0), LONGEST)
    now = time.monotonic()
    before = talk.story.music if talk.story is not None else None
    fresh = args.get("business") is True or do == "next"
    business = fresh or (talk.story is not None and talk.story.business)
    story = StoryTime(now + minutes * 60, now, music=before, business=business)
    wanted = args.get("music", before is not None) is True
    playing = _music(talk, story, wanted)
    talk.story = story
    return {
        "status": "done",
        "minutes": round(minutes),
        "music": playing,
        **({"real_story": _real()} if fresh else {}),
        "note": "tell the next part now, about two minutes; do not mention the time or this tool. "
        "You are told when to go on and when to ask him",
    }


def _real() -> str:
    return real_story(of_the_day(date.today()) + next(_told)).told()


def _music(talk: Conversation, story: StoryTime, wanted: bool) -> bool:
    """Whether it plays now. Only with echo cancellation: else the mic would hear it as talk."""
    if not wanted:
        if story.music is not None:
            story.music.fade_out(QUICK_FADE_S)
            story.music = None
        return False
    if talk.echo is None or not talk.echo.available:
        return False
    if story.music is None:
        story.music = SleepMusic()
        speaker: Any = talk.parts.audio  # the desk's own `Speaker`: a call has no stories
        speaker.under = story.music.mix
    else:
        story.music.fade_in()
    return True


def _over(talk: Conversation, fade_s: float) -> None:
    if talk.story is not None and talk.story.music is not None:
        talk.story.music.fade_out(fade_s)
    talk.story = None


async def tick(talk: Conversation) -> bool | None:
    """Checked with every tick of the talk: None without a story, True when the talk is over."""
    story = talk.story
    if story is None:
        return None
    if talk.hush:  # "stop": the story is over, the talk goes on
        _over(talk, QUICK_FADE_S)
        return None
    now, voice = time.monotonic(), talk.parts.audio
    if talk.speaking or voice.playing or talk.generating or talk.waiting_since or talk.tools.busy:
        return False
    silent, his = voice.since_end_s(), now - talk.heard_at
    if story.asked_at is not None:
        waited = min(silent, his, now - story.asked_at)
        if story.music is not None and not story.music.leaving and waited > ANSWER_S - FADE_OUT_S:
            story.music.fade_out()
        return waited > ANSWER_S + 1
    if silent < BREATH_S or his < HEARD_S or now - story.told_at < START_S:
        return False
    left, story.told_at = story.until - now, now
    if left <= 0:
        story.asked_at = now
    await talk.send_text(_note(left, story.business))
    return False


def _note(left: float, business: bool = False) -> str:
    if left <= 0:
        what = (
            "The time is up. Close this part gently, then ask him softly, in one short sentence, "
            "whether to continue or end. If he says continue, call story_time with do=continue; "
            "if he says end, call it with do=end. Then wait."
        )
    elif left < NEAR_END_S:
        what = "Go on, and bring the story slowly to its end; softer and slower now."
    else:
        what = (
            "Go straight on with the next part, about two minutes. If that story is finished, "
            + (
                "call story_time with do=next for another real one. "
                if business
                else "begin another of the same kind. "
            )
            + "Do not greet, sum up or ask anything."
        )
    return f"(System note, not from him; never read it out. {what})"
