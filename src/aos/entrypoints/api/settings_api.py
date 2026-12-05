"""Settings over HTTP, read-only: where each value lives and what it is now.

Nothing here can change a setting. Each row names the exact key it comes from, so the owner
knows what to edit and where; the only editable things (providers and models) live in the AI
Control Center. Memory and the owner's event log are read here, in their own documents.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil  # type: ignore[import-untyped,unused-ignore]
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.common import paths

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
BACKUPS_SHOWN = 10
AUDIT_LIMIT = 100
LAUNCHER_NAME = "PersonalAgentOS.vbs"
"""The Startup-folder script `run.py --install-autostart` writes."""
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
ENV_HELP = "Set it in .env and restart."
CONFIG_HELP = "Edit config.toml and restart."


def row(label: str, value: Any, key: str, how: str = CONFIG_HELP) -> dict[str, Any]:
    return {"label": label, "value": value, "key": key, "how": how}


def _version() -> str:
    try:
        return metadata.version("aos")
    except metadata.PackageNotFoundError:
        return "unknown"


def _uptime() -> str:
    try:
        hours = (time.time() - float(psutil.Process(os.getpid()).create_time())) / 3600
    except Exception:
        log.warning("could not read the process start time", exc_info=True)
        return "unknown"
    return f"{hours:.1f} h" if hours >= 1 else f"{round(hours * 60)} min"


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _backups(environment: str) -> list[dict[str, Any]]:
    folder = paths.backup_dir(environment)
    if not folder.is_dir():
        return []
    files = sorted((f for f in folder.iterdir() if f.is_file()), key=_mtime, reverse=True)
    return [
        {
            "name": f.name,
            "bytes": f.stat().st_size,
            "at": datetime.fromtimestamp(_mtime(f), UTC).isoformat(),
        }
        for f in files[:BACKUPS_SHOWN]
    ]


def _start_at_login() -> bool:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False
    startup = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return (startup / LAUNCHER_NAME).is_file()


def _telegram(runtime: Runtime) -> dict[str, Any]:
    cfg = runtime.settings.telegram
    connected = any(c.name == "telegram" for c in runtime.channels)
    if connected:
        why = ""
    elif not runtime.settings.is_live:
        why = "The dev environment never delivers to a real channel."
    elif not cfg.enabled:
        why = "Telegram is switched off."
    elif not cfg.chat_id:
        why = "No chat id is set."
    else:
        why = "No bot token is stored."
    return {
        "connected": connected,
        "why": why,
        "keys": ["telegram.enabled", "telegram.chat_id", "secret telegram_token"],
        "how": "Run python run.py --set-secret telegram_token, then edit [telegram] in config.toml",
    }


def _channels(runtime: Runtime) -> list[dict[str, Any]]:
    """Every channel in the order they are tried; the last one always works."""
    return [
        {
            "name": c.name,
            "reach": "reaches you" if c.reaches_a_real_person else "local only",
            "order": "primary" if i == 0 else "fallback",
        }
        for i, c in enumerate(getattr(runtime, "channels", []))
    ]


def _social(runtime: Runtime) -> list[dict[str, Any]]:
    repository = getattr(runtime, "social_accounts", None)
    if repository is None:
        return []
    names = {p.key: p.name for p in runtime.projects.all()}
    return [
        {
            "workspace": a.workspace,
            "workspace_name": names.get(a.workspace, a.workspace),
            "platform": a.platform,
            "handle": a.handle,
            "connected": a.connected,
            "credential": a.credential,
        }
        for a in repository.all()
    ]


def summary_of(runtime: Runtime) -> dict[str, Any]:
    s = runtime.settings
    n = s.notifications
    return {
        "general": [
            row("Assistant name", s.agent_name, "AOS_AGENT_NAME", ENV_HELP),
            row("Owner name", getattr(s, "owner_name", ""), "AOS_OWNER_NAME", ENV_HELP),
            row("Timezone", s.timezone, "timezone"),
        ],
        "integrations": {
            "telegram": _telegram(runtime),
            "social": _social(runtime),
            "channels": _channels(runtime),
        },
        "notifications": [
            row("Daily budget", n.daily_budget, "notifications.daily_budget"),
            row("Quiet hours", n.quiet_hours or "none", "notifications.quiet_hours"),
            row("Blackouts", ", ".join(n.blackouts) or "none", "notifications.blackouts"),
        ],
        "security": [
            row("Interface address", f"http://{s.server.host}:{s.server.port}", "server.host"),
            row(
                "Reachable from other machines",
                "no, loopback only"
                if s.server.host in LOOPBACK
                else f"yes, bound to {s.server.host}",
                "server.host",
            ),
            row("Folders the team may use", ", ".join(s.access.roots) or "none", "access.roots"),
            row(
                "Shell without approval",
                "on" if s.access.trusted_shell else "off",
                "access.trusted_shell",
            ),
        ],
        "ai": [
            row("Default provider", s.model.provider, "model.provider"),
            row("Default model", s.model.model, "model.model"),
        ],
        "appearance": [row("Theme", "dark", "none", "There is one theme.")],
        "system": {
            "rows": [
                row("Environment", s.environment, "environment"),
                row("Version", _version(), "pyproject.toml", "Set by the release."),
                row("Running for", _uptime(), "process", "Since this service started."),
                row(
                    "Start at login",
                    "on" if _start_at_login() else "off",
                    "run.py --install-autostart",
                    "Run python run.py --install-autostart.",
                ),
            ],
            "backups": _backups(s.environment),
            "backup_folder": f"backups/{s.environment}",
        },
    }


def memory_of(runtime: Runtime) -> dict[str, Any]:
    facts = runtime.facts.all()
    return {"facts": [{"key": k, "value": v} for k, v in sorted(facts.items())]}


def audit_of(runtime: Runtime) -> dict[str, Any]:
    return {
        "events": [
            {
                "at": e.occurred_at.isoformat(),
                "type": e.type.value,
                "project": e.project_key or "",
                "detail": ", ".join(f"{k}={v}" for k, v in e.payload.items()),
            }
            for e in runtime.events.recent(AUDIT_LIMIT)
        ]
    }


def register_settings_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/settings/summary")
    def summary() -> JSONResponse:
        return JSONResponse(summary_of(runtime), headers=NO_STORE)

    @app.get("/api/settings/memory")
    def memory() -> JSONResponse:
        return JSONResponse(memory_of(runtime), headers=NO_STORE)

    @app.get("/api/settings/audit")
    def audit() -> JSONResponse:
        return JSONResponse(audit_of(runtime), headers=NO_STORE)
