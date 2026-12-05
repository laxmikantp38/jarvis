"""A change under /api/ai from another site is refused; this host is accepted."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.entrypoints.api.ai_api import register_ai_api
from aos.entrypoints.api.guard import same_origin


class Server:
    port = 8765


class Settings:
    server = Server()
    agent_name = "Assistant"


class Runtime:
    ai = None
    settings = Settings()


def client() -> TestClient:
    app = FastAPI()
    register_ai_api(app, Runtime())  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_cross_site_change_is_refused() -> None:
    other = {"Origin": "http://evil.example"}
    assert client().delete("/api/ai/providers/nvidia", headers=other).status_code == 403
    response = client().post("/api/ai/providers/nvidia/key", json={"key": "x"}, headers=other)
    assert response.status_code == 403


def test_a_change_with_no_origin_or_referer_is_refused() -> None:
    assert client().delete("/api/ai/providers/nvidia").status_code == 403


def test_referer_is_checked_when_origin_is_absent() -> None:
    assert not same_origin(None, "http://evil.example/x", "127.0.0.1:8765", 8765)
    assert same_origin(None, "http://127.0.0.1:8765/ai", "127.0.0.1:8765", 8765)
    assert not same_origin(None, None, "127.0.0.1:8765", 8765)


def test_rebinding_host_is_refused() -> None:
    """evil.com resolving to 127.0.0.1 sends its own name as Host and Origin."""
    assert not same_origin("http://evil.com:8765", None, "evil.com:8765", 8765)
    response = client().delete(
        "/api/ai/providers/nvidia",
        headers={"Origin": "http://evil.com:8765", "Host": "evil.com:8765"},
    )
    assert response.status_code == 403


def test_loopback_on_another_port_is_refused() -> None:
    assert not same_origin("http://127.0.0.1:9999", None, "127.0.0.1:8765", 8765)
    assert same_origin("http://localhost:8765", None, "localhost:8765", 8765)


def test_own_origin_gets_through_the_guard() -> None:
    # Past the guard the missing registry answers 503: anything but 403.
    own = {"Origin": "http://127.0.0.1:8765"}
    assert client().delete("/api/ai/providers/nvidia", headers=own).status_code == 503
