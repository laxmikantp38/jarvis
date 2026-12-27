"""The whole interface: only for a loopback name on our port, and never inside another page."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from aos.entrypoints.api.guard import OwnWindowOnly
from tests.unit.test_interface import Repo, Runtime, client

PAGES = ("/", "/api/approvals", "/api/events", "/api/overview", "/api/voice/live",
         "/api/system/role", "/api/system/power", "/api/health", "/api/oauth/youtube/callback",
         "/media/x.png", "/no-such-page")  # fmt: skip


@pytest.mark.parametrize("path", PAGES)
@pytest.mark.parametrize("host", ["evil.example:8420", "127.0.0.1", "127.0.0.1:80", "localhost.evil.example:8420", ""])  # noqa: E501
def test_another_name_gets_nothing(path: str, host: str) -> None:
    answer = client(Runtime(Repo())).get(path, headers={"Host": host}, follow_redirects=False)
    assert answer.status_code == 403
    assert answer.headers["x-frame-options"] == "DENY"


def small() -> FastAPI:
    app = FastAPI()
    app.add_middleware(OwnWindowOnly, port=8420)

    @app.get("/stream")
    def stream() -> StreamingResponse:
        return StreamingResponse(iter(["a", "b"]), media_type="text/event-stream")

    return app


@pytest.mark.parametrize("name", ["127.0.0.1", "localhost", "LOCALHOST", "[::1]"])
def test_this_computers_own_names_work_and_no_page_may_frame_it(name: str) -> None:
    answer = TestClient(small(), base_url="http://127.0.0.1:8420").get(
        "/stream", headers={"Host": f"{name}:8420"}
    )
    assert answer.status_code == 200 and answer.text == "ab"
    assert answer.headers["x-frame-options"] == "DENY"
    assert answer.headers["content-security-policy"] == "frame-ancestors 'none'"


def test_the_real_app_is_guarded_and_the_youtube_return_still_arrives() -> None:
    web = client(Runtime(Repo()))
    back = web.get("/api/oauth/youtube/callback?state=x")
    assert "x-frame-options" in back.headers
    assert "Only this computer's own window" not in back.text  # its own checks answered
