"""Settings > People and voices: who may call it, and that a template never comes out."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings
from aos.app.identity.enrolment import Enrolment
from aos.app.identity.talk import TalkIdentity
from aos.entrypoints.api.identity_api import register_identity_api
from aos.entrypoints.service.identity_wiring import IdentityParts, microphone_problem, rule_of
from tests.unit.identity_support import (
    RAVI,
    FakeMicrophone,
    MemorySecrets,
    consent,
    engine_in,
    person,
    speech,
)

SAME = {"Origin": "http://127.0.0.1:8420"}
URL = "/api/identity"
VOICE_ON = {"enabled": True, "muted": False, "mic_ok": True, "member": ""}
CHANGES = [
    ("POST", "/camera"),
    ("POST", "/enrol"),
    ("POST", "/enrol/phrase"),
    ("POST", "/enrol/face"),
    ("POST", "/enrol/finish"),
    ("POST", "/enrol/cancel"),
    ("POST", "/test"),
    ("POST", "/people/asha/rename"),
    ("POST", "/people/asha/note"),
    ("POST", "/people/asha/withdraw"),
    ("DELETE", "/people/asha"),
    ("DELETE", ""),
]


class ApiMicrophone(FakeMicrophone):
    why_not: Any = None

    def problem(self) -> str:
        return str(self.why_not())


def client_of(tmp_path: Path) -> tuple[TestClient, IdentityParts, MemorySecrets, dict[str, Any]]:
    keys, voice = MemorySecrets(), dict(VOICE_ON)
    engine, tap = engine_in(tmp_path, keys), ApiMicrophone()
    parts = IdentityParts(engine, tap, Enrolment(engine, tap), TalkIdentity(engine))  # type: ignore[arg-type]
    web = FastAPI()
    runtime = SimpleNamespace(
        voice_live=SimpleNamespace(
            snapshot=lambda: voice, camera=lambda: {}, set_camera=lambda _on: False,
            picture=lambda watched: voice.get("picture", b"") + (b"!" if watched else b""),
        ),
        settings=Settings(),
    )
    register_identity_api(web, runtime, parts)  # type: ignore[arg-type]
    return TestClient(web, base_url="http://127.0.0.1:8420"), parts, keys, voice


def test_every_change_needs_this_interface_and_every_read_this_computer(tmp_path: Path) -> None:
    client, parts, _keys, _voice = client_of(tmp_path)
    parts.engine.store.change(lambda p: p.put(person()))
    for method, path in CHANGES:
        for headers in (
            {},
            {"Origin": "https://evil.example"},
            {**SAME, "Host": "evil.example:8420"},
            {"Origin": "null"},
        ):
            body = {"confirm": "delete all"}
            answer = client.request(method, URL + path, json=body, headers=headers)
            assert answer.status_code == 403, (method, path, headers)
    for path in ("", "/camera", "/camera/picture"):
        assert client.get(URL + path, headers={"Host": "evil.example"}).status_code == 403
    assert client.get(f"{URL}/camera").json() == {"on": False, "wanted": False, "problem": ""}
    assert len(parts.engine.people().profiles) == 1


def test_the_camera_picture_is_only_for_this_page(tmp_path: Path) -> None:
    client, _parts, _keys, voice = client_of(tmp_path)
    assert client.get(f"{URL}/camera/picture").status_code == 204
    voice["picture"] = b"jpeg"
    seen = client.get(f"{URL}/camera/picture?watched=true")
    assert (seen.content, seen.headers["content-type"]) == (b"jpeg!", "image/jpeg")
    assert seen.headers["cross-origin-resource-policy"] == "same-origin"
    assert "no-store" in seen.headers["cache-control"]


def test_every_route_is_in_the_guard_test(tmp_path: Path) -> None:
    client, *_ = client_of(tmp_path)
    routes = {
        (method, route.path)
        for route in client.app.routes  # type: ignore[attr-defined]
        if getattr(route, "path", "").startswith(URL)
        for method in route.methods
    }
    assert routes == {
        ("GET", URL),
        ("GET", f"{URL}/camera"),
        ("GET", f"{URL}/camera/picture"),
        ("POST", f"{URL}/camera"),
        ("POST", f"{URL}/enrol"),
        ("POST", f"{URL}/enrol/{{step}}"),
        ("POST", f"{URL}/test"),
        ("POST", f"{URL}/people/{{profile_id}}/{{verb}}"),
        ("DELETE", f"{URL}/people/{{profile_id}}"),
        ("DELETE", URL),
    }


def test_enrol_test_and_delete_never_show_a_template(tmp_path: Path) -> None:
    client, parts, _keys, _voice = client_of(tmp_path)
    unusual = (0.7312345, 0.6123456, 0.3001234)
    parts.engine.voice.vector = unusual  # type: ignore[attr-defined]
    said = ""

    def send(method: str, path: str, body: Any = None) -> dict[str, Any]:
        nonlocal said
        answer = client.request(method, URL + path, json=body, headers=SAME)
        assert answer.status_code == 200, answer.text
        assert answer.headers["cache-control"] == "no-store"
        said += answer.text
        found: dict[str, Any] = answer.json()
        return found

    begun = send("POST", "/enrol", {"name": "Asha", "role": "owner", "consent": consent("Asha")})
    assert begun["enrolment"]["phrases_needed"] == 5 and begun["enrolment"]["say"]
    for _ in range(5):
        send("POST", "/enrol/phrase")
    done = send("POST", "/enrol/finish")
    (row,) = done["people"]
    assert (row["name"], row["role"], row["voice"], row["face"]) == ("Asha", "owner", True, False)
    assert row["consent"]["given_by"] == "Asha" and row["last_recognised"] is None

    who = send("POST", "/test")
    assert (who["status"], who["name"], who["authorises"]) == ("recognised", "Asha", False)
    path = f"/people/{row['id']}"
    send("POST", f"{path}/note", {"note": "may use the kitchen screen"})
    renamed = send("POST", f"{path}/rename", {"name": "Asha Rao"})["people"][0]
    assert renamed["name"] == "Asha Rao" and renamed["last_recognised"]
    gone = send("DELETE", path)
    assert gone["people"] == [] and gone["deleted"] == 1
    assert "vector" not in said and "spread" not in said
    assert not any(str(x)[:6] in said for x in unusual)


def test_a_sent_recording_is_not_used(tmp_path: Path) -> None:
    client, parts, _keys, _voice = client_of(tmp_path)
    tap: Any = parts.tap
    client.post(
        f"{URL}/enrol",
        json={"name": "Asha", "role": "owner", "consent": consent("Asha")},
        headers=SAME,
    )
    tap.takes = [b""]
    answer = client.post(
        f"{URL}/enrol/phrase",
        content=speech(5),
        headers={**SAME, "Content-Type": "audio/wav"},
    )
    assert answer.status_code == 409 and "No sound arrived" in answer.json()["detail"]
    state = parts.enrolment.state()
    assert state is not None and state["phrases"] == 0


def test_bad_requests_say_why(tmp_path: Path) -> None:
    client, parts, _keys, voice = client_of(tmp_path)
    parts.engine.store.change(lambda p: p.put(person()))

    def status(method: str, path: str, body: Any = None) -> int:
        return client.request(method, URL + path, json=body, headers=SAME).status_code

    assert status("POST", "/enrol", {"name": "Ravi", "role": "team"}) == 400
    assert status("POST", "/enrol", {"name": "Ravi", "role": "team", "consent": {}}) == 409
    assert (
        status("POST", "/enrol", {"name": "Ravi", "role": "king", "consent": consent("Ravi")})
        == 409
    )
    assert status("POST", "/enrol/upload") == 404
    assert status("POST", "/people/asha/approve", {}) == 404
    assert status("DELETE", "/people/nobody") == 409
    assert status("DELETE", "", {}) == 400
    voice["muted"] = True
    answer = client.post(f"{URL}/test", headers=SAME)
    assert answer.status_code == 409 and "Unmute" in answer.json()["detail"]


def test_a_locked_store_is_shown_and_can_only_be_started_over(tmp_path: Path) -> None:
    client, parts, keys, _voice = client_of(tmp_path)
    parts.engine.store.change(lambda p: p.put(person()).put(person("Ravi", RAVI)))
    keys.kept.clear()
    body = client.get(URL).json()
    assert body["locked"] is True and "locked" in body["problem"] and body["people"] == []
    assert client.delete(f"{URL}/people/asha", headers=SAME).status_code == 423
    asked = {"name": "Asha", "role": "owner", "consent": consent("Asha")}
    assert client.post(f"{URL}/enrol", json=asked, headers=SAME).status_code == 423
    cleared = client.request("DELETE", URL, json={"confirm": "delete all"}, headers=SAME)
    assert cleared.status_code == 200 and cleared.json()["locked"] is False


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({}, ""),
        ({"enabled": False}, "turned off"),
        ({"muted": True}, "muted"),
        ({"mic_ok": False}, "No microphone"),
        ({"member": "Mona"}, "talk is open"),
    ],
)
def test_why_the_microphone_cannot_be_used(change: dict[str, Any], said: str) -> None:
    problem = microphone_problem(lambda: {**VOICE_ON, **change})()
    assert (said in problem) if said else problem == ""


def test_the_settings_default_to_the_safe_side(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = type(Settings().identity)()
    assert (fresh.guard_private, fresh.face) == (False, False)
    rule = rule_of(Settings())
    assert rule.near < rule.accept <= rule.strong and rule.margin >= 0.05
    monkeypatch.setenv("AOS_IDENTITY__VOICE_THRESHOLD", "0.2")
    with pytest.raises(ValueError, match="voice_threshold"):
        Settings()
