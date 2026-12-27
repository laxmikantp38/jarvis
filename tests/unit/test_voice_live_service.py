"""The voice inside the service: start, mute, crash isolation, the API and the state events.

Fakes only: no mic, no speaker, no network.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings, VoiceAppSettings
from aos.app.events.bus import EventBus
from aos.domain.events.entry import LogEvent
from aos.entrypoints.api.event_pages import frame
from aos.entrypoints.api.voice_live_api import register_voice_live_api
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.voice_app.activity import Activity
from aos.voice_app.look import State
from aos.voice_app.view import StateView
from aos.voice_app.wake import Person
from aos.voice_app.wiring import App

SAME = {"Origin": "http://127.0.0.1:8420"}
NAME = "Marvis"


def until(check: Callable[[], bool], timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting")
        time.sleep(0.01)


class FakeEngine:
    def __init__(self, crash: bool = False) -> None:
        self.crash = crash
        self.stopped = threading.Event()
        self.muted: list[bool] = []
        self.quiet: object | None = None

    @property
    def stopping(self) -> bool:
        return self.stopped.is_set()

    def run(self) -> None:
        if self.crash:
            raise RuntimeError("boom")
        self.stopped.wait(5)

    def stop(self) -> None:
        self.stopped.set()


class FakeMic:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.is_open = False

    def close(self) -> None:
        self.is_open = False


class FakeApp:
    """Stands in for `aos.voice_app.wiring.App`."""

    def __init__(self, view: StateView, engine: FakeEngine | None, mic: FakeMic) -> None:
        self.view, self.engine, self.mic = view, engine, mic
        self.closed = False

    def open_camera(self) -> None: ...

    def open_mic(self) -> bool:
        if not self.mic.ok:
            self.view.mic(False)
            self.view.fail("no microphone found")
            return False
        self.mic.is_open = True
        self.view.mic(True)
        return True

    def set_muted(self, muted: bool) -> None:
        if muted:
            self.mic.close()
            self.view.mic(False)
            self.view.show(State.MUTED)
        else:
            self.view.show(State.LISTENING)
            self.open_mic()

    def close(self) -> None:
        self.closed = True
        self.mic.close()
        if self.engine is not None:
            self.engine.stop()


class Builder:
    def __init__(self, crash_first: bool = False, mic_ok: bool = True, keys: bool = True) -> None:
        self.crash_first, self.mic_ok, self.keys = crash_first, mic_ok, keys
        self.apps: list[FakeApp] = []

    def __call__(self, _settings: Settings, _activity: Activity, view: StateView) -> FakeApp:
        engine = FakeEngine(crash=self.crash_first and not self.apps) if self.keys else None
        if engine is None:
            view.fail("Missing key gemini_api_key")
        app = FakeApp(view, engine, FakeMic(self.mic_ok))
        self.apps.append(app)
        return app


def settings(**voice: Any) -> Settings:
    return Settings.model_construct(
        agent_name=NAME, voice_app=VoiceAppSettings(**voice), server=Settings().server
    )


@pytest.fixture
def published() -> list[dict[str, Any]]:
    return []


def started(
    published: list[dict[str, Any]], builder: Builder, power: str = "on", **voice: Any
) -> VoiceLive:
    live = VoiceLive()
    live.start(settings(**voice), published.append, lambda: power, builder)
    return live


# --- the service voice ------------------------------------------------------------------


def test_it_starts_listening_with_the_mic_open(published: list[dict[str, Any]]) -> None:
    builder = Builder()
    live = started(published, builder)
    try:
        state = live.snapshot()
        assert state["state"] == "listening"
        assert state["mic_ok"] is True and state["muted"] is False
        assert state["text"] == f"Listening for '{NAME}'"
        assert builder.apps[0].mic.is_open
        assert any(p["mic_ok"] for p in published)
    finally:
        live.stop()
    assert builder.apps[0].closed
    assert builder.apps[0].engine is not None and builder.apps[0].engine.stopping


def test_turned_off_in_settings_nothing_is_built(published: list[dict[str, Any]]) -> None:
    builder = Builder()
    live = VoiceLive()
    assert live.start(settings(enabled=False), published.append, lambda: "on", builder) is False
    assert builder.apps == []
    assert live.snapshot()["state"] == "off"
    assert live.snapshot()["enabled"] is False
    assert live.set_muted(True)["state"] == "off"


def test_mute_closes_the_mic_and_unmute_opens_it(published: list[dict[str, Any]]) -> None:
    builder = Builder()
    live = started(published, builder)
    try:
        muted = live.set_muted(True)
        assert muted["state"] == "muted" and muted["muted"] is True
        assert muted["mic_ok"] is False and muted["text"] == "Muted"
        assert not builder.apps[0].mic.is_open
        assert published[-1]["state"] == "muted"
        back = live.set_muted(False)
        assert back["state"] == "listening" and back["muted"] is False
        assert builder.apps[0].mic.is_open
        assert len(builder.apps) == 1  # the same engine: no restart for a plain unmute
    finally:
        live.stop()


def test_start_muted_keeps_the_mic_closed(published: list[dict[str, Any]]) -> None:
    builder = Builder()
    live = started(published, builder, start_muted=True)
    try:
        assert live.snapshot()["state"] == "muted"
        assert not builder.apps[0].mic.is_open
    finally:
        live.stop()


def test_no_microphone_is_an_error_and_the_service_carries_on(
    published: list[dict[str, Any]],
) -> None:
    live = started(published, Builder(mic_ok=False))
    try:
        state = live.snapshot()
        assert state["state"] == "error"
        assert state["text"] == "no microphone found"
        assert state["mic_ok"] is False
    finally:
        live.stop()


def test_a_crash_is_caught_shown_and_retried_on_unmute(published: list[dict[str, Any]]) -> None:
    builder = Builder(crash_first=True)
    live = started(published, builder)
    try:
        until(lambda: live.snapshot()["state"] == "error")
        assert "boom" in live.snapshot()["text"]
        assert live.snapshot()["mic_ok"] is False
        live.set_muted(True)
        again = live.set_muted(False)
        assert len(builder.apps) == 2  # started again
        assert again["state"] == "listening"
        assert builder.apps[0].closed
    finally:
        live.stop()


def test_a_builder_failure_never_raises(published: list[dict[str, Any]]) -> None:
    def broken(*_args: Any) -> FakeApp:
        raise OSError("PortAudio missing")

    live = VoiceLive()
    live.start(settings(), published.append, lambda: "on", broken)  # type: ignore[arg-type]
    assert live.snapshot()["state"] == "error"
    assert "PortAudio missing" in live.snapshot()["text"]
    live.stop()


def test_missing_keys_show_why(published: list[dict[str, Any]]) -> None:
    live = started(published, Builder(keys=False))
    try:
        assert live.snapshot()["state"] == "error"
        assert "gemini_api_key" in live.snapshot()["text"]
        assert live.set_muted(True)["state"] == "muted"
    finally:
        live.stop()


def test_a_switched_off_service_shows_grey(published: list[dict[str, Any]]) -> None:
    live = started(published, Builder(), power="off")
    try:
        state = live.snapshot()
        assert state["state"] == "off"
        assert state["text"] == f"{NAME} is off"
        assert live.set_muted(True)["state"] == "muted"  # muted still shows as muted
    finally:
        live.stop()


# --- the view ---------------------------------------------------------------------------


def test_the_view_publishes_each_state_and_the_level_only_while_speaking() -> None:
    sent: list[dict[str, Any]] = []
    view = StateView(sent.append, NAME)
    view.follow_level(lambda: 6000.0)
    try:
        view.show(State.WAKE, "Zoya")
        assert sent[-1]["state"] == "wake" and sent[-1]["member"] == "Zoya"
        view.show(State.SPEAKING, "Zoya")
        until(lambda: sum(1 for s in sent if s["state"] == "speaking") >= 3)
        assert max(s["level"] for s in sent) == 1.0
        assert sent[-1]["text"] == "Zoya is speaking"
        view.show(State.LISTENING, "Zoya")
        settled = len(sent)
        time.sleep(0.3)
        assert len(sent) == settled  # no level updates while not speaking
        assert sent[-1]["level"] == 0.0
    finally:
        view.close()


def test_transcripts_are_never_published() -> None:
    sent: list[dict[str, Any]] = []
    StateView(sent.append, NAME).transcript("You", "my bank password is …")
    assert sent == []


# --- the API ----------------------------------------------------------------------------


def client_for(live: VoiceLive) -> TestClient:
    runtime = SimpleNamespace(voice_live=live, settings=Settings())
    app = FastAPI()
    register_voice_live_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8420")


def test_the_api_reads_and_mutes(published: list[dict[str, Any]]) -> None:
    live = started(published, Builder())
    try:
        client = client_for(live)
        body = client.get("/api/voice/live").json()
        assert {"state", "muted", "member", "mic_ok"} <= set(body)
        assert body["state"] == "listening"
        muted = client.post("/api/voice/live", json={"muted": True}, headers=SAME)
        assert muted.status_code == 200 and muted.json()["muted"] is True
        assert client.get("/api/voice/live").json()["state"] == "muted"
        assert (
            client.post("/api/voice/live", json={"muted": False}, headers=SAME).json()["state"]
            == "listening"
        )
    finally:
        live.stop()


def test_the_api_refuses_other_sites_and_bad_bodies() -> None:
    client = client_for(VoiceLive())
    assert client.post("/api/voice/live", json={"muted": True}).status_code == 403
    bad = client.post("/api/voice/live", json={"muted": "yes"}, headers=SAME)
    assert bad.status_code == 400
    assert client.get("/api/voice/live").json()["state"] == "off"


# --- the events -------------------------------------------------------------------------


class NoLog:
    def __init__(self) -> None:
        self.appended = 0

    def append(self, *_args: Any, **_kwargs: Any) -> LogEvent:
        self.appended += 1
        raise AssertionError("a voice state must never be logged")


def test_voice_state_is_broadcast_live_and_never_logged() -> None:
    repo = NoLog()
    bus = EventBus(repo, lambda: datetime(2026, 12, 6, tzinfo=UTC))  # type: ignore[arg-type]
    sub = bus.subscribe()
    event = bus.broadcast("voice.state", {"state": "muted"})
    assert event is not None and event.id == 0
    got = sub.get(0.1)
    assert isinstance(got, LogEvent) and got.data == {"state": "muted"}
    assert bus.emit("voice.state", data={"state": "speaking"}) is not None  # routed, not logged
    assert repo.appended == 0
    assert bus.broadcast("task.created", {}) is None  # only transient types


def test_a_broadcast_frame_has_no_id() -> None:
    at = datetime(2026, 12, 6, tzinfo=UTC)
    live = frame(LogEvent(id=0, at=at, type="voice.state", data={"state": "wake"}))
    assert not live.startswith("id:")
    assert live.startswith("event: voice.state\n")
    logged = frame(LogEvent(id=7, at=at, type="task.created"))
    assert logged.startswith("id: 7\nevent: task.created\n")


# --- the Talk button --------------------------------------------------------------------

TALK = "/api/voice/live/talk"


def talking(
    published: list[dict[str, Any]], power: str = "on"
) -> tuple[VoiceLive, TestClient, SimpleNamespace, list[str | None]]:
    """The real `App.talk` over a stand-in engine that only notes what it was asked."""
    live = started(published, Builder(), power=power)
    asked: list[str | None] = []
    assert live._view is not None
    engine = SimpleNamespace(
        loop=object(), muted=False, quiet=None, talking=False, who=None, talk=asked.append,
        display=lambda key: key.title(), stop=lambda: None,
    )  # fmt: skip
    people = [Person("chief", NAME, "Chief of Staff"), Person("producer", "Zoya", "Producer")]
    live._app = App(  # type: ignore[assignment]
        activity=Activity(console=False), view=live._view, speaker=FakeMic(), people=people,  # type: ignore[arg-type]
        engine=engine,  # type: ignore[arg-type]
    )  # fmt: skip
    return live, client_for(live), engine, asked


def test_talk_opens_without_the_wake_word(published: list[dict[str, Any]]) -> None:
    live, client, _, asked = talking(published)
    try:
        body = client.post(TALK, json={}, headers=SAME)
        assert body.status_code == 200 and body.json()["ok"] is True
        assert body.json()["state"] == "wake"  # shown at once
        assert client.post(TALK, json={"member": "producer"}, headers=SAME).status_code == 200
        assert asked == [None, "producer"]
        assert client.post(TALK, json={}).status_code == 403  # another site
        assert client.post(TALK, json={"member": 3}, headers=SAME).status_code == 400
    finally:
        live.stop()


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"muted": True}, "muted"),
        ({"quiet": object()}, "Do not disturb"),
        ({"talking": True}, "already open"),
        ({"loop": None}, "not ready"),
    ],
)
def test_talk_says_why_it_may_not(
    published: list[dict[str, Any]], change: dict[str, Any], why: str
) -> None:
    live, client, engine, asked = talking(published)
    try:
        vars(engine).update(change)
        refused = client.post(TALK, json={}, headers=SAME)
        assert refused.status_code == 409 and why in refused.json()["message"]
        assert asked == []
    finally:
        live.stop()


def test_talk_is_refused_while_off_on_a_call_or_for_nobody(published: list[dict[str, Any]]) -> None:
    live, client, _, asked = talking(published, power="off")
    try:
        assert "system is off" in client.post(TALK, json={}, headers=SAME).json()["message"]
    finally:
        live.stop()
    live, client, _, asked = talking(published)
    try:
        who = client.post(TALK, json={"member": "stranger"}, headers=SAME)
        assert who.status_code == 409 and "nobody" in who.json()["message"]
        assert live._view is not None
        live._view.mic(False)
        assert "no sound" in client.post(TALK, json={}, headers=SAME).json()["message"]
        live._on_call = True
        assert "phone call" in client.post(TALK, json={}, headers=SAME).json()["message"]
        assert asked == []
    finally:
        live._on_call = False
        live.stop()
    off = client_for(VoiceLive()).post(TALK, json={}, headers=SAME)
    assert off.status_code == 409 and "turned off" in off.json()["message"]
