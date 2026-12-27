"""Following the role, pairing through the interface's own routes, and the page's facts."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.devices.network import Network
from aos.app.computer.result import DONE
from aos.app.devices.book import BookError
from aos.app.devices.remote import TOOL, DeviceRun, Remote, device_spec
from aos.app.devices.work import Answer, new_work
from aos.app.system.role import Role
from aos.entrypoints.api.computer_api import register_computer_api
from aos.entrypoints.api.devices_api import register_devices_api
from aos.entrypoints.service.device_center import KEY_LOST, OFF, DeviceCenter, Setup
from aos.entrypoints.service.device_wiring import Devices
from tests.unit.devices_support import Keyring, about, identity, peer_of
from tests.unit.test_computer_control import world

HERE = {"Origin": "http://127.0.0.1:8420"}


def bare_runtime() -> Any:
    """Enough to register every route of the interface."""
    runtime = MagicMock()
    runtime.settings.server.port = 8420
    return runtime


class Computer:
    """One computer: its own folder, credential store, role and control."""

    def __init__(self, folder: Path, host: str, role: Role, *, enabled: bool = True) -> None:
        self.folder, self.host, self.enabled = folder, host, enabled
        self.role = SimpleNamespace(role=role, active=role is Role.ACTIVE)
        self.ring = Keyring()
        self.home = world(folder)
        self.events: list[tuple[str, dict[str, object]]] = []
        self.network = Network(loopback_for_tests=True)
        self.boot()

    def boot(self) -> None:
        self.center = DeviceCenter(
            Setup(
                enabled=self.enabled,
                port=0,
                state=self.folder,
                key_name="device_key_test",
                host=self.host,
                role=self.role,  # type: ignore[arg-type]
                secrets=self.ring,
                about=lambda port: about(self.host),
                runner=lambda work, main: Answer(DONE, f"{self.host} did {work.tool}"),
                paused=lambda: False,
                tell=lambda kind, facts: self.events.append((kind, facts)),
                today=lambda: "2026-12-27T10:00:00+00:00",
                network=self.network,
            )
        )
        executor = self.home.executor
        if self.enabled and TOOL not in executor.tools:
            executor.registry.register(device_spec(executor.registry))
        executor.tools[TOOL] = DeviceRun(
            executor.registry, self.center.book, self.center.send, lambda: None
        )
        remote = Remote(executor, self.home.control, self.center.book, self.center.online,
                        lambda: None, lambda _at: "21:40")  # fmt: skip
        self.runtime = SimpleNamespace(
            executor=executor,
            role=self.role,
            computer=self.home.control,
            settings=SimpleNamespace(
                server=SimpleNamespace(port=8420), computer=SimpleNamespace(enabled=True)
            ),
        )
        self.runtime.devices = Devices(self.center, remote, self.runtime)  # type: ignore[arg-type]
        app = FastAPI()
        register_devices_api(app, self.runtime)  # type: ignore[arg-type]
        register_computer_api(app, self.runtime)  # type: ignore[arg-type]
        self.http = TestClient(app, base_url="http://127.0.0.1:8420")

    def become(self, role: Role) -> None:
        self.role.role, self.role.active = role, role is Role.ACTIVE
        self.center._looked = float("-inf")
        self.center.follow()

    def post(self, path: str, **body: Any) -> Any:
        return self.http.post(f"/api/devices{path}", json=body, headers=HERE)

    def view(self) -> Any:
        return self.http.get("/api/devices").json()


@pytest.fixture
def two(tmp_path: Path) -> Iterator[tuple[Computer, Computer]]:
    first = Computer(tmp_path / "1", "first", Role.ACTIVE)
    second = Computer(tmp_path / "2", "second", Role.STANDBY)
    yield first, second
    first.center.stop()
    second.center.stop()


def until(test: Any, seconds: float = 6.0) -> None:
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.02)


def paired(first: Computer, second: Computer) -> str:
    shown = first.post("/pair").json()
    done = second.post("/join", address=shown["address"], code=shown["code"])
    assert done.status_code == 200, done.text
    assert done.json()["fingerprint"] == shown["fingerprint"]  # the same on both screens
    first.center.follow()
    second.center.follow()
    until(lambda: second.view()["main"] == "first")
    return str(second.center.own_id())


def test_pairing_a_command_and_a_removal_from_end_to_end(two: tuple[Computer, Computer]) -> None:
    first, second = two
    ident = paired(first, second)
    page = first.view()
    assert page["listener"]["on"] and page["pairing"] is None
    assert [(d["name"], d["online"]) for d in page["devices"]] == [("second", True)]
    assert first.post(f"/{ident}/names", name="Office PC", aliases=["office"]).status_code == 200
    body = {"tool": "desktop.open", "inputs": {"app": "notepad"}, "computer": "my office"}
    done = first.http.post("/api/computer/act", json=body, headers=HERE).json()
    assert done["status"] == DONE and done["evidence"] == "Office PC: second did desktop.open"
    assert not first.home.tools["desktop.open"].calls
    assert first.view()["recent"][0]["computer"] == "Office PC"
    assert second.view()["recent"][0]["computer"] == "from first"
    gone = first.http.delete(f"/api/devices/{ident}", headers=HERE)
    assert "can do nothing here any more" in gone.json()["message"]
    until(lambda: "refused this computer" in second.view()["problem"])
    assert first.view()["devices"] == []
    kinds = [kind for kind, _ in first.events]
    assert "system.device_paired" in kinds and "system.device_removed" in kinds


def test_no_secret_reaches_the_page_the_files_or_the_events(
    two: tuple[Computer, Computer],
) -> None:
    first, second = two
    paired(first, second)
    for one in two:
        private = one.ring.kept["device_key_test"]
        files = "".join(p.read_text("utf-8") for p in one.folder.glob("*.json"))
        assert private not in files + json.dumps(one.view()) + repr(one.events)


def test_the_code_is_shown_once_and_never_by_a_read(two: tuple[Computer, Computer]) -> None:
    first, _ = two
    code = first.post("/pair").json()["code"]
    assert code not in first.http.get("/api/devices").text and code not in repr(first.events)
    assert first.view()["pairing"]["tries"] == 5
    first.post("/pair/cancel")
    first.center.follow()
    assert first.view()["pairing"] is None and not first.view()["listener"]["on"]


def test_the_sides_swap_when_the_other_computer_takes_over(
    two: tuple[Computer, Computer],
) -> None:
    first, second = two
    paired(first, second)
    # the port is fixed in real use; in the test each side takes a free one
    first.become(Role.STANDBY)
    second.become(Role.ACTIVE)
    assert first.center.hub is None and second.center.agent is None
    port = second.view()["listener"]["port"]
    book = first.center.book
    book._peers = {i: peer_of(second.center._key(), "second", address="127.0.0.1", port=port)
                   for i in book._peers}  # fmt: skip
    until(lambda: first.view()["main"] == "second")
    done = second.center.send(first.center.own_id(), new_work("system.info", {}, time.time()))
    assert done.evidence == "first did system.info"


def test_turned_off_there_is_no_key_no_listener_and_no_thread(tmp_path: Path) -> None:
    one = Computer(tmp_path, "first", Role.ACTIVE, enabled=False)
    one.center.follow()
    assert one.ring.kept == {} and one.center.hub is None and one.center.agent is None
    assert not (tmp_path / "devices.json").exists()
    said = one.post("/pair")
    assert said.status_code == 409 and said.json()["detail"] == OFF
    assert not one.center.shared and one.center.wake({"event": "heard"}).answer
    assert one.view()["enabled"] is False


def test_with_nothing_paired_nothing_listens(tmp_path: Path) -> None:
    one = Computer(tmp_path, "first", Role.ACTIVE)
    one.center.follow()
    assert one.center.hub is None and one.ring.kept == {}


def test_without_tailscale_the_reason_is_shown(tmp_path: Path) -> None:
    one = Computer(tmp_path, "first", Role.ACTIVE)
    one.network = Network(dict)
    one.boot()
    said = one.post("/pair")
    assert said.status_code == 409 and "Tailscale is not connected" in said.json()["detail"]
    one.center.book.add(peer_of(identity(), "second"))
    one.center.follow()
    assert "Tailscale is not connected" in one.view()["problem"]
    assert not one.view()["listener"]["on"]


def test_each_side_pairs_from_the_right_computer(two: tuple[Computer, Computer]) -> None:
    first, second = two
    assert "on standby" in second.post("/pair").json()["detail"]
    said = first.post("/join", address="127.0.0.1", code="ABCDEFGH").json()["detail"]
    assert "This is the main computer" in said


def test_a_lost_key_is_said_and_not_replaced(two: tuple[Computer, Computer]) -> None:
    first, second = two
    paired(first, second)
    first.center.stop()
    first.ring.kept.clear()
    first.boot()
    first.center.follow()
    assert first.view()["problem"] == KEY_LOST and first.ring.kept == {}
    with pytest.raises(BookError, match="not in its credential store"):
        first.center.open_pairing()


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/pair"), ("POST", "/pair/cancel"), ("POST", "/join"), ("POST", "/here/names"),
     ("DELETE", "/abc")],
)  # fmt: skip
def test_another_site_is_refused(tmp_path: Path, method: str, path: str) -> None:
    one = Computer(tmp_path, "first", Role.ACTIVE)
    for headers in ({"Origin": "http://evil.example"}, {}):
        answer = one.http.request(method, f"/api/devices{path}", json={}, headers=headers)
        assert answer.status_code == 403
    outside = TestClient(one.http.app, base_url="http://100.101.102.103:8420")
    assert outside.get("/api/devices").status_code == 403


def test_the_wake_word_is_settled_between_the_two(two: tuple[Computer, Computer]) -> None:
    first, second = two
    paired(first, second)
    assert first.center.shared and second.center.shared
    heard = {"event": "heard", "name": "nova", "loudness": 0.9, "age_ms": 5}
    assert second.center.wake(heard).answer
    lost = first.center.wake({**heard, "loudness": 1.0})
    assert not lost.answer and lost.why
    second.center.wake({"event": "done"})
    first.center.wake({"event": "opened"})
    assert not second.center.wake(heard).answer
    first.center.wake({"event": "done"})
    first.center._stop_hub()
    until(lambda: not second.view()["main"])
    gone = second.center.wake(heard)
    assert not gone.answer and "cannot be reached" in gone.why


def test_a_computer_that_is_not_clear_never_falls_back_to_this_one(
    two: tuple[Computer, Computer],
) -> None:
    first, second = two
    body = {"tool": "desktop.open", "inputs": {"app": "x"}, "computer": "mac"}
    done = first.http.post("/api/computer/act", json=body, headers=HERE).json()
    assert done["status"] == "failed" and "no other computer is paired" in done["evidence"]
    paired(first, second)
    done = first.http.post("/api/computer/act", json=body, headers=HERE).json()
    assert "I do not know a computer called" in done["evidence"]
    assert not first.home.tools["desktop.open"].calls
