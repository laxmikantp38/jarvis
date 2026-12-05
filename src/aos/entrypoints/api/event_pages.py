"""The event log over HTTP: a JSON listing and a live Server-Sent Events stream.

The stream replays from the log first (from `Last-Event-ID` or `?after=`), then
carries on live, so a client that reconnects loses nothing. Subscribing before
the replay and skipping ids already sent is what keeps it free of gaps and
repeats.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse, StreamingResponse

from aos.app.events.bus import GAP, EventBus
from aos.domain.events.entry import TYPES, LogEvent

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

MAX_LIMIT = 500
REPLAY_CAP = 5000
MAX_STREAMS = 16
HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 1.0
STREAM_HEADERS = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
GAP_FRAME = 'event: stream.gap\ndata: {"missed": true}\n\n'
WAITERS = ThreadPoolExecutor(MAX_STREAMS, "event-stream")
"""The only threads a stream parks in while it waits, so streams cannot starve the app's pool."""


def frame(event: LogEvent) -> str:
    """One SSE frame; a broadcast (id 0) carries no id, so a reconnect never resumes from it."""
    body = f"event: {event.type}\ndata: {json.dumps(event.as_json())}\n\n"
    return body if event.id == 0 else f"id: {event.id}\n{body}"


def _starting_point(after: int | None, last_event_id: str | None) -> int | None:
    """The later of `?after=` and `Last-Event-ID`: a browser retry must not go back."""
    points = [max(after, 0)] if after is not None else []
    try:
        if last_event_id:
            points.append(max(int(last_event_id), 0))
    except ValueError:
        pass
    return max(points) if points else None


def register_events(app: FastAPI, runtime: Runtime) -> None:
    open_streams = {"count": 0}
    guard = threading.Lock()

    @app.get("/api/events")
    def events(after: int | None = None, limit: int = 100, type: str = "") -> JSONResponse:
        bus = _bus(runtime)
        limit = max(1, min(limit, MAX_LIMIT))
        found = bus.after(after, limit, type) if after is not None else bus.newest(limit, type)
        return JSONResponse(
            {
                "events": [e.as_json() for e in found],
                "last_id": bus.last_id(),
                "types": sorted(TYPES),
            }
        )

    @app.get("/api/events/stream")
    async def stream(http: HttpRequest, after: int | None = None) -> StreamingResponse:
        bus = _bus(runtime)
        start = _starting_point(after, http.headers.get("last-event-id"))
        with guard:
            if open_streams["count"] >= MAX_STREAMS:
                raise HTTPException(503, "too many event streams are open")
            open_streams["count"] += 1

        def released() -> None:
            with guard:
                open_streams["count"] -= 1

        return StreamingResponse(
            _stream(http, bus, start, released),
            media_type="text/event-stream",
            headers=STREAM_HEADERS,
        )


def _bus(runtime: Runtime) -> EventBus:
    bus: Any = getattr(runtime, "bus", None)
    if bus is None:
        raise HTTPException(503, "the event log is not running")
    return bus  # type: ignore[no-any-return]


async def _window(bus: EventBus, sent: int) -> tuple[int, bool]:
    """Where a replay can really start from, and whether events were lost before it."""
    newest, oldest = await asyncio.to_thread(bus.last_id), await asyncio.to_thread(bus.first_id)
    gap = False
    if oldest and sent + 1 < oldest:  # what the client missed has been pruned
        gap, sent = True, oldest - 1
    if newest - sent > REPLAY_CAP:  # too much to replay: only the newest
        gap, sent = True, newest - REPLAY_CAP
    return sent, gap


async def _replay(bus: EventBus, sent: int) -> AsyncIterator[LogEvent]:
    while True:
        batch = await asyncio.to_thread(bus.after, sent, MAX_LIMIT)
        if not batch:
            return
        for event in batch:
            sent = event.id
            yield event


async def _stream(
    http: HttpRequest, bus: EventBus, start: int | None, released: Callable[[], None]
) -> AsyncIterator[str]:
    sub = bus.subscribe()  # first, so nothing logged during the replay is missed
    loop = asyncio.get_running_loop()
    try:
        newest = await asyncio.to_thread(bus.last_id)
        yield ": connected\n\n"
        # No starting point, or one beyond the newest event: live only.
        sent = newest
        if start is not None and start < newest:
            sent, gap = await _window(bus, start)
            if gap:
                yield GAP_FRAME
        async for event in _replay(bus, sent):
            sent = event.id
            yield frame(event)
        quiet_since = time.monotonic()
        while not sub.closed and not await http.is_disconnected():
            item = await loop.run_in_executor(WAITERS, sub.get, POLL_SECONDS)
            if item is None:
                if time.monotonic() - quiet_since >= HEARTBEAT_SECONDS:
                    quiet_since = time.monotonic()
                    yield ": heartbeat\n\n"
                continue
            quiet_since = time.monotonic()
            if item is GAP:  # told, then healed from the log
                yield GAP_FRAME
                sent, _ = await _window(bus, sent)
                async for event in _replay(bus, sent):
                    sent = event.id
                    yield frame(event)
            elif isinstance(item, LogEvent) and (item.id == 0 or item.id > sent):
                sent = max(sent, item.id)  # a broadcast (id 0) is live only, never replayed
                yield frame(item)
    finally:
        bus.unsubscribe(sub)
        released()
