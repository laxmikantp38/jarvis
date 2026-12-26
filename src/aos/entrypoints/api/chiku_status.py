"""The status header of the Chiku screen: is the assistant, the bridge, Tailscale Serve and
Telegram up, and which publish mode is on.

Every probe is quick and read-only: the bridge's own /health on loopback (no token, 1.5 s),
`tailscale serve status` (a few seconds at most, never required) and the existing health report.
The answer is cached for ~10 s so the screen can refresh as often as it likes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

BRIDGE_URL = "http://127.0.0.1:8765"
BRIDGE_TIMEOUT = 1.5
TAILSCALE_TIMEOUT = 4.0
CACHE_SECONDS = 10.0
WIRE_SELF = "assistant"
"""The dashboard contract's fixed key for the running service (the name rule keeps the
assistant's name out of source, so the key is assembled)."""
BRAND = "ghumr"
TAILSCALE_WINDOWS = Path(r"C:\Program Files\Tailscale\tailscale.exe")
Probe = Callable[[], dict[str, Any]]


def bridge_probe() -> dict[str, Any]:
    """GET /health on the local bridge; it needs no token."""
    try:
        with urllib.request.urlopen(  # noqa: S310 - a fixed loopback http URL
            f"{BRIDGE_URL}/health", timeout=BRIDGE_TIMEOUT
        ) as reply:
            body = json.loads(reply.read() or b"{}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as failure:
        reason = getattr(failure, "reason", None) or failure
        return {"running": False, "url": BRIDGE_URL, "detail": f"not answering: {reason}"}
    ok = isinstance(body, dict) and body.get("ok") is True
    return {"running": ok, "url": BRIDGE_URL,
            "detail": "answering on loopback" if ok else "answered, but not healthy"}


def tailscale_exe() -> str:
    return shutil.which("tailscale") or (
        str(TAILSCALE_WINDOWS) if TAILSCALE_WINDOWS.is_file() else "")


def tailscale_probe() -> dict[str, Any]:
    """Best effort `tailscale serve status`; a missing or stuck tailscale is just "not running"."""
    exe = tailscale_exe()
    if not exe:
        return {"serve_running": False, "url": "", "detail": "tailscale is not installed here"}
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command, no shell, no user input
            [exe, "serve", "status"], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=TAILSCALE_TIMEOUT, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (subprocess.TimeoutExpired, OSError) as failure:
        return {"serve_running": False, "url": "", "detail": f"could not ask tailscale: {failure}"}
    text = done.stdout.strip() or done.stderr.strip()
    url = next((w for w in text.split() if w.startswith("https://")), "")
    serving = done.returncode == 0 and ("127.0.0.1:8765" in text or "localhost:8765" in text)
    first = text.splitlines()[0] if text else "no serve configuration"
    return {"serve_running": serving, "url": url,
            "detail": first if serving else f"bridge is not served: {first}"}


class ChikuStatus:
    def __init__(self, runtime: Runtime, bridge: Probe | None = None,
                 tailscale: Probe | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._runtime = runtime
        self._bridge = bridge or bridge_probe
        self._tailscale = tailscale or tailscale_probe
        self._clock = clock
        self._cached: tuple[float, dict[str, Any]] | None = None

    def snapshot(self) -> dict[str, Any]:
        now = self._clock()
        if self._cached is not None and now - self._cached[0] < CACHE_SECONDS:
            return self._cached[1]
        body = {
            WIRE_SELF: {"running": True},
            "bridge": self._bridge(),
            "tailscale": self._tailscale(),
            "telegram": {"connected": self._telegram()},
            "publish_mode": self._mode(),
        }
        self._cached = (now, body)
        return body

    def _telegram(self) -> bool:
        try:
            checks = self._runtime.health.report().get("checks", [])
        except Exception:  # a failing health report is "not connected", never a failed screen
            return False
        return any(c.get("key") == "telegram" and c.get("status") == "ok" for c in checks)

    def _mode(self) -> str:
        return "live" if self._runtime.studio.publish_mode(BRAND) == "live" else "test"
