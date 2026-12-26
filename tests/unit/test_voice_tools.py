"""The voice app's service client and tools, against a fake local HTTP server (no real network)."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from aos.voice_app.tools import Clock, ServiceApi, ServiceDown, Tools
from aos.voice_app.transcribe import GroqTranscriber, TranscribeError, wav_bytes


class Fake:
    """What the fake service answers, and what it was sent."""

    def __init__(self) -> None:
        self.posts: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.gets: list[str] = []
        self.job_states = ["in_progress", "completed"]
        self.command_answer: dict[str, Any] = {"ok": True, "lines": ["On it"], "job": "j1"}

    def get(self, path: str) -> tuple[int, Any]:
        self.gets.append(path)
        if path == "/api/system/power":
            return 200, {"state": "off"}
        if path == "/api/team":
            return 200, {
                "members": [
                    {
                        "key": "producer",
                        "name": "Zoya Mirza",
                        "state": "working",
                        "doing": "editing the ruby jhumki reel",
                    }
                ]
            }
        if path == "/api/approvals":
            return 200, {"pending": [{"action": "post reel", "left_minutes": 30}]}
        if path.startswith("/api/tasks/job/"):
            state = self.job_states.pop(0) if len(self.job_states) > 1 else self.job_states[0]
            return 200, {"status": state, "result": "short result"}
        if path.startswith("/api/conversation"):
            return 200, {
                "messages": [
                    {"job": "j0", "speaker": "producer", "text": "old"},
                    {"job": "j1", "speaker": "you", "text": "make a reel"},
                    {"job": "j1", "speaker": "producer", "text": "The reel is ready: 18 seconds."},
                ]
            }
        return 404, {"detail": "no"}

    def post(self, path: str, body: dict[str, Any], headers: dict[str, str]) -> tuple[int, Any]:
        self.posts.append((path, body, headers))
        if path == "/api/command":
            return 200, self.command_answer
        if path == "/api/system/quit":
            return 200, {"ok": True, "message": "Shutting down."}
        return 404, {}


@pytest.fixture
def server() -> Iterator[tuple[Fake, str]]:
    fake = Fake()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: Any) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            self._send(*fake.get(self.path))

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.startswith("/openai"):
                fake.posts.append((self.path, {"raw": raw}, dict(self.headers)))
                self._send(200, {"text": " Marvis team Zoya "})
                return
            self._send(*fake.post(self.path, json.loads(raw), dict(self.headers)))

        def log_message(self, *_args: Any) -> None:
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake, f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def no_wait() -> Clock:
    ticks = iter(range(10_000))
    return Clock(now=lambda: float(next(ticks)), sleep=lambda _s: None)


def test_team_requests_go_through_the_command_path_as_free_text(server: tuple[Fake, str]) -> None:
    fake, base = server
    result = Tools(ServiceApi(base), no_wait()).ask_team("producer", "approve the reel")
    path, body, headers = fake.posts[0]
    assert path == "/api/command"
    assert body == {"text": "@producer approve the reel", "voice": True, "channel": "voice-app"}
    assert headers["Origin"] == base  # passes the service's same-origin guard
    assert result == {"status": "done", "job": "j1", "reply": "The reel is ready: 18 seconds."}


def test_a_job_still_running_at_the_limit_is_not_reported_done(server: tuple[Fake, str]) -> None:
    fake, base = server
    fake.job_states = ["in_progress"]
    result = Tools(ServiceApi(base), no_wait()).ask_team("producer", "make a reel", limit_s=5)
    assert result["status"] == "unverified"
    assert result["state"] == "still running"


def test_a_job_waiting_on_approval_or_failed(server: tuple[Fake, str]) -> None:
    fake, base = server
    fake.job_states = ["waiting_approval"]
    tools = Tools(ServiceApi(base), no_wait())
    assert tools.ask_team("producer", "post it")["status"] == "unverified"
    fake.job_states = ["failed"]
    assert tools.ask_team("producer", "post it")["status"] == "failed"


def test_an_answer_without_a_job_is_unverified(server: tuple[Fake, str]) -> None:
    fake, base = server
    fake.command_answer = {"ok": True, "lines": ["Which workspace?"], "job": ""}
    result = Tools(ServiceApi(base), no_wait()).ask_team("manager", "plan next week")
    assert result == {
        "status": "unverified",
        "reply": "Which workspace?",
        "note": "no job was started",
    }


def test_status_approvals_and_power_are_facts(server: tuple[Fake, str]) -> None:
    _fake, base = server
    tools = Tools(ServiceApi(base))
    assert tools.team_status() == {
        "status": "done",
        "producer": "Zoya Mirza: working, editing the ruby jhumki reel",
    }
    waiting = tools.approvals_waiting()
    assert waiting["count"] == 1
    assert "post reel" in waiting["items"]
    assert "never by voice" in waiting["note"]
    assert tools.system_power() == {"status": "done", "power": "off"}


def test_quit_posts_a_confirmed_quit_through_the_origin_guard(server: tuple[Fake, str]) -> None:
    fake, base = server
    result = Tools(ServiceApi(base)).quit_app()
    path, body, headers = fake.posts[0]
    assert (path, body) == ("/api/system/quit", {"confirm": True, "source": "voice"})
    assert headers["Origin"] == base
    assert result["status"] == "done" and "say nothing more" in result["note"]
    assert Tools(ServiceApi("http://127.0.0.1:9", timeout=0.5)).quit_app()["status"] == "failed"


def test_a_stopped_service_says_the_team_is_unreachable() -> None:
    api = ServiceApi("http://127.0.0.1:9", timeout=0.5)
    tools = Tools(api)
    assert tools.ask_team("producer", "x")["status"] == "failed"
    assert "unreachable" in tools.ask_team("producer", "x")["reason"]
    assert tools.team_status()["status"] == "failed"
    with pytest.raises(ServiceDown):
        api.power()


def test_groq_transcription_sends_a_wav_with_a_user_agent(server: tuple[Fake, str]) -> None:
    fake, base = server
    heard = GroqTranscriber("k-123", prompt="Marvis.", endpoint=f"{base}/openai/x").transcribe(
        bytes(3200)
    )
    assert heard == "Marvis team Zoya"
    _path, body, headers = fake.posts[0]
    assert headers["User-Agent"]
    assert headers["Authorization"] == "Bearer k-123"
    assert b"whisper-large-v3-turbo" in body["raw"]
    assert wav_bytes(bytes(3200))[:4] == b"RIFF"


def test_transcription_failure_is_reported_not_raised_raw() -> None:
    with pytest.raises(TranscribeError):
        GroqTranscriber("k", endpoint="http://127.0.0.1:9/x").transcribe(bytes(320))
