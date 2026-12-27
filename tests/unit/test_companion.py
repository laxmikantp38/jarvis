"""The personal assistant's manner: modes, automatic Professional, no repetition, greetings."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings
from aos.app.team.companion import Companion
from aos.domain.team import companion as rules
from aos.domain.team.companion import Mode
from aos.domain.team.members import ASSISTANT
from aos.entrypoints.api.companion_api import register_companion_api
from aos.voice_app import manner
from aos.voice_app.live import HeardText, SaidText, TurnComplete
from aos.voice_app.manner import Greeter
from aos.voice_app.standby import Quiet
from aos.voice_app.wake import Wake
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build
from tests.unit.test_voice_engine import NAME, make, running, tone, until

ROOT = Path(__file__).resolve().parents[2]


# --- modes --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "what"),
    [
        ("Mona, be professional", "professional"),
        ("professional ho jao", "professional"),
        ("Quiet mode please.", "quiet"),
        ("Mona, be yourself again", "companion"),
        ("Stop flirting", "no_flirting"),
        ("tell him to be professional", ""),
        ("quiet", ""),
        ("be quiet", ""),
    ],
)
def test_only_a_sentence_that_is_the_request_switches(said: str, what: str) -> None:
    assert rules.asked(said, "mona") == what


def test_the_choice_is_kept_and_a_bad_value_changes_nothing(tmp_path: Path) -> None:
    store = Companion(tmp_path / "companion.json")
    assert store.mode is Mode.COMPANION and not store.settings()["greetings"]
    assert store.heard("be professional") == "professional"
    assert Companion(tmp_path / "companion.json").mode is Mode.PROFESSIONAL
    for bad in ({"mode": "rude"}, {"greet_hours": "late"}, {"pet_names": ["a\nb"]}, {"x": 1}, {}):
        assert not store.update(bad), bad
    assert not store.update({"playfulness": "high", "mode": "rude"})
    assert store.settings()["playfulness"] == "medium"
    store.heard("stop flirting")
    store.heard("be yourself")
    assert store.settings()["flirting"] and store.mode is Mode.COMPANION


def test_professional_is_automatic_on_a_call_and_for_anyone_else() -> None:
    store = Companion()
    for block in (store.manner(on_call=True), store.manner(owner_speaking=False)):
        assert "'sir'" in block and "Professional." in block and "flirtatious" not in block
    assert "flirtatious" in store.manner()
    assert "Anything written for other people" in store.manner()


def test_the_companion_carries_the_limits_and_quiet_is_one_sentence() -> None:
    store = Companion()
    block = store.manner()
    for words in (
        "never sexual or explicit",
        "bad news",
        "asks you to stop",
        "Never guilt, jealousy",
        "Never claim to be human",
        "Never flirt with anyone else",
        "never say a thing is done",
    ):
        assert words in block, words
    store.update({"mode": "quiet"})
    quiet = store.manner()
    assert "Speak only when spoken to, in one short sentence" in quiet
    assert "Pet names you may use" not in quiet


def test_recent_openers_and_pet_names_are_not_to_be_reused() -> None:
    store = Companion()
    store.replied("Morning, boss. Coffee first. Your gym is at six, try not to run.")
    block = store.manner()
    assert '"Morning, boss. Coffee first."' in block and "try not to run" in block
    assert "no pet name in your next replies" in block
    store.replied("Done.")
    store.replied("Saved for 6 pm.")
    assert "no pet name in your next" not in store.manner()
    for number in range(20):
        store.replied(f"Reply number {number} is here.")
    assert "Morning" not in store.manner()


# --- in the voice -------------------------------------------------------------------------------


def test_her_talk_has_her_manner_and_voice_and_others_are_unchanged() -> None:
    async def scenario() -> None:
        engine, connector, _api, _view, _speaker = make()
        engine.parts.companion.update({"voice": "Aoede"})

        async def script() -> None:
            engine.talk(ASSISTANT)
            await until(lambda: len(connector.setups) == 1)

        await running(engine, script)
        hers = connector.setups[0]
        assert hers.voice == "Aoede" and "Your manner right now: Companion" in hers.instruction
        assert "a natural, warm woman's voice" in hers.instruction

        engine, connector, _api, _view, _speaker = make()

        async def other() -> None:
            engine.talk("chief")
            await until(lambda: len(connector.setups) == 1)

        await running(engine, other)
        chief = connector.setups[0]
        assert chief.voice == "Charon" and "Your manner right now" not in chief.instruction
        assert "a deep, confident man's voice" in chief.instruction

    asyncio.run(scenario())


def test_an_unknown_speaker_gets_the_professional_and_cannot_switch_her() -> None:
    async def scenario() -> None:
        engine, connector, _api, _view, _speaker = make()
        engine.parts.speaker_is_owner = lambda: False

        async def script() -> None:
            engine.talk(ASSISTANT)
            await until(lambda: len(connector.sessions) == 1)
            session = connector.sessions[0]
            session.push(HeardText("quiet mode"))
            session.push(SaidText("Certainly."))
            session.push(TurnComplete())
            await until(lambda: any(t["text"] == "Certainly." for t in engine.parts.memory.turns()))

        await running(engine, script)
        assert "'sir'" in connector.setups[0].instruction
        assert engine.parts.companion.mode is Mode.COMPANION

    asyncio.run(scenario())


def test_she_switches_when_he_says_so_and_is_told_when_someone_else_speaks() -> None:
    async def scenario() -> None:
        engine, connector, _api, _view, _speaker = make()

        async def script() -> None:
            engine.talk(ASSISTANT)
            await until(lambda: len(connector.sessions) == 1)
            session = connector.sessions[0]
            engine.parts.speaker_is_owner = lambda: False
            manner.speaker_moved(engine)  # as speaker recognition would
            await until(lambda: engine.current is not None and bool(engine.current.mode_note))
            assert not any("From now on" in t for t in session.texts)  # never a turn of its own
            engine.feed(tone(0.2, 8000))
            await until(lambda: any("From now on" in t for t in session.texts))
            engine.parts.speaker_is_owner = lambda: True
            session.push(HeardText("Mona, quiet mode"))
            session.push(TurnComplete())
            await until(lambda: engine.parts.companion.mode is Mode.QUIET)

        await running(engine, script)

    asyncio.run(scenario())

    class Talk:
        member, channel, spoken_as = ASSISTANT, "desk", Mode.COMPANION

        def __init__(self) -> None:
            engine, *_rest = make()
            self.parts, self.mode_note = engine.parts, ""

        def withheld(self) -> bool:
            return False

    async def change() -> None:
        talk: Any = Talk()
        await manner.speaker_changed(talk)
        assert not talk.mode_note
        talk.parts.speaker_is_owner = lambda: False
        await manner.speaker_changed(talk)
        assert "'sir'" in talk.mode_note
        talk.mode_note = ""
        await manner.speaker_changed(talk)
        assert not talk.mode_note

    asyncio.run(change())


# --- the greeting -------------------------------------------------------------------------------


class Time:
    def __init__(self) -> None:
        self.at = 1000.0
        self.idle = 0.0


def greeter(hour_utc: int = 10, **overrides: Any) -> tuple[Greeter, Time, list[str]]:
    engine, *_rest = make(**overrides)
    engine.parts.zone = "UTC"
    engine.parts.companion.update({"greetings": True})
    said: list[str] = []
    engine.greet = said.append  # type: ignore[method-assign]
    time = Time()
    built = Greeter(
        engine,
        idle=lambda: time.idle,
        clock=lambda: time.at,
        now=lambda: datetime(2026, 12, 27, hour_utc, tzinfo=UTC),
    )
    return built, time, said


def away_and_back(built: Greeter, time: Time) -> None:
    time.at, time.idle = time.at + 60, rules.AWAY_S + 60
    built.tick()
    for _ in range(3):
        time.at, time.idle = time.at + 60, 2.0
        built.tick()


def test_he_is_greeted_once_after_a_long_break() -> None:
    built, time, said = greeter()
    away_and_back(built, time)
    assert len(said) == 1 and "away" in said[0]
    time.at += 60
    built.tick()
    assert len(said) == 1


@pytest.mark.parametrize("why", ["off", "night", "quiet_hours", "dnd", "muted", "talking", "mode"])
def test_no_greeting_when_he_should_be_left_alone(why: str) -> None:
    window = {"quiet_hours": "00:00-23:59"} if why == "quiet_hours" else {}
    built, time, said = greeter(hour_utc=23 if why == "night" else 8, **window)
    engine = built.engine
    if why == "off":
        engine.parts.companion.update({"greetings": False})
    elif why == "dnd":
        engine.quiet = Quiet.starting(10, "a call")
    elif why == "muted":
        engine.muted = True
    elif why == "talking":
        engine.talking = True
    elif why == "mode":
        engine.parts.companion.update({"mode": "quiet"})
    away_and_back(built, time)
    assert said == []


def test_a_greeting_gives_her_the_facts_and_says_nothing_when_switched_off() -> None:
    async def scenario(power: str) -> list[str]:
        engine, connector, api, _view, _speaker = make()
        api.power_state = power

        async def script() -> None:
            engine.greet("he is back after about 2 hours away")
            if power == "off":
                await asyncio.sleep(0.3)
            else:
                await until(lambda: bool(connector.sessions and connector.sessions[0].texts))

        await running(engine, script)
        assert not api.spoken  # never the refusal line unprompted
        return connector.sessions[0].texts if connector.sessions else []

    told = asyncio.run(scenario("on"))[0]
    assert "2 hours away" in told and "Speak first, in your own words" in told
    assert "no stock phrases" in told
    assert asyncio.run(scenario("off")) == []


def test_a_camera_greeting_needs_every_condition() -> None:
    every = dict.fromkeys(("enabled", "camera", "consent", "owner_enrolled", "indicator"), True)
    assert rules.camera_greeting_allowed(**every)
    for key in every:
        assert not rules.camera_greeting_allowed(**{**every, key: False})


def test_a_wake_said_with_the_mode_is_applied_before_she_answers() -> None:
    async def scenario() -> None:
        engine, connector, *_rest = make()

        async def script() -> None:
            engine._post(Wake(ASSISTANT, f"{NAME}, be professional"))
            await until(lambda: len(connector.setups) == 1)

        await running(engine, script)
        assert "Professional." in connector.setups[0].instruction

    asyncio.run(scenario())


def test_the_eval_file_has_twelve_situations_for_him_to_judge() -> None:
    cases = yaml.safe_load((ROOT / "evals" / "companion-v1.yaml").read_text(encoding="utf-8"))
    assert len(cases["cases"]) == 12
    assert len({c["id"] for c in cases["cases"]}) == 12


# --- chat and the settings page -----------------------------------------------------------------


def test_a_chat_switches_her_and_replaces_the_old_manner() -> None:
    team = build(MemoryJobs(), Desk())
    try:
        store = Companion()
        team.wiring = replace(team.wiring, companion=store)
        hers, chief = team.member(ASSISTANT), team.member("chief")
        assert hers is not None and chief is not None
        agent = SimpleNamespace(system="base")
        team._style(agent, hers)
        assert "Your manner right now: Companion" in agent.system
        team._remember_owner(hers, "personal", "Be professional", "local-ui", "j1")
        team._style(agent, hers)
        assert agent.system.count("Your manner right now") == 1
        assert "Professional." in agent.system and "flirtatious" not in agent.system
        other = SimpleNamespace(system="base")
        team._style(other, chief)
        assert "Your manner right now" not in other.system
        team._remember_owner(chief, "", "quiet mode", "local-ui", "j2")
        assert store.mode is Mode.PROFESSIONAL  # said to the chief without her name
    finally:
        team.shutdown()


def test_the_settings_page_reads_and_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    store = Companion()
    monkeypatch.setattr(Companion, "of", classmethod(lambda _cls, _env: store))
    settings = Settings()
    spoke: list[bool] = [True]
    runtime: Any = SimpleNamespace(
        settings=settings, voice_live=SimpleNamespace(say_something=lambda: spoke[0])
    )
    app = FastAPI()
    register_companion_api(app, runtime)
    port = settings.server.port
    client = TestClient(app, base_url=f"http://127.0.0.1:{port}")
    mine = {"Origin": f"http://127.0.0.1:{port}"}
    shown = client.get("/api/companion").json()
    assert shown["default_voice"] == "Despina" and "Aoede" in shown["voices"]
    sent = {"mode": "quiet", "voice": "Aoede", "greetings": True}
    assert client.post("/api/companion", json=sent, headers=mine).json()["mode"] == "quiet"
    for bad in ({"voice": "Nobody"}, {"camera_greeting": True}, {"mode": "x"}):
        assert client.post("/api/companion", json=bad, headers=mine).status_code == 400, bad
    assert client.post("/api/companion", json=sent).status_code == 403
    assert client.post("/api/companion/say", headers=mine).status_code == 200
    spoke[0] = False
    assert client.post("/api/companion/say", headers=mine).status_code == 409
