"""A long story aloud: part after part for its time, then she asks, and silence ends the talk."""

from __future__ import annotations

import asyncio
from array import array
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from aos.app.team.companion import Companion
from aos.voice_app import story_time
from aos.voice_app.conversation import Conversation
from aos.voice_app.live import ToolCall
from aos.voice_app.persona import TOOLS
from aos.voice_app.sleep_music import RATE, SleepMusic
from aos.voice_app.wake import Wake
from tests.unit.test_voice_engine import make


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


class Talk(SimpleNamespace):
    """What `story_time` needs of a conversation."""

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    made = Clock()
    monkeypatch.setattr(story_time, "time", made)
    return made


def talk() -> Any:
    voice = SimpleNamespace(playing=False, since_end_s=lambda: 1e9, under=None)
    return Talk(
        story=None, hush=False, speaking=False, generating=False, waiting_since=None, sent=[],
        heard_at=0.0, echo=SimpleNamespace(available=True),
        tools=SimpleNamespace(busy=False),
        parts=SimpleNamespace(audio=voice, companion=Companion()),
    )  # fmt: skip


def tick(one: Any, clock: Clock, after: float) -> bool | None:
    clock.now += after
    return asyncio.run(story_time.tick(one))


def test_a_business_story_is_a_real_one_and_the_next_is_another(clock: Clock) -> None:
    her = talk()
    first = story_time.run(her, {"do": "start", "business": True})["real_story"]
    second = story_time.run(her, {"do": "next"})["real_story"]
    assert "True facts:" in first
    assert first != second
    assert tick(her, clock, 120) is False
    assert "do=next" in her.sent[-1]
    assert "real_story" not in story_time.run(talk(), {"do": "start"}), "a child's story is hers"


def test_it_goes_on_for_fifteen_minutes_then_asks_and_silence_ends_it(clock: Clock) -> None:
    her = talk()
    assert story_time.run(her, {"do": "start"})["minutes"] == 15
    assert tick(her, clock, 1) is False
    assert her.sent == [], "she is given time to begin"
    assert tick(her, clock, 120) is False
    assert "next part" in her.sent[-1]
    her.generating = True
    assert tick(her, clock, 60) is False
    assert len(her.sent) == 1, "never over her own voice"
    her.generating = False
    assert tick(her, clock, 600) is False
    assert "slowly to its end" in her.sent[-1]
    assert tick(her, clock, 180) is False
    assert "continue or end" in her.sent[-1]
    assert tick(her, clock, 30) is False
    assert tick(her, clock, 20) is True, "no answer: he is asleep"
    assert len(her.sent) == 3


def test_he_says_continue_or_end(clock: Clock) -> None:
    her = talk()
    story_time.run(her, {"do": "start", "minutes": 1})
    tick(her, clock, 61)
    assert "continue or end" in her.sent[-1]
    story_time.run(her, {"do": "continue"})
    assert tick(her, clock, 100) is False
    assert "next part" in her.sent[-1]
    story_time.run(her, {"do": "end"})
    assert tick(her, clock, 100) is None


def test_stop_ends_the_story_and_his_words_come_first(clock: Clock) -> None:
    her = talk()
    story_time.run(her, {"do": "start"})
    clock.now += 100
    her.heard_at = clock.now
    assert tick(her, clock, 3) is False
    assert her.sent == []
    her.hush = True
    assert tick(her, clock, 60) is None
    assert her.story is None


def test_a_real_talk_stays_open_for_the_story_and_only_she_has_the_tool() -> None:
    engine, *_ = make()
    her = Conversation(engine, Wake("assistant", "ek kahani sunao"))
    assert story_time.DECLARATION in story_time.offered(her, TOOLS)
    kiara = Conversation(engine, Wake("engineer", "hi"))
    assert story_time.offered(kiara, TOOLS) == TOOLS
    her.last_activity = -1e9
    assert her._idle()

    async def script() -> None:
        call = ToolCall("1", story_time.NAME, {"do": "start"})
        assert (await her.tools.result(call))["status"] == "done"
        assert not her._idle()
        assert not await her.should_end()

    asyncio.run(script())


@pytest.fixture
def quick_music(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(story_time, "SleepMusic", lambda: SleepMusic(np.full(RATE, 500.0)))


@pytest.mark.usefixtures("quick_music")
def test_at_bedtime_music_plays_under_it_and_fades_before_the_talk_closes(clock: Clock) -> None:
    her = talk()
    assert story_time.run(her, {"do": "start", "minutes": 1, "music": True})["music"]
    music = her.story.music
    assert her.parts.audio.under == music.mix
    tick(her, clock, 61)
    assert tick(her, clock, 30) is False
    assert not music.leaving
    assert tick(her, clock, 10) is False
    assert music.leaving, "it fades while he sleeps"
    assert story_time.run(her, {"do": "continue"})["music"]
    assert not music.leaving, "he was awake: the same music comes back"
    assert not story_time.run(her, {"do": "music", "music": False})["music"]
    assert music.leaving
    assert her.story is not None, "the story goes on without it"


@pytest.mark.usefixtures("quick_music")
def test_no_music_unless_asked_or_when_the_mic_would_hear_it(clock: Clock) -> None:
    her = talk()
    assert not story_time.run(her, {"do": "start"})["music"]
    her.echo.available = False
    assert not story_time.run(her, {"do": "start", "music": True})["music"]
    assert her.parts.audio.under is None


def test_the_music_is_soft_fades_and_never_breaks_the_voice() -> None:
    music = SleepMusic(np.full(RATE, 500.0, np.float32))
    voice = array("h", [32700] * RATE).tobytes()
    assert max(array("h", music.mix(bytes(RATE * 2), 1.0))) == 100, (
        "one second of a five second fade"
    )
    for _ in range(5):
        loud = array("h", music.mix(voice, 1.0))
    assert max(loud) == 32767, "too loud is held, never wrapped round"
    music.fade_out(1.0)
    music.mix(voice, 1.0)
    assert music.mix(voice, 1.0) == voice
