"""The four workspaces as JSON: overview with site health, one workspace's tabs, memory, accounts.

Everything is read from what the system already keeps; nothing is estimated. A workspace's site
is probed over HTTP (status and response time, remembered for a minute so the page can refresh
freely). Platform statistics appear only for an account that is connected; otherwise the
document says "not connected". Changes (memory, a social credential) are refused unless they
come from this interface itself, the same guard as the AI Control Center, and a credential is
write-only: it goes to the keychain and never into a response, a log or the database.
"""

from __future__ import annotations

import logging
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from keyring.errors import KeyringError
from starlette.concurrency import run_in_threadpool

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.app.marketing.destinations import sync_connected
from aos.common.timeutil import utc_now
from aos.domain.team.job import JobStatus
from aos.domain.work.memory import ProjectMemoryError
from aos.domain.work.project import Project, resolve_key
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.api.project_pages import (
    memory_of,
    ordered,
    summary,
    workspace,
)
from aos.entrypoints.api.social_insight_api import stored_stats
from aos.entrypoints.service.team_wiring import refresh

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)
NO_STORE = {"Cache-Control": "no-store"}
HEALTH_TTL_S = 60.0
HEALTH_TIMEOUT_S = 6.0
JOB_SCAN = 1000
ASSET_SCAN = 200
MAX_SECRET = 4096
MEMORY_FIND_LIMIT = 50
RUNNING = {JobStatus.IN_PROGRESS, JobStatus.PLANNING}
NOT_CONNECTED = "not connected: store the account's token under Settings to connect it"

Probe = Callable[[str], dict[str, Any]]


def probe_site(url: str) -> dict[str, Any]:
    """One HTTP GET of a site: what it answered and how long it took. Never raises."""
    started = time.monotonic()
    found: dict[str, Any] = {"url": url, "ok": False, "status": 0, "ms": 0, "error": ""}
    if not url.startswith(("http://", "https://")):
        found["error"] = "the site address is not an http(s) URL"
        return found
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "workspace-health/1.0"})  # noqa: S310
        with urllib.request.urlopen(request, timeout=HEALTH_TIMEOUT_S) as response:  # noqa: S310
            found["status"] = int(response.status)
            found["ok"] = 200 <= found["status"] < 400  # noqa: PLR2004 - HTTP success range
    except urllib.error.HTTPError as failure:
        found["status"] = int(failure.code)
        found["error"] = f"HTTP {failure.code}"
    except ValueError:  # a malformed address (InvalidURL is one)
        found["error"] = "the site address is not a valid URL"
    except (urllib.error.URLError, TimeoutError, OSError) as failure:
        reason = getattr(failure, "reason", failure)
        found["error"] = f"could not reach the site ({type(reason).__name__})"
    found["ms"] = round((time.monotonic() - started) * 1000)
    return found


class SiteHealth:
    """Probe results kept for a minute, so a refreshing page does not hammer the sites."""

    def __init__(self, probe: Probe, ttl: float = HEALTH_TTL_S) -> None:
        self._probe = probe
        self._ttl = ttl
        self._seen: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def check(self, url: str) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            held = self._seen.get(url)
        if held and now - held[0] < self._ttl:
            return held[1]
        result = {**self._probe(url), "checked_at": utc_now().isoformat()}
        with self._lock:
            self._seen[url] = (now, result)
        return result

    def of(self, project: Project) -> dict[str, Any]:
        if not project.site:
            return {"url": "", "ok": None, "status": 0, "ms": 0, "error": "", "checked_at": ""}
        return self.check(project.site)

    def of_many(self, projects: list[Project]) -> dict[str, dict[str, Any]]:
        with ThreadPoolExecutor(max_workers=max(1, len(projects))) as pool:
            results = list(pool.map(self.of, projects))
        return {p.key: r for p, r in zip(projects, results, strict=True)}


def counts_of(runtime: Runtime, key: str) -> dict[str, int]:
    """Open, in-progress and completed work of one project."""
    team = getattr(runtime, "team", None)
    found = team.wiring.jobs.for_project(key, JOB_SCAN) if team else []
    opened = [j for j in found if j.status.is_open]
    return {
        "open": len(opened),
        "in_progress": sum(1 for j in opened if j.status in RUNNING),
        "completed": sum(1 for j in found if j.status is JobStatus.COMPLETED),
    }


def platform_stats(
    runtime: Runtime, project: Project, platform: str, assets: list[Any]
) -> dict[str, Any] | None:
    """The stored numbers of the newest live posts on one platform; None when none are measured.

    Read from `social_insight`, which the daily run fills: opening this page never calls the
    platform. A metric it would not give is listed under `unavailable` with the reason.
    """
    del assets
    return stored_stats(runtime, project.brand, platform) if project.brand else None


