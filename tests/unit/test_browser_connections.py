"""The address filter lets go of quiet connections, so the browser never runs out of them."""

from __future__ import annotations

import socket
import time

from aos.adapters.browser import proxy
from aos.adapters.browser.proxy import GuardProxy, _to_close
from aos.app.execution.browser_guard import AddressGuard


def test_only_the_longest_quiet_ones_over_the_mark_are_closed() -> None:
    now = 100.0
    busy = {f"busy{n}": now - 1 for n in range(proxy._CROWDED)}
    assert _to_close({**busy, "quiet": now - 50}, now) == ["quiet"]
    assert _to_close({**busy, "new": now - 1}, now) == []  # crowded, but all in use
    two = {"later": now - 20, "first": now - 50}
    assert _to_close({**dict(list(busy.items())[1:]), **two}, now) == ["first"]
    assert _to_close({"quiet": now - 500}, now) == []  # not crowded: nothing is closed


def test_a_crowded_filter_closes_quiet_tunnels(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(proxy, "_CROWDED", 2)
    monkeypatch.setattr(proxy, "_QUIET_S", 0.2)
    monkeypatch.setattr(proxy, "_SWEEP_S", 0.05)
    far = socket.create_server(("127.0.0.1", 0))
    port = far.getsockname()[1]
    through = GuardProxy(AddressGuard(exceptions=frozenset({("127.0.0.1", port)})))
    through.start()
    opened: list[socket.socket] = []
    try:
        for _ in range(5):
            one = socket.create_connection(("127.0.0.1", through.port), 5)
            one.sendall(f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\n\r\n".encode())
            assert b"200" in one.recv(200)
            opened.append(one)
        end = time.monotonic() + 5
        while len(through._tunnels) > 2 and time.monotonic() < end:
            time.sleep(0.05)
        assert len(through._tunnels) == 2
        assert [one.recv(10) for one in opened[:3]] == [b"", b"", b""]  # the oldest three
    finally:
        for one in opened:
            one.close()
        through.stop()
        far.close()
