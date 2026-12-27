"""The Chiku screen's API: status header, every job, one job, its video, the music section.

Reads are held to a loopback Host; the one write (reshuffle the music of a job still awaiting
approval) is same-origin guarded like every other write. Nothing here publishes: a reshuffle makes
a new reel and a new card that needs the owner's tap, exactly like the first.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

from aos.app.marketing.chiku.jobspec import JOB_ID
from aos.app.marketing.chiku.views import VIEW_ID, JobViews
from aos.common.timeutil import utc_now
from aos.entrypoints.api.chiku_status import BRAND, ChikuStatus
from aos.entrypoints.api.guard import local_host, local_only
from aos.entrypoints.service.media_wiring import music_folder

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def _views(runtime: Runtime) -> JobViews:
    settings = runtime.settings
    inbox = settings.studio.chiku_inbox.strip()
    chiku = runtime.posts.chiku if runtime.posts is not None else None
    return JobViews(
        Path(inbox) if inbox else None,
        music_folder(settings),
        lambda approval_id: runtime.executor.approvals.get(approval_id) if approval_id else None,
        utc_now,
        lambda: "live" if runtime.studio.publish_mode(BRAND) == "live" else "test",
        chiku.briefs if chiku is not None else None,
        runtime.studio.assets.get,
    )


def _valid(job_id: str) -> str:
    if not VIEW_ID.fullmatch(job_id) or job_id in {".", ".."}:
        raise HTTPException(404, "There is no such job.")
    return job_id


def register_chiku_api(app: FastAPI, runtime: Runtime) -> None:
    read = [Depends(local_host(runtime))]
    write = [Depends(local_only(runtime))]
    status = ChikuStatus(runtime)

    @app.get("/api/chiku/status", dependencies=read)
    async def chiku_status() -> JSONResponse:
        return JSONResponse(await run_in_threadpool(status.snapshot), headers=NO_STORE)

    @app.get("/api/chiku/jobs", dependencies=read)
    async def chiku_jobs() -> JSONResponse:
        views = _views(runtime)
        found = await run_in_threadpool(views.jobs)
        waiting = await run_in_threadpool(views.briefs)
        return JSONResponse({"jobs": found, "briefs": waiting}, headers=NO_STORE)

    @app.get("/api/chiku/jobs/{job_id}", dependencies=read)
    async def chiku_job(job_id: str) -> JSONResponse:
        found = await run_in_threadpool(_views(runtime).job, _valid(job_id))
        if found is None:
            raise HTTPException(404, "There is no such job.")
        return JSONResponse(found, headers=NO_STORE)

    @app.get("/api/chiku/jobs/{job_id}/video", dependencies=read)
    async def chiku_video(job_id: str) -> FileResponse:
        path = await run_in_threadpool(_views(runtime).video, _valid(job_id))
        if path is None:
            raise HTTPException(404, "There is no video for that job.")
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})

    @app.get("/api/chiku/music", dependencies=read)
    async def chiku_music() -> JSONResponse:
        return JSONResponse(await run_in_threadpool(_views(runtime).music), headers=NO_STORE)

    @app.post("/api/chiku/jobs/{job_id}/reshuffle", dependencies=write)
    async def chiku_reshuffle(job_id: str) -> JSONResponse:
        _valid(job_id)
        chiku = runtime.posts.chiku if runtime.posts is not None else None
        if chiku is None or not JOB_ID.fullmatch(job_id):
            return JSONResponse(_refused("the Chiku inbox is not set up here"), headers=NO_STORE)
        done = await run_in_threadpool(chiku.reshuffle, job_id)
        body: dict[str, Any] = {
            "ok": done.ok, "music": {"chosen": done.chosen, "reason": done.reason},
            "approval_id": done.approval_id, "message": done.message,
        }
        return JSONResponse(body, headers=NO_STORE)


def _refused(message: str) -> dict[str, Any]:
    return {"ok": False, "music": {"chosen": "", "reason": ""}, "approval_id": "",
            "message": message}