def analytics_of(runtime: Runtime, project: Project) -> dict[str, Any]:
    """Real numbers only: jobs, tokens spent by jobs, publishing results, connected platforms."""
    team = getattr(runtime, "team", None)
    jobs = team.wiring.jobs.for_project(project.key, JOB_SCAN) if team else []
    studio = getattr(runtime, "studio", None)
    assets = (
        list(studio.assets.recent(ASSET_SCAN, project.brand)) if studio and project.brand else []
    )
    by_status: dict[str, int] = {}
    live: dict[str, int] = {}
    for asset in assets:
        by_status[asset.status.value] = by_status.get(asset.status.value, 0) + 1
        for platform in asset.published:
            live[platform] = live.get(platform, 0) + 1
    platforms = []
    repository = getattr(runtime, "social_accounts", None)
    for account in repository.for_project(project.key) if repository else []:
        stats = (
            platform_stats(runtime, project, account.platform, assets)
            if account.connected
            else None
        )
        platforms.append(
            {
                "platform": account.platform,
                "handle": account.handle,
                "connected": account.connected,
                "published": live.get(account.platform, 0),
                "stats": stats,
                "note": "" if account.connected else NOT_CONNECTED,
            }
        )
    return {
        "key": project.key,
        "jobs": {
            "total": len(jobs),
            "open": sum(1 for j in jobs if j.status.is_open),
            "completed": sum(1 for j in jobs if j.status is JobStatus.COMPLETED),
            "failed": sum(1 for j in jobs if j.status is JobStatus.FAILED),
            "cancelled": sum(1 for j in jobs if j.status is JobStatus.CANCELLED),
            "tokens": sum(j.tokens for j in jobs),
        },
        "publishing": {"assets": len(assets), "by_status": by_status, "live": live},
        "platforms": platforms,
        "content": _content_numbers(runtime, project),
    }


def _content_numbers(runtime: Runtime, project: Project) -> dict[str, Any] | None:
    """The personal channel's own pipeline and hand-entered performance; None for business."""
    reels = getattr(runtime, "reels", None)
    if reels is None or project.division is None or project.division.value != "personal":
        return None
    items = reels.all()
    readings = reels.readings()
    return {
        "items": len(items),
        "published": sum(1 for i in items if i.stage.is_out),
        "readings": len(readings),
        "views": sum(r.views for r in readings),
        "likes": sum(r.likes for r in readings),
        "comments": sum(r.comments for r in readings),
        "followers_gained": sum(r.followers_gained for r in readings),
    }


