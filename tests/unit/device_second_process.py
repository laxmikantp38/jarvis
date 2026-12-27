"""The second computer of `test_devices_two_processes`: its own process, with a fake desktop.

Real: the pairing, the key, the signed messages, the connection, the executor, the allow-list,
the switch and the once-only ledger. Fake: the tools, the role and the credential store (a file).
Usage: python device_second_process.py <folder>; it reads one JSON line for each order.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from aos.adapters.devices.network import Network
from aos.app.computer.control import ALLOWED
from aos.app.devices.orders import standby_hold
from aos.app.system.role import STANDBY_REFUSAL, Role
from aos.entrypoints.service.device_center import DeviceCenter, Setup
from aos.entrypoints.service.device_wiring import LocalRunner
from aos.ports.execution import ToolResult
from tests.unit.devices_support import about
from tests.unit.test_computer_control import world


class FileKeys:
    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self, name: str) -> str | None:
        return json.loads(self.path.read_text()).get(name) if self.path.exists() else None

    def set(self, name: str, value: str) -> None:
        self.path.write_text(json.dumps({name: value}))


class Desktop:
    """Writes down what it was asked for, and "opens" it after `slow` seconds."""

    def __init__(self, name: str, folder: Path) -> None:
        self.name, self.folder = name, folder

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        with (self.folder / "desktop.txt").open("a") as out:
            out.write(json.dumps([self.name, inputs]) + "\n")
        slow = self.folder / "slow"
        if slow.exists():
            time.sleep(float(slow.read_text()))
        said = f"opened {inputs.get('app', self.name)}; its window is up"
        return ToolResult(ok=True, outputs={"status": "done"}, landed=(said,))


def main(folder: Path) -> None:
    role = SimpleNamespace(role=Role.STANDBY, active=False, refusal=lambda: STANDBY_REFUSAL)
    home = world(folder)
    home.control.held = lambda: standby_hold(role)
    home.executor.tools.update({name: Desktop(name, folder) for name in ALLOWED})
    center = DeviceCenter(
        Setup(
            enabled=True,
            port=8431,
            state=folder,
            key_name="device_key_test",
            host="second",
            role=role,  # type: ignore[arg-type]
            secrets=FileKeys(folder / "keys.json"),
            about=lambda _port: about("second"),
            runner=LocalRunner(home.control, lambda: False),
            paused=lambda: False,
            tell=lambda _kind, _facts: None,
            today=lambda: "2026-12-27",
            network=Network(loopback_for_tests=True),
        )
    )

    def follow() -> None:
        while True:
            center.follow()
            time.sleep(0.1)

    threading.Thread(target=follow, daemon=True).start()
    print(json.dumps({"up": True, "by_itself": home.control.act(
        "desktop.open", {"app": "x"}).status}), flush=True)  # fmt: skip
    for line in sys.stdin:
        order = json.loads(line)
        if "join" in order:
            answer = {"joined": center.join(order["join"], order["code"]).name}
        elif "switch" in order:
            home.control.switch.set(order["switch"])
            answer = {"switch": order["switch"]}
        else:
            answer = {"threads": [t.name for t in threading.enumerate()]}
        print(json.dumps(answer), flush=True)
    center.stop()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
