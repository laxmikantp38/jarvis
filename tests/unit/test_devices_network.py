"""The listener: the Tailscale address only, its own five routes only, and who may speak to it."""

from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.devices.listener import Listener, agent_app
from aos.adapters.devices.network import NO_ADDRESS, HttpClient, Network
from aos.adapters.system.device_settings import DevicesSettings
from aos.app.devices.agent import TurnedAway, Unreachable
from aos.app.devices.envelope import MAX_BYTES, seal
from tests.unit.devices_support import World, peer_of

ROOT = Path(__file__).resolve().parents[2]


def interfaces(**named: tuple[str, ...]) -> Any:
    return lambda: {
        name.replace("_", " "): [SimpleNamespace(address=a) for a in rows]
        for name, rows in named.items()
    }


def test_its_own_address_is_tailscales_and_no_other() -> None:
    lan = {"Ethernet": ("192.168.1.5", "fe80::1%4"), "Loopback": ("127.0.0.1", "::1")}
    four, six = "100.101.102.103", "fd7a:115c:a1e0::5"
    assert Network(interfaces(**lan, Tailscale=(four, six))).own_address() == four
    assert Network(interfaces(**lan, utun4=(four, six))).own_address() == four  # macOS
    assert Network(interfaces(**lan, tailscale0=(six,))).own_address() == six
    # a mobile network may use the same range: that is not Tailscale
    assert Network(interfaces(**lan, Cellular=(four,))).own_address() == ""
    assert Network(interfaces(**lan, Tailscale=("169.254.3.4", "fe80::2"))).own_address() == ""


def test_without_tailscale_nothing_listens_and_nothing_is_called(tmp_path: Path) -> None:
    network = Network(interfaces(Ethernet=("192.168.1.5",)))
    with pytest.raises(OSError, match="Tailscale is not connected"):
        network.bind(8431)
    w = World(tmp_path)
    with pytest.raises(Unreachable, match=re.escape(NO_ADDRESS)):
        HttpClient(network).post(peer_of(w.hub_key, "x"), "poll", b"{}", 1)


def test_the_socket_is_bound_to_that_address_and_never_to_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bound: list[Any] = []

    class Fake:
        def __init__(self, *_: object) -> None: ...
        def setsockopt(self, *_: object) -> None: ...
        def close(self) -> None: ...
        def bind(self, where: Any) -> None:
            bound.append(where)

    monkeypatch.setattr("aos.adapters.devices.network.socket.socket", Fake)
    Network(interfaces(Tailscale=("100.101.102.103",), Ethernet=("192.168.1.5",))).bind(8431)
    assert bound == [("100.101.102.103", 8431)]


@pytest.mark.parametrize(
    ("address", "allowed"),
    [("100.64.0.1", True), ("100.127.255.254", True), ("fd7a:115c:a1e0::9", True),
     ("::ffff:100.64.0.1", True), ("100.63.255.255", False), ("100.128.0.0", False),
     ("127.0.0.1", False), ("::1", False), ("::ffff:127.0.0.1", False), ("192.168.1.9", False),
     ("10.0.0.1", False), ("fd00::1", False), ("0.0.0.0", False), ("", False), ("x", False)],  # noqa: S104
)  # fmt: skip
def test_only_tailscale_peers_may_speak(address: str, allowed: bool) -> None:
    assert Network().allowed(address) is allowed


def test_no_setting_can_open_loopback_or_choose_an_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from aos.adapters.system.settings import Settings

    monkeypatch.setenv("AOS_DEVICES__LOOPBACK_FOR_TESTS", "true")
    monkeypatch.setenv("AOS_DEVICES__HOST", "0.0.0.0")  # noqa: S104
    assert set(Settings().devices.model_dump()) == {"enabled", "port"}
    assert DevicesSettings().enabled is False
    source = [p for p in (ROOT / "src").rglob("*.py") if "__pycache__" not in p.parts]
    using = [p.name for p in [*source, ROOT / "run.py"]
             if "loopback_for_tests" in p.read_text(encoding="utf-8")]  # fmt: skip
    assert using == ["network.py"]  # where it is defined, and nowhere that sets it
    assert "0.0.0.0" not in (ROOT / "src/aos/adapters/devices/network.py").read_text("utf-8")  # noqa: S104


@pytest.fixture
def listening(tmp_path: Path) -> Iterator[SimpleNamespace]:
    w = World(tmp_path, hold_s=0.3)
    refused: list[tuple[str, str]] = []
    network = Network(loopback_for_tests=True)
    listener = Listener(w.hub.handle, network, lambda a, why: refused.append((a, why)))
    listener.start(0)
    yield SimpleNamespace(w=w, listener=listener, refused=refused, network=network)
    listener.stop()


