"""The Chiku screen's API: exact shapes, loopback and same-origin guards, no path traversal."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.entrypoints.api import chiku_api, chiku_status
from aos.entrypoints.api.chiku_api import register_chiku_api
from aos.entrypoints.api.chiku_status import WIRE_SELF
from tests.unit.chiku_support import NOW, World, job, make_world

HOST = {"host": "127.0.0.1:8420"}
ORIGIN = {"host": "127.0.0.1:8420", "origin": "http://127.0.0.1:8420"}


@pytest.fixture
def world(tmp_path: Path) -> World:
    made = make_world(tmp_path)
    made.tracks("festive/shaadi-romantic.mp3", "festive/other.mp3", "pop/x.mp3")
    return made


def client(world: World, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    # The approval was asked at the world's fixed time: read at the same time, not today's.
    monkeypatch.setattr(chiku_api, "utc_now", lambda: NOW)
    monkeypatch.setattr(chiku_status, "bridge_probe", lambda: {
        "running": True, "url": "http://127.0.0.1:8765", "detail": "answering on loopback"})
    monkeypatch.setattr(chiku_status, "tailscale_probe", lambda: {
        "serve_running": False, "url": "", "detail": "tailscale is not installed here"})
    runtime = SimpleNamespace(
        settings=SimpleNamespace(
            server=SimpleNamespace(port=8420),
            studio=SimpleNamespace(chiku_inbox=str(world.inbox_dir),
                                   music_folder=str(world.music))),
        executor=world.executor, studio=world.studio,
        posts=SimpleNamespace(chiku=world.inbox()),
        health=SimpleNamespace(report=lambda: {"checks": [
            {"key": "telegram", "status": "ok"}, {"key": "disk", "status": "warn"}]}),
    )
    app = FastAPI()
    register_chiku_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8420")


def test_status_shape(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    body = client(world, monkeypatch).get("/api/chiku/status", headers=HOST).json()
    assert body == {
        WIRE_SELF: {"running": True},
        "bridge": {"running": True, "url": "http://127.0.0.1:8765",
                   "detail": "answering on loopback"},
        "tailscale": {"serve_running": False, "url": "",
                      "detail": "tailscale is not installed here"},
        "telegram": {"connected": True},
        "publish_mode": "test",
    }


def test_status_is_cached_about_ten_seconds(world: World) -> None:
    calls: list[int] = []
    clock = [100.0]
    runtime = SimpleNamespace(
        health=SimpleNamespace(report=lambda: {"checks": []}),
        studio=SimpleNamespace(publish_mode=lambda brand: "live"))
    status = chiku_status.ChikuStatus(
        runtime,  # type: ignore[arg-type]
        bridge=lambda: calls.append(1) or {"running": False, "url": "u", "detail": "d"},
        tailscale=lambda: {"serve_running": False, "url": "", "detail": ""},
        clock=lambda: clock[0])
    first = status.snapshot()
    clock[0] += 9
    assert status.snapshot() is first and len(calls) == 1
    clock[0] += 2
    assert status.snapshot() is not first and len(calls) == 2
    assert first["publish_mode"] == "live" and first["telegram"] == {"connected": False}


def test_probes_never_fail_the_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chiku_status, "tailscale_exe", lambda: "")
    assert chiku_status.tailscale_probe()["serve_running"] is False

    def down(*_: Any, **__: Any) -> None:
        raise OSError("refused")

    monkeypatch.setattr(chiku_status.urllib.request, "urlopen", down)
    gone = chiku_status.bridge_probe()
    assert gone["running"] is False and gone["url"] == "http://127.0.0.1:8765"


def test_jobs_list_shape_and_order(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    first = world.drop(job(job_id="ghumr-a-1"))
    world.inbox().run_once()
    (world.inbox_dir / "ghumr-a-1" / "result.json").write_text(
        json.dumps({**world.result(first), "created_at": "2026-12-20T10:00:00+00:00"}), "utf-8")
    world.drop(job(job_id="ghumr-b-2"))
    world.inbox().run_once()
    rows = client(world, monkeypatch).get("/api/chiku/jobs", headers=HOST).json()["jobs"]
    assert [r["job_id"] for r in rows] == ["ghumr-b-2", "ghumr-a-1"]  # newest first
    row = rows[0]
    assert set(row) == {"job_id", "product", "status", "platforms", "created_at", "approval",
                        "urls", "error", "music", "mode", "pin_comment", "brief"}
    assert set(row["product"]) == {"name", "price_inr", "sizes", "url"}
    assert row["product"]["price_inr"] == 1979
    assert row["status"] == "awaiting_approval"
    assert row["platforms"] == ["instagram", "facebook", "youtube"]
    assert set(row["approval"]) == {"id", "state"} and row["approval"]["state"] == "pending"
    assert set(row["urls"]) == {"instagram", "facebook", "youtube"}
    assert set(row["music"]) == {"chosen", "reason"} and row["music"]["chosen"]
    assert row["mode"] == "test" and row["error"] == ""


def test_one_job_has_everything_and_no_secret(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    data = job(bridge_token="should-not-leak", nested={"api_key": "x", "ok": 1})
    folder = world.drop(data)
    world.inbox().run_once()
    body = client(world, monkeypatch).get(f"/api/chiku/jobs/{folder.name}", headers=HOST).json()
    assert body["caption_instagram"].startswith("Festive Anarkali")
    assert body["caption_facebook"].startswith("Festive look")
    assert "utm_source=instagram" in body["first_comment"]  # what would be posted
    assert body["final_video"] == "/api/chiku/jobs/ghumr-test-1/video"
    assert body["result"]["status"] == "awaiting_approval"
    assert body["job"]["job_id"] == "ghumr-test-1"
    assert "bridge_token" not in body["job"] and body["job"]["nested"] == {"ok": 1}


def test_the_video_streams_final_else_muted_with_ranges(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = world.drop(job(), video=b"0123456789" * 10)
    web = client(world, monkeypatch)
    assert web.get("/api/chiku/jobs/ghumr-test-1/video", headers=HOST).content == b"0123456789" * 10
    world.inbox().run_once()
    final = (folder / "reel-final.mp4").read_bytes()
    assert web.get("/api/chiku/jobs/ghumr-test-1/video", headers=HOST).content == final
    ranged = web.get("/api/chiku/jobs/ghumr-test-1/video", headers={**HOST, "range": "bytes=2-5"})
    assert ranged.status_code == 206 and ranged.content == final[2:6]


@pytest.mark.parametrize("bad", ["..", "...", "a%2Fb", "x" * 81, "a b", "%2e%2e", "..%5C..", "a;b"])
def test_bad_or_traversing_ids_are_refused(world: World, monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    (world.root / "secret.txt").write_text("nope")
    web = client(world, monkeypatch)
    for path in (f"/api/chiku/jobs/{bad}", f"/api/chiku/jobs/{bad}/video"):
        assert web.get(path, headers=HOST).status_code in {404, 422}
    posted = web.post(f"/api/chiku/jobs/{bad}/reshuffle", headers=ORIGIN)
    assert posted.status_code in {404, 405} or posted.json()["ok"] is False


def test_unknown_job_is_404(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    web = client(world, monkeypatch)
    assert web.get("/api/chiku/jobs/not-there", headers=HOST).status_code == 404
    assert web.get("/api/chiku/jobs/not-there/video", headers=HOST).status_code == 404


def test_music_section_shape(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.drop(job())
    world.inbox().run_once()
    body = client(world, monkeypatch).get("/api/chiku/music", headers=HOST).json()
    assert body["folder"] == str(world.music) and body["total"] == 3
    assert body["groups"] == [
        {"name": "festive", "count": 2, "tracks": ["festive/other.mp3", "festive/shaadi-romantic.mp3"]},
        {"name": "pop", "count": 1, "tracks": ["pop/x.mp3"]}]
    (row,) = body["jobs"]
    assert row["job_id"] == "ghumr-test-1"
    assert row["suggested"] == {"type": "festive", "mood": "romantic Bollywood",
                                "keywords": ["romantic", "bollywood"]}
    assert row["chosen"] and row["why"]


def test_reshuffle_endpoint_and_its_guards(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.drop(job())
    world.inbox().run_once()
    web = client(world, monkeypatch)
    assert web.post("/api/chiku/jobs/ghumr-test-1/reshuffle", headers=HOST).status_code == 403
    cross = {"host": "127.0.0.1:8420", "origin": "https://evil.example"}
    assert web.post("/api/chiku/jobs/ghumr-test-1/reshuffle", headers=cross).status_code == 403
    done = web.post("/api/chiku/jobs/ghumr-test-1/reshuffle", headers=ORIGIN).json()
    assert set(done) == {"ok", "music", "approval_id", "message"} and done["ok"] is True
    assert set(done["music"]) == {"chosen", "reason"} and done["approval_id"]
    world.decide(world.inbox_dir / "ghumr-test-1", granted=True)
    refused = web.post("/api/chiku/jobs/ghumr-test-1/reshuffle", headers=ORIGIN).json()
    assert refused["ok"] is False and "awaiting approval" in refused["message"]


def test_reads_need_a_loopback_host(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    web = client(world, monkeypatch)
    for path in ("status", "jobs", "music", "jobs/ghumr-test-1"):
        assert web.get(f"/api/chiku/{path}", headers={"host": "evil.example:8420"}).status_code == 403
    assert NOW.year == 2026
