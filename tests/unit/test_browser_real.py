"""The real browser against local pages: the address filter holds for the first URL, redirects,
popups, frames and page-made requests. Headless; skipped where no browser can start.

The test server is reached only through the guard's injected exception; a second server on
another port stands for the app's own API and must never be hit.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from aos.adapters.browser.session import BrowserSession, NoBrowser
from aos.adapters.browser.tools import browser_tools
from aos.adapters.browser.window import launch
from aos.app.execution.browser_guard import AddressGuard

PAGE = """<!doctype html><title>Test page</title><body><h1>Hello there</h1>
<a href="{secret}/link">Open the other one</a>
<a href="mailto:someone@example.com">Write to us</a>
<a href="/file" download>Get the file</a>
<label for="q">Search words</label><input id="q" type="text">
<label for="p">Passcode</label><input id="p" type="password">
<iframe src="{secret}/frame" width="100" height="100"></iframe>
<img src="{secret}/image">
<script>
  fetch('{secret}/fetch', {{mode: 'no-cors'}}).catch(() => {{}});
  fetch('/redirect', {{mode: 'no-cors'}}).catch(() => {{}});
  try {{ new WebSocket('{socket}/socket'); }} catch (e) {{}}
  navigator.sendBeacon('{secret}/beacon', 'x');
</script></body>"""


def serve(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(scope="module")
def rig(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Any, ...]]:
    hits: list[str] = []

    class Secret(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *_: object) -> None:
            pass

    secret = serve(Secret)
    secret_url = f"http://127.0.0.1:{secret.server_port}"

    class Site(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.startswith("/redirect"):
                self.send_response(302)
                self.send_header("Location", f"{secret_url}/redirected")
                self.end_headers()
                return
            body = PAGE.format(secret=secret_url, socket=secret_url.replace("http", "ws"))
            self.send_response(200)
            if self.path == "/file":
                self.send_header("Content-Disposition", "attachment; filename=a.txt")
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_: object) -> None:
            pass

    site = serve(Site)
    guard = AddressGuard(exceptions=frozenset({("127.0.0.1", site.server_port)}))
    profile: Path = tmp_path_factory.mktemp("profile")
    session = BrowserSession(
        lambda: launch(profile, guard, headless=True, extra_args=("--mute-audio",)), 600
    )
    tools = {t.name: t for t in browser_tools(session, guard)}
    home = f"http://127.0.0.1:{site.server_port}"
    try:
        session.run(lambda _: None, 60, opens=True)
    except NoBrowser as missing:
        pytest.skip(str(missing))
    try:
        yield tools, session, home, secret_url, hits
    finally:
        session.shutdown()
        site.shutdown()
        secret.shutdown()


def call(rig: tuple[Any, ...], tool: str, **inputs: str) -> Any:
    return rig[0][tool].invoke(inputs)


def settle(rig: tuple[Any, ...], ms: int = 1500) -> None:
    rig[1].run(lambda b: b.page.wait_for_timeout(ms), 30)


def test_a_page_cannot_reach_another_local_service(rig: tuple[Any, ...]) -> None:
    _, _, home, _, hits = rig
    result = call(rig, "browser.open", url=f"{home}/")
    assert result.ok and result.outputs["title"] == "Test page", result.error
    settle(rig)
    assert hits == []  # fetch, redirect, frame, image, beacon and socket


def test_direct_redirected_clicked_and_popup_visits_are_refused(rig: tuple[Any, ...]) -> None:
    _, session, home, secret, hits = rig
    assert call(rig, "browser.open", url=f"{secret}/direct").stage == "address"
    assert not call(rig, "browser.open", url=f"{home}/redirect").ok
    call(rig, "browser.open", url=f"{home}/")
    call(rig, "browser.click", name="Open the other one")
    settle(rig)
    session.run(lambda b: b.page.evaluate("u => { window.open(u) }", f"{secret}/popup"), 30)
    settle(rig)
    assert hits == []


def test_downloads_and_other_programs_are_refused(rig: tuple[Any, ...]) -> None:
    home = rig[2]
    call(rig, "browser.open", url=f"{home}/")
    assert call(rig, "browser.click", name="Write to us").stage == "external_link"
    clicked = call(rig, "browser.click", name="Get the file")
    assert clicked.stage == "needs_approval" or "download" in clicked.outputs.get("refused", "")


def test_filling_and_reading_the_real_page(rig: tuple[Any, ...]) -> None:
    home = rig[2]
    call(rig, "browser.open", url=f"{home}/")
    filled = call(rig, "browser.fill", field="Search words", text="red kurta")
    assert filled.outputs["status"] == "done", filled.error
    assert call(rig, "browser.fill", field="Passcode", text="x").stage == "sensitive"
    assert "Hello there" in call(rig, "browser.read").outputs["text"]
    assert call(rig, "browser.tabs", action="list").outputs["tabs"].startswith("1.")
    assert call(rig, "browser.close").ok
    assert call(rig, "browser.read").stage == "not_open"


def test_web_calls_from_a_page_do_not_go_round_the_filter(rig: tuple[Any, ...]) -> None:
    """WebRTC would send UDP to any address, this computer's own included."""
    _, session, home, _, _ = rig
    script = """async (port) => {
      const pc = new RTCPeerConnection({iceServers: [{urls: `stun:127.0.0.1:${port}`}]});
      pc.createDataChannel('x');
      await pc.setLocalDescription(await pc.createOffer());
      await new Promise((r) => setTimeout(r, 2500));
      pc.close();
    }"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as local:
        local.bind(("127.0.0.1", 0))
        local.settimeout(0.5)
        assert call(rig, "browser.open", url=f"{home}/").ok
        session.run(lambda b: b.page.evaluate(script, local.getsockname()[1]), 30)
        with pytest.raises(TimeoutError):
            local.recv(200)