def register_workspace_api(app: FastAPI, runtime: Runtime) -> None:  # noqa: PLR0915 - one handler per route
    guard = [Depends(local_only(runtime))]
    probe: Probe = getattr(runtime, "site_probe", None) or probe_site
    health = SiteHealth(probe)

    def workspaces() -> list[Project]:
        return ordered([p for p in runtime.projects.all() if p.is_workspace])

    def project_of(key: str) -> Project:
        found = runtime.projects.get(resolve_key(key))
        if found is None or not found.is_workspace:
            raise HTTPException(404, f"no workspace {key!r}")
        return found

    @app.get("/api/workspaces")
    def overview() -> JSONResponse:
        spaces = workspaces()
        sites = health.of_many(spaces)
        body = [
            {**summary(runtime, p), "health": sites[p.key], "counts": counts_of(runtime, p.key)}
            for p in spaces
        ]
        return JSONResponse({"workspaces": body}, headers=NO_STORE)

    @app.get("/api/workspaces/{key}")
    def one(key: str, offset: int = 0) -> JSONResponse:
        project = project_of(key)
        body = {
            **workspace(runtime, project, offset),
            "health": health.of(project),
            "counts": counts_of(runtime, project.key),
        }
        return JSONResponse(body, headers=NO_STORE)

    @app.get("/api/workspaces/{key}/analytics")
    def analytics(key: str) -> JSONResponse:
        return JSONResponse(analytics_of(runtime, project_of(key)), headers=NO_STORE)

    # --- memory: the owner's own changes -------------------------------------------

    async def remember_change(key: str, work: Callable[[Any, Project], str]) -> JSONResponse:
        project = project_of(key)
        memory = memory_of(runtime)
        if memory is None:
            return JSONResponse({"ok": False, "message": "Project memory is not running."}, 503)
        try:
            said = await run_in_threadpool(work, memory, project)
        except ProjectMemoryError as failure:
            return JSONResponse({"ok": False, "message": str(failure)}, status_code=400)
        return JSONResponse({"ok": True, "message": said}, headers=NO_STORE)

    @app.post("/api/workspaces/{key}/memory", dependencies=guard)
    async def add_memory(key: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)

        def work(memory: Any, project: Project) -> str:
            memory.remember(project.key, text(body, "text"), text(body, "kind"))
            return "Remembered."

        return await remember_change(key, work)

    @app.get("/api/workspaces/{key}/memory")
    async def find_memory(key: str, q: str = "", limit: int = 10) -> JSONResponse:
        """Entries matching any word of `q`, best first; without one, pinned then newest."""
        project = project_of(key)
        memory = memory_of(runtime)
        if memory is None:
            return JSONResponse({"ok": False, "message": "Project memory is not running."}, 503)
        wanted = min(max(limit, 1), MEMORY_FIND_LIMIT)
        found = await run_in_threadpool(memory.recall, project.key, q[:200], wanted)
        return JSONResponse({"entries": [e.as_json() for e in found]}, headers=NO_STORE)

    @app.post("/api/workspaces/{key}/memory/{entry_id}/pin", dependencies=guard)
    async def pin_memory(key: str, entry_id: int, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        pinned = body.get("pinned") is True

        def work(memory: Any, project: Project) -> str:
            memory.pin(project.key, entry_id, pinned=pinned)
            return "Pinned." if pinned else "Unpinned."

        return await remember_change(key, work)

    @app.delete("/api/workspaces/{key}/memory/{entry_id}", dependencies=guard)
    async def delete_memory(key: str, entry_id: int) -> JSONResponse:
        def work(memory: Any, project: Project) -> str:
            memory.remove(project.key, entry_id)
            return "Deleted."

        return await remember_change(key, work)

    # --- social credentials: write-only, named by the registry, never by the request -----

    def reconnect() -> None:
        """Pick the stored token up now, so the account shows connected without a restart."""
        studio = getattr(runtime, "studio", None)
        if studio is None:
            msg = "the studio is not running"
            raise RuntimeError(msg)
        refresh(studio, runtime.settings)
        sync_connected(runtime.social_accounts, runtime.projects, studio.publishers)

    def account_of(key: str, platform: str) -> Any:
        project = project_of(key)
        accounts = getattr(runtime, "social_accounts", None)
        if accounts is None:
            raise HTTPException(503, "The social account registry is not running.")
        account = accounts.get(project.key, platform)
        if account is None or not account.credential:
            raise HTTPException(404, f"{project.name} has no {platform} account")
        return account

    def secrets() -> Any:
        found = getattr(runtime, "secrets", None)
        if found is None:
            found = KeyringSecretStore()
        return found

    def credential_change(key: str, platform: str, work: Callable[[Any], str]) -> JSONResponse:
        account = account_of(key, platform)
        try:
            said = work(account)
        except KeyringError as failure:
            log.warning("credential change failed: %s", type(failure).__name__)
            return JSONResponse(
                {"ok": False, "message": f"The keychain refused ({type(failure).__name__})."},
                status_code=500,
            )
        try:
            reconnect()
        except Exception as failure:  # the token is already stored; say so, never hide it
            log.warning("reconnect after a credential change failed", exc_info=True)
            return JSONResponse(
                {
                    "ok": False,
                    "message": (
                        f"Stored, reconnect failed: {type(failure).__name__}. "
                        "Restart to pick it up."
                    ),
                },
                status_code=500,
            )
        now = runtime.social_accounts.get(account.workspace, platform)
        connected = bool(now and now.connected)
        return JSONResponse({"ok": True, "message": said, "connected": connected}, headers=NO_STORE)

    @app.post("/api/workspaces/{key}/accounts/{platform}/credential", dependencies=guard)
    async def set_credential(key: str, platform: str, http: HttpRequest) -> JSONResponse:
        value = text(await json_body(http), "value").strip()
        if not value:
            return JSONResponse({"ok": False, "message": "Paste the token first."}, status_code=400)
        if len(value) > MAX_SECRET:
            return JSONResponse({"ok": False, "message": "That is too long for a token."}, 400)

        def work(account: Any) -> str:
            secrets().set(account.credential, value)
            return "Token stored. It is never shown again."

        return await run_in_threadpool(credential_change, key, platform, work)

    @app.delete("/api/workspaces/{key}/accounts/{platform}/credential", dependencies=guard)
    async def forget_credential(key: str, platform: str) -> JSONResponse:
        def work(account: Any) -> str:
            secrets().delete(account.credential)
            shared = " Facebook and Instagram share one token." if platform != "youtube" else ""
            return f"Token forgotten.{shared}"

        return await run_in_threadpool(credential_change, key, platform, work)
