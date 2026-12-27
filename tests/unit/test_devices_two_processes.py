"""End to end with two processes: "open notepad on second", said on the main computer."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from aos.app.computer.commands import ComputerCommands
from aos.app.system.role import Role
from aos.ports.channel import InboundMessage
from tests.unit.test_devices_center import Computer, until

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).with_name("device_second_process.py")


class Second:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(exist_ok=True)
        path = os.pathsep.join([str(ROOT / "src"), str(ROOT)])
        self.process = subprocess.Popen(  # noqa: S603 - this test's own script
            [sys.executable, str(SCRIPT), str(folder)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": path},
        )
        self.hello = self._read()

    def _read(self) -> dict[str, Any]:
        assert self.process.stdout is not None
        return dict(json.loads(self.process.stdout.readline()))

    def tell(self, **order: Any) -> dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(order) + "\n")
        self.process.stdin.flush()
        return self._read()

    def desktop(self) -> list[Any]:
        path = self.folder / "desktop.txt"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def kill(self) -> None:
        self.process.kill()
        self.process.wait(10)


@pytest.fixture
def first(tmp_path: Path) -> Iterator[Computer]:
    one = Computer(tmp_path / "first", "first", Role.ACTIVE)
    yield one
    one.center.stop()


def test_open_notepad_on_the_second_computer(first: Computer, tmp_path: Path) -> None:
    folder = tmp_path / "second"
    second = Second(folder)
    chat = ComputerCommands(first.home.control, "", first.runtime.devices)

    def say(text: str) -> str:
        now = datetime.now(tz=UTC)
        return chat.take(InboundMessage("telegram", "1", "owner", text, now)) or ""

    try:
        assert second.hello["by_itself"] == "refused"  # on standby it does nothing by itself
        shown = first.post("/pair").json()
        assert second.tell(join=shown["address"], code=shown["code"]) == {"joined": "first"}
        ident = first.center.book.peers()[0].id
        until(lambda: first.center.online(ident), 15)

        began = time.monotonic()
        reply = say("open notepad on second")
        print(f"\n  {reply}  [{time.monotonic() - began:.3f} s in all]")
        assert reply.startswith("second: opened notepad; its window is up (")
        assert second.desktop() == [["desktop.open", {"app": "notepad"}]]
        assert not first.home.tools["desktop.open"].calls

        second.tell(switch=False)  # that computer's own switch wins
        reply = say("open calculator on second")
        assert "Could not" in reply and "switched off" in reply
        second.tell(switch=True)
        assert len(second.desktop()) == 1
        agent = [t for t in second.tell(ask="threads")["threads"] if "devices" in t]
        assert agent == ["devices-agent"]  # one thread, and no listener there

        # it dies in the middle of a command: nobody knows, and it is never done again
        (folder / "slow").write_text("30")
        import threading

        answers: list[str] = []
        asking = threading.Thread(target=lambda: answers.append(say("open paint on second")))
        asking.start()
        until(lambda: len(second.desktop()) == 2)
        second.kill()
        (folder / "slow").unlink()
        first.center.hub._mailbox(ident).run_s = 2.0  # type: ignore[union-attr]
        second = Second(folder)
        asking.join(20)
        assert "Asked, not confirmed" in answers[0]
        until(lambda: first.center.online(ident), 15)
        assert say("open word on second").startswith("second: opened word")
        assert [inputs["app"] for _, inputs in second.desktop()] == ["notepad", "paint", "word"]

        second.kill()
        until(lambda: not first.center.online(ident), 15)
        began = time.monotonic()
        assert say("open notepad on second") == "Your second is offline (last seen 21:40)."
        assert time.monotonic() - began < 0.5
        assert len(second.desktop()) == 3
    finally:
        second.kill()
