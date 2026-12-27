"""Settings > Voice: the API's guards, and a pick that is kept and used at once."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings
from aos.entrypoints.api.voice_live_api import register_voice_live_api
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.voice_app.activity import Activity
from aos.voice_app.choices import VoiceChoices
from aos.voice_app.local_wake import LocalGate
from aos.voice_app.samples import WakeSamples
from aos.voice_app.view import StateView
from aos.voice_app.wiring import App
from tests.unit.test_voice_engine import FakeSpeaker
from tests.unit.test_voice_local_wake import NAMES, FakeDetector

SAME = {"Origin": "http://127.0.0.1:8420"}
URL = "/api/voice/setup"


def client_of(tmp_path: Path) -> tuple[TestClient, App, list[int]]:
    builds: list[int] = []

    def build() -> FakeDetector:
        builds.append(1)
        return FakeDetector()

    gate = LocalGate(NAMES, build, FakeSpeaker())
    app = App(
        activity=Activity(console=False),
        view=StateView(lambda _s: None, "Marvis"),
        speaker=None,  # type: ignore[arg-type]
        people=[],
        engine=SimpleNamespace(parts=SimpleNamespace(local=gate)),  # type: ignore[arg-type]
        choices=VoiceChoices(tmp_path / "choices.json"),
        settings=Settings(),
    )
    live = VoiceLive()
    live._app, live._view = app, app.view
    web = FastAPI()
    register_voice_live_api(web, SimpleNamespace(voice_live=live, settings=Settings()))  # type: ignore[arg-type]
    return TestClient(web, base_url="http://127.0.0.1:8420"), app, builds


def test_the_setup_is_read_and_a_pick_is_kept(tmp_path: Path) -> None:
    client, app, builds = client_of(tmp_path)
    body: dict[str, Any] = client.get(URL).json()
    assert body["enabled"] is True and body["wake"] == "ready" and body["last_wake"] is None
    assert {"name": "zoya", "say": "zoya", "member": "producer", "sensitivity": 0.5} in body[
        "names"
    ]

    saved = client.post(URL, json={"name": "zoya", "sensitivity": 0.8}, headers=SAME).json()
    assert {n["name"]: n["sensitivity"] for n in saved["names"]}["zoya"] == 0.8
    assert len(builds) == 2  # the detector was loaded again with it
    assert client.post(URL, json={"input_device": "Desk mic"}, headers=SAME).status_code == 200
    assert app.choices.input_device() == "Desk mic"


def test_changes_are_guarded_and_checked(tmp_path: Path) -> None:
    client, _app, _builds = client_of(tmp_path)
    assert client.post(URL, json={"input_device": ""}).status_code == 403
    assert client.get(URL, headers={"host": "evil.example"}).status_code == 403
    for bad in ({}, {"input_device": 3}, {"name": "zoya"}, {"name": "zoya", "sensitivity": 2}):
        assert client.post(URL, json=bad, headers=SAME).status_code == 400
    unknown = client.post(URL, json={"name": "nobody", "sensitivity": 0.5}, headers=SAME)
    assert unknown.status_code == 409


def test_talk_picks_are_saved_and_the_mic_test_reports_a_level(tmp_path: Path) -> None:
    client, app, _builds = client_of(tmp_path)
    picks = {"barge_in": False, "follow_up_s": 25, "quiet_hours": "23:00-07:00"}
    saved = client.post(URL, json={"talk": picks}, headers=SAME).json()
    assert saved["talk"]["follow_up_s"] == 25 and saved["talk"]["barge_in"] is False
    assert app.choices.talk() == picks
    for bad in ({"follow_up_s": 900}, {"quiet_hours": "late"}, {"api_base": "x"}, "off"):
        assert client.post(URL, json={"talk": bad}, headers=SAME).status_code == 400
    assert client.get(f"{URL}/level").json() == {"listening": False, "level": 0.0}


def test_with_the_voice_off_it_only_says_so() -> None:
    assert VoiceLive().setup() == {"enabled": False}


def test_voice_samples_are_listed_and_deleted_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = {"zoya": [b""]}
    store = SimpleNamespace(read=lambda: kept, forget=lambda name: kept.pop(name, None) is not None)
    monkeypatch.setattr(WakeSamples, "of", lambda _environment: store)
    client, _app, builds = client_of(tmp_path)
    before = len(builds)
    assert client.get(URL).json()["learned"] == ["zoya"]
    gone = client.post(f"{URL}/forget", json={"name": "zoya"}, headers=SAME)
    assert gone.json()["learned"] == [] and len(builds) == before + 1
    assert client.post(f"{URL}/forget", json={"name": "zoya"}, headers=SAME).status_code == 409
    assert client.post(f"{URL}/forget", json={}, headers=SAME).status_code == 400
    assert client.post(f"{URL}/forget", json={"name": "zoya"}).status_code in (400, 403)
