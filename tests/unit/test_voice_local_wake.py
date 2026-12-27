"""The local wake word with a fake detector: nothing is transcribed or sent before a wake."""

from __future__ import annotations

import asyncio
import math
from array import array
from pathlib import Path
from typing import Any

import pytest

from aos.voice_app import local_wake, voice_test
from aos.voice_app.choices import VoiceChoices
from aos.voice_app.detector import DetectorUnavailable, keyword_lines
from aos.voice_app.engine import Engine
from aos.voice_app.keywords import Name, names_of, sensitivity_of, tuning
from aos.voice_app.live import HeardText
from aos.voice_app.local_wake import LocalGate
from aos.voice_app.look import State
from aos.voice_app.persona import greeting_turn
from aos.voice_app.standby import Quiet
from aos.voice_app.wake import BLOCK_SAMPLES, SAMPLE_RATE, Person
from tests.unit.test_voice_clap import double_clap
from tests.unit.test_voice_engine import (
    NAME,
    PEOPLE,
    FakeConnector,
    FakeSpeaker,
    feed,
    make,
    running,
    tone,
    until,
)

STEP = BLOCK_SAMPLES * 2
WAKE_NAMES = {"mona": "assistant"}
NAMES = names_of(NAME, PEOPLE, WAKE_NAMES)
MARKS = {1000 + i: n.name for i, n in enumerate(NAMES)}


def called(name: str) -> bytes:
    """One chunk the fake detector hears as `name` (a level no tone here has)."""
    value = next(v for v, n in MARKS.items() if n == name)
    return array("h", [value] * BLOCK_SAMPLES).tobytes()


QUIET = tone(1.6, 20)
SENTENCE = tone(1.024, 8000)  # whole chunks, so a mark after it stays one


class FakeDetector:
    def __init__(self) -> None:
        self.fed = 0

    def feed(self, chunk: bytes) -> str | None:
        self.fed += 1
        samples = array("h", chunk)
        return MARKS.get(samples[0]) if samples and samples[0] == samples[-1] else None

    def reset(self) -> None:
        return


def local(
    detector: FakeDetector | None = None,
    speaker: FakeSpeaker | None = None,
    missing: bool = False,
    **settings: Any,
) -> tuple[Engine, FakeConnector, Any, Any, FakeSpeaker, LocalGate]:
    engine, connector, api, view, made = make(
        heard=settings.pop("heard", ""), wake_engine="local", **settings
    )
    speaker = speaker or made
    engine.parts.audio = speaker
    fake = detector or FakeDetector()

    def build() -> FakeDetector:
        if missing:
            raise DetectorUnavailable("model not installed")
        return fake

    gate = LocalGate(NAMES, build, speaker)
    engine.parts.local = gate
    return engine, connector, api, view, speaker, gate


def calls(engine: Engine) -> int:
    return engine.parts.transcriber.calls  # type: ignore[attr-defined,no-any-return]


@pytest.mark.parametrize(
    ("name", "voice", "member"),
    [
        (NAME.lower(), "Charon", "chief"),
        ("zoya", "Leda", "producer"),
        ("mona", "Despina", "assistant"),
    ],
)
def test_each_name_opens_its_member_and_greets_for_the_name_alone(
    name: str, voice: str, member: str
) -> None:
    engine, connector, _api, view, speaker, gate = local()

    async def script() -> None:
        feed(engine, tone(0.5, 20))
        engine.feed(called(name))
        feed(engine, QUIET)
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))

    asyncio.run(running(engine, script))
    assert connector.setups[0].voice == voice
    assert f"PERSONA OF {member}" in connector.setups[0].instruction
    assert connector.sessions[0].texts[0] == greeting_turn()
    assert calls(engine) == 0
    assert speaker.played[0] == local_wake.chime()
    assert any(state is State.WAKE for state, _who in view.states)
    assert gate.counters.detections == {name: 1}
    assert gate.last_wake is not None and gate.last_wake[1] == name