def call(at: SimpleNamespace, method: str, path: str, body: bytes = b"", **headers: str) -> Any:
    line = http.client.HTTPConnection("127.0.0.1", at.listener.port, timeout=5)
    line.connect()
    head = {"Content-Length": str(len(body)), **headers}
    text = f"{method} {path} HTTP/1.1\r\nHost: x\r\n"
    text += "".join(f"{k}: {v}\r\n" for k, v in head.items())
    line.sock.sendall(text.encode() + b"\r\n" + body)  # in one piece: a refusal may come first
    answer = http.client.HTTPResponse(line.sock, method=method)
    answer.begin()
    return answer.status, answer.read(), dict(answer.getheaders())


def test_it_answers_a_paired_computer_over_a_real_connection(listening: SimpleNamespace) -> None:
    w = listening.w
    assert listening.listener.address == "127.0.0.1"
    raw, _ = seal(w.agent_key, w.hub_key.id, "poll", {}, now=w.clock)
    hub = peer_of(w.hub_key, "first", address="127.0.0.1", port=listening.listener.port)
    client = HttpClient(listening.network)
    assert json.loads(client.post(hub, "poll", raw, 5))["purpose"] == "reply:poll"
    with pytest.raises(TurnedAway):  # the same bytes again
        client.post(hub, "poll", raw, 5)
    assert listening.refused == [("127.0.0.1", "replayed")]


def test_every_refusal_looks_the_same_and_says_nothing(listening: SimpleNamespace) -> None:
    w = listening.w
    replayed, _ = seal(w.agent_key, w.hub_key.id, "poll", {}, now=w.clock)
    call(listening, "POST", "/v1/poll", replayed)
    seen = [
        call(listening, "POST", "/v1/poll", b"x"),
        call(listening, "POST", "/v1/poll", replayed),
        call(listening, "POST", "/v1/pair", b"{}"),
        call(listening, "GET", "/v1/poll"),
        call(listening, "GET", "/"),
        call(listening, "POST", "/v1/poll", b"x" * (MAX_BYTES + 1)),
        call(listening, "POST", "/v1/../api/system", b"{}"),
    ]
    assert {(status, body) for status, body, _ in seen} == {(403, b"refused")}
    assert all("server" not in {k.lower() for k in headers} for _, _, headers in seen)
    assert len({why for _, why in listening.refused}) > 3  # this computer's record has the reasons


def test_the_main_interface_cannot_be_reached_through_it(listening: SimpleNamespace) -> None:
    from fastapi.routing import APIRoute

    from aos.entrypoints.api.app import create_app
    from tests.unit.test_devices_center import bare_runtime

    paths = {r.path for r in create_app(bare_runtime()).routes if isinstance(r, APIRoute)}
    assert "/api/computer/act" in paths and "/api/devices/pair" in paths
    listening.w.hub._rate = SimpleNamespace(allows=lambda _k: True)
    for path in [*sorted(paths)[::6], "/api/computer/act", "/api/devices/pair", "/api/approvals"]:
        for method in ("GET", "POST"):
            own = f"http://127.0.0.1:{listening.listener.port}"
            assert call(listening, method, path, b"{}", Origin=own)[0] == 403, path


async def _never_called(*_: object) -> bytes:
    raise AssertionError("a stranger's message was handled")


@pytest.mark.parametrize("address", ["192.168.1.20", "127.0.0.1", "8.8.8.8", ""])
def test_a_caller_outside_tailscale_is_refused_before_its_message_is_read(address: str) -> None:
    import asyncio

    refused: list[str] = []
    app = agent_app(_never_called, Network(), lambda _a, why: refused.append(why))
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        raise AssertionError("the message was read")

    async def send(message: Any) -> None:
        sent.append(message)

    scope = {
        "type": "http", "method": "POST", "path": "/v1/poll", "query_string": b"",
        "scheme": "http", "server": ("100.64.0.1", 8431),
        "client": (address, 5000) if address else None,
        "headers": [(b"host", b"x"), (b"x-forwarded-for", b"100.64.0.9")],
    }  # fmt: skip
    asyncio.run(app(scope, receive, send))
    assert sent[0]["status"] == 403 and refused == ["not a Tailscale address"]


def test_a_port_in_use_is_said_and_a_stop_frees_it(listening: SimpleNamespace) -> None:
    port = listening.listener.port
    with pytest.raises(OSError, match="is not free"):
        listening.network.bind(port)
    listening.listener.stop()
    listening.network.bind(port).close()


def test_a_waiting_call_ends_when_it_is_aborted() -> None:
    silent = socket.create_server(("127.0.0.1", 0))
    client = HttpClient(Network(loopback_for_tests=True))
    ended: list[float] = []
    peer = SimpleNamespace(address="127.0.0.1", port=silent.getsockname()[1])

    def wait() -> None:
        with pytest.raises(Unreachable):
            client.post(peer, "poll", b"{}", 20)  # type: ignore[arg-type]
        ended.append(time.monotonic())

    waiting = threading.Thread(target=wait)
    waiting.start()
    time.sleep(0.3)
    began = time.monotonic()
    client.abort()
    waiting.join(3)
    silent.close()
    assert ended and ended[0] - began < 1