def test_the_sentence_said_with_the_name_is_sent_from_just_before_it() -> None:
    engine, connector, _api, _view, _speaker, _gate = local(wake_sound=False)
    before = tone(0.6, 3000)
    mark = called(NAME.lower())

    async def script() -> None:
        feed(engine, before)
        engine.feed(mark)
        feed(engine, SENTENCE)
        await until(lambda: bool(connector.sessions))
        await until(lambda: len(b"".join(connector.sessions[0].audio)) >= len(before + SENTENCE))

    asyncio.run(running(engine, script))
    sent = b"".join(connector.sessions[0].audio)
    assert sent.startswith(before + mark + SENTENCE[:STEP])
    assert greeting_turn() not in connector.sessions[0].texts
    assert calls(engine) == 0


def test_the_buffers_are_bounded() -> None:
    ring = local_wake.Ring(1.0)
    for _ in range(100):
        ring.add(bytes(STEP))
    assert len(ring.last(10)) <= SAMPLE_RATE * 2 + STEP
    capture = local_wake.Capture()
    for _ in range(600):
        capture.keep(bytes(STEP))
    assert len(capture.audio) <= int(local_wake.CAPTURE_MAX_S * SAMPLE_RATE) * 2 + STEP


def test_the_name_in_the_transcript_is_not_answered_twice_and_team_still_switches() -> None:
    engine, connector, _api, _view, _speaker, _gate = local()

    async def script() -> None:
        engine.feed(called(NAME.lower()))
        feed(engine, SENTENCE)
        await until(lambda: bool(connector.sessions and connector.sessions[0].audio))
        connector.sessions[0].push(HeardText(f"{NAME}, "))
        await asyncio.sleep(0.1)
        assert connector.sessions[0].texts == []
        connector.sessions[0].push(HeardText("team Zoya what is up"))
        await until(lambda: len(connector.sessions) == 2 and bool(connector.sessions[1].audio))

    asyncio.run(running(engine, script))
    assert connector.setups[1].voice == "Leda"
    assert SENTENCE[:STEP] in b"".join(connector.sessions[1].audio)
    assert calls(engine) == 0


def test_room_talk_is_never_transcribed_or_sent() -> None:
    engine, connector, _api, _view, _speaker, gate = local()

    async def script() -> None:
        for _ in range(3):
            feed(engine, SENTENCE + QUIET)
        await until(lambda: gate.detector.fed > 50)  # type: ignore[union-attr]
        await asyncio.sleep(0.1)

    asyncio.run(running(engine, script))
    assert connector.setups == []
    assert calls(engine) == 0


def test_a_missing_model_never_uses_the_cloud_and_claps_still_work() -> None:
    engine, connector, _api, _view, _speaker, gate = local(missing=True, heard=f"{NAME}!")

    async def script() -> None:
        feed(engine, tone(0.3, 30) + SENTENCE + QUIET)
        await asyncio.sleep(0.2)
        assert connector.setups == []
        feed(engine, double_clap())
        await until(lambda: bool(connector.sessions))

    asyncio.run(running(engine, script))
    assert gate.problem == "model not installed"
    assert calls(engine) == 0


def test_one_call_wakes_once_and_our_own_voice_never() -> None:
    speaker = FakeSpeaker()
    gate = LocalGate(NAMES, FakeDetector, speaker)
    assert gate.feed(called("zoya")) is not None
    assert gate.feed(called("zoya")) is None  # refractory
    gate.refractory_s = 0.0
    speaker.since_end_s = lambda: 0.1  # type: ignore[method-assign]  # inside the echo tail
    assert gate.feed(called("zoya")) is None
    assert gate.counters.detections == {"zoya": 1}


def test_do_not_disturb_transcribes_only_an_utterance_with_the_name() -> None:
    engine, connector, _api, _view, _speaker, gate = local(heard="so anyway")
    engine.quiet = Quiet.starting(60, "")
    gate.refractory_s = 0.0

    async def script() -> None:
        feed(engine, SENTENCE + QUIET)
        engine.feed(called("zoya"))  # a team name is not the assistant's
        feed(engine, QUIET)
        await asyncio.sleep(0.2)
        assert calls(engine) == 0
        engine.feed(called(NAME.lower()))
        feed(engine, QUIET)
        await until(lambda: calls(engine) == 1)
        assert connector.setups == [] and engine.quiet is not None
        engine.parts.transcriber.heard = f"{NAME}, I'm back"  # type: ignore[attr-defined]
        engine.feed(called(NAME.lower()))
        feed(engine, SENTENCE + QUIET)
        await until(lambda: bool(connector.sessions))

    asyncio.run(running(engine, script))
    assert engine.quiet is None


def test_nothing_is_heard_while_muted() -> None:
    engine, connector, _api, _view, _speaker, gate = local()

    async def script() -> None:
        engine.mute(True)
        engine.feed(called(NAME.lower()))
        await asyncio.sleep(0.2)

    asyncio.run(running(engine, script))
    assert connector.setups == [] and gate.counters.detections == {}


def test_names_come_from_configuration_and_short_ones_need_hey() -> None:
    people = [*PEOPLE, Person("intern", "Bo Rao", "Intern")]
    found = {n.name: n for n in names_of(NAME, people, {"computer": "producer", "x": "nobody"})}
    assert found["bo"].phrases == ("hey bo",) and found["bo"].member == "intern"
    assert found["computer"].member == "producer" and found["computer"].primary
    assert found["zoya"].phrases == ("zoya",) and not found["zoya"].primary
    assert found[NAME.lower()].member == "chief" and "x" not in found


def test_the_keyword_file_carries_each_names_sensitivity() -> None:
    names = [Name("zoya", "producer", ("zoya",), False), Name("odd", "qa", ("odd",), False)]
    text, labels = keyword_lines(names, {"zoya": 1.0}, lambda p: [f"_{p}"], {"_ZOYA"})
    assert text == "_ZOYA :2.0 #0.05 @k0\n" and labels == {"k0": "zoya"}
    assert tuning(0.5) == (1.5, 0.15)
    assert sensitivity_of("zoya", 0.5, {"Zoya": 0.2}, {"zoya": 7}) == 1.0


def test_picks_are_kept_in_the_state_folder(tmp_path: Path) -> None:
    path = tmp_path / "voice_choices.json"
    VoiceChoices(path).set_input_device("Desk mic")
    VoiceChoices(path).set_sensitivity("zoya", 0.8)
    again = VoiceChoices(path)
    assert again.input_device("other") == "Desk mic"
    assert again.sensitivity() == {"zoya": 0.8}
    assert VoiceChoices(tmp_path / "none.json").input_device("other") == "other"


def test_the_tuning_report_counts_hits_false_wakes_and_suggests(tmp_path: Path) -> None:
    assert voice_test.expected_from("zoya_01", ["zoya", NAME.lower()]) == "zoya"
    assert voice_test.expected_from("talk_1", ["zoya"]) == ""
    call = SENTENCE + called("zoya") + QUIET
    takes = [
        voice_test.Recording("zoya", call, 2),
        voice_test.Recording("", called("mona") + QUIET, 0),
    ]
    rows = {r.name: r for r in voice_test.judge(FakeDetector(), ["zoya", "mona"], takes)}
    assert (rows["zoya"].hits, rows["zoya"].misses, rows["mona"].false) == (1, 1, 1)
    assert math.isclose(rows["zoya"].delays[0], STEP / 2 / SAMPLE_RATE, abs_tol=0.07)
    assert voice_test.suggest(lambda _l: FakeDetector(), ["zoya"], takes) == {"zoya": 0.5}
    assert "zoya" in voice_test.table(list(rows.values()), 2.0)
