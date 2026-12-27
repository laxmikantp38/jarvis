"""The event log and live stream: bus, throttle, replay, emitters, endpoints.

Everything runs against an in-memory log and a controllable clock; the one real
socket test reads the first messages of the stream from a live server.
"""

from __future__ import annotations

import asyncio
import socket
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.events.bus import GAP, EventBus
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.team.presence import Event
from aos.app.team.team import Team
from aos.domain.events.entry import TEXT_LIMIT, TYPES, LogEvent
from aos.domain.execution.approval import Channel
from aos.domain.team.job import Job, JobStatus
from aos.entrypoints.api.event_pages import register_events
from aos.entrypoints.api.server import LocalInterface
from aos.entrypoints.service.event_wiring import approval_announcer
from aos.entrypoints.service.host import ServiceHost
from tests.unit.test_durable_jobs import BASE, Desk, MemoryJobs, build, until

START = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)


class MemoryEvents:
    def __init__(self) -> None:
        self.rows: list[LogEvent] = []
        self.next_id = 1
        self._lock = threading.Lock()

    def append(self, *fields, parent_job=""):  # type: ignore[no-untyped-def]
        at, type, member, job_id, project, data = fields
        with self._lock:
            event = LogEvent(self.next_id, at, type, member, job_id, project, data, parent_job)
            self.next_id += 1
            self.rows.append(event)
            return event

    def after(self, after_id, limit=500, type=""):  # type: ignore[no-untyped-def]
        found = [e for e in self.rows if e.id > after_id and (not type or e.type == type)]
        return found[:limit]

    def newest(self, limit=100, type=""):  # type: ignore[no-untyped-def]
        found = [e for e in self.rows if not type or e.type == type]
        return found[-limit:]

    def for_project(self, project, limit=30):  # type: ignore[no-untyped-def]
        return [e for e in self.rows if e.project == project][-limit:]

    def last_id(self) -> int:
        return self.next_id - 1

    def first_id(self) -> int:
        return self.rows[0].id if self.rows else 0

    def prune(self, before):  # type: ignore[no-untyped-def]
        kept = [e for e in self.rows if e.at >= before]
        removed = len(self.rows) - len(kept)
        self.rows = kept
        return removed


class Clock:
    def __init__(self) -> None:
        self.at = START

    def __call__(self) -> datetime:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def bus(clock: Clock) -> EventBus:
    return EventBus(MemoryEvents(), clock)  # type: ignore[arg-type]


def types(found: list[LogEvent]) -> list[str]:
    return [e.type for e in found]


# --- the bus ----------------------------------------------------------------------


def test_the_event_is_logged_before_a_subscriber_sees_it(bus: EventBus) -> None:
    sub = bus.subscribe()
    event = bus.emit("task.created", member="qa", job_id="j1", project="ghumr", data={"a": 1})
    got = sub.get(0.1)
    assert got == event
    assert isinstance(got, LogEvent)
    assert bus.after(0)[0].id == got.id
    assert (got.member, got.job_id, got.project) == ("qa", "j1", "ghumr")


def test_ids_increase_and_text_is_trimmed(bus: EventBus) -> None:
    first = bus.emit("task.created", data={"note": "x" * 900, "n": {"deep": "y" * 900}})
    second = bus.emit("task.failed")
    assert first is not None
    assert second is not None
    assert second.id > first.id
    assert len(first.data["note"]) == TEXT_LIMIT
    assert len(first.data["n"]["deep"]) == TEXT_LIMIT


def test_a_failing_log_never_breaks_the_emitter(bus: EventBus) -> None:
    class Broken:
        def append(self, *args: Any) -> None:
            raise OSError

    broken = EventBus(Broken(), lambda: START)  # type: ignore[arg-type]
    assert broken.emit("task.created") is None


def test_a_slow_subscriber_loses_its_own_oldest_events_and_is_told(clock: Clock) -> None:
    small = EventBus(MemoryEvents(), clock, queue_size=3)  # type: ignore[arg-type]
    slow, fast = small.subscribe(), small.subscribe()
    for n in range(10):
        small.emit("task.progress_updated", data={"n": n})
        assert isinstance(fast.get(0.1), LogEvent)  # the fast one keeps up
    assert slow.get(0.1) is GAP
    kept = [slow.get(0.1), slow.get(0.1), slow.get(0.1)]
    assert [e.id for e in kept] == [8, 9, 10]  # type: ignore[union-attr]
    assert slow.get(0.05) is None


def test_progress_is_throttled_to_one_per_job_per_two_seconds(bus: EventBus, clock: Clock) -> None:
    for _ in range(5):
        bus.progress("j1", "qa", "", "step")
        clock.advance(0.2)  # five steps inside one second
    bus.progress("j2", "qa", "", "other job")
    assert [e.job_id for e in bus.after(0)] == ["j1", "j2"]
    clock.advance(2)
    bus.progress("j1", "qa", "", "later")
    assert [e.job_id for e in bus.after(0)] == ["j1", "j2", "j1"]


def test_closing_ends_every_subscription(bus: EventBus) -> None:
    sub = bus.subscribe()
    bus.close()
    assert sub.closed
    assert sub.get(0.05) is None


def test_every_spec_type_is_known() -> None:
    assert len(TYPES) == 43
    assert "system.quit_requested" in TYPES  # Quit, from the app or the voice
    assert "system.role_changed" in TYPES  # main computer or standby
    assert "automation.fired" in TYPES  # an automation's job, linked in the activity log
    assert {"notify.voice", "notify.call", "notify.escalation"} <= TYPES  # voice, calls, chasing
    assert "approval.refused_changed" in TYPES
    assert {"command.received", "tool.ran", "qa.result"} <= TYPES  # the activity log's


# --- the endpoints ----------------------------------------------------------------


def app_for(bus: EventBus) -> FastAPI:
    app = FastAPI()
    register_events(app, SimpleNamespace(bus=bus))  # type: ignore[arg-type]
    return app


def test_the_listing_filters_by_type_and_caps_the_limit(bus: EventBus) -> None:
    for n in range(520):
        bus.emit("task.failed" if n % 2 else "task.created", data={"n": n})
    client = TestClient(app_for(bus))
    body = client.get("/api/events", params={"type": "task.failed", "limit": 10}).json()
    assert len(body["events"]) == 10
    assert {e["type"] for e in body["events"]} == {"task.failed"}
    assert body["events"][-1]["data"]["n"] == 519  # the newest ten
    assert len(client.get("/api/events", params={"limit": 9999}).json()["events"]) == 500
    assert set(client.get("/api/events").json()["types"]) == TYPES
    later = client.get("/api/events", params={"after": 518}).json()["events"]
    assert [e["id"] for e in later] == [519, 520]
    assert client.get("/api/events", params={"after": 5000}).json()["events"] == []


def test_the_endpoints_say_so_when_the_log_is_not_running() -> None:
    app = FastAPI()
    register_events(app, SimpleNamespace())  # type: ignore[arg-type]
    assert TestClient(app).get("/api/events").status_code == 503


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def live(bus: EventBus) -> Iterator[str]:
    port = free_port()
    server = LocalInterface(app_for(bus), "127.0.0.1", port)
    assert server.start()
    yield f"http://127.0.0.1:{port}"
    bus.close()
    server.stop()


def read_messages(
    url: str,
    count: int,
    headers: dict[str, str] | None = None,
    on_connected: Callable[[], None] | None = None,
) -> list[dict[str, str]]:
    """The first `count` event messages of a stream, as field dicts.

    `on_connected` runs when the server says it is connected, which it does only after
    subscribing, so what it emits is live, never lost to a race.
    """
    found: list[dict[str, str]] = []
    current: dict[str, str] = {}
    with httpx.stream("GET", url, headers=headers, timeout=30) as response:
        for line in response.iter_lines():
            if line.startswith(":"):
                if line == ": connected" and on_connected is not None:
                    on_connected()
                continue
            if line == "":
                if current:
                    found.append(current)
                    current = {}
                if len(found) >= count:
                    break
                continue
            key, _, value = line.partition(": ")
            current[key] = value
    return found


def test_a_reconnect_replays_what_was_missed_then_goes_live(bus: EventBus, live: str) -> None:
    for n in range(1, 6):
        bus.emit("task.progress_updated", data={"n": n})
    messages = read_messages(
        f"{live}/api/events/stream",
        3,
        {"Last-Event-ID": "3"},
        on_connected=lambda: bus.emit("task.completed", job_id="j9"),
    )
    assert [m["id"] for m in messages] == ["4", "5", "6"]
    assert [m["event"] for m in messages] == [
        "task.progress_updated",
        "task.progress_updated",
        "task.completed",
    ]
    assert messages[-1]["data"].count('"job_id": "j9"') == 1


def test_an_id_beyond_the_newest_is_live_only(bus: EventBus, live: str) -> None:
    bus.emit("task.created")
    (message,) = read_messages(
        f"{live}/api/events/stream?after=999",
        1,
        on_connected=lambda: bus.emit("task.started"),
    )
    assert (message["event"], message["id"]) == ("task.started", "2")


def test_a_live_event_is_delivered_with_its_id_and_type(bus: EventBus, live: str) -> None:
    (message,) = read_messages(
        f"{live}/api/events/stream?after=0",
        1,
        on_connected=lambda: bus.emit("task.completed", job_id="j1"),
    )
    assert message["event"] == "task.completed"
    assert '"job_id": "j1"' in message["data"]


def test_a_closed_bus_ends_the_stream_so_shutdown_is_not_held_up(bus: EventBus, live: str) -> None:
    assert read_messages(f"{live}/api/events/stream", 1, on_connected=bus.close) == []


def test_a_stream_opened_after_close_ends_at_once(bus: EventBus, live: str) -> None:
    bus.close()
    assert bus.subscribe().closed
    assert read_messages(f"{live}/api/events/stream", 1) == []


def test_too_many_open_streams_are_refused(bus: EventBus, live: str) -> None:
    from aos.entrypoints.api import event_pages

    contexts = []
    with httpx.Client(timeout=30) as client:
        for _ in range(event_pages.MAX_STREAMS):
            context = client.stream("GET", f"{live}/api/events/stream")
            context.__enter__()
            contexts.append(context)
        assert client.get(f"{live}/api/events/stream").status_code == 503
        bus.close()  # every stream ends, freeing its place
        for context in contexts:
            context.__exit__(None, None, None)


# --- starting points, gaps and replay limits --------------------------------------------


def test_the_later_of_after_and_last_event_id_wins() -> None:
    from aos.entrypoints.api.event_pages import _starting_point

    assert _starting_point(2, "7") == 7  # a browser retry carries the newer id
    assert _starting_point(9, "3") == 9
    assert _starting_point(None, "4") == 4
    assert _starting_point(5, None) == 5
    assert _starting_point(None, "junk") is None
    assert _starting_point(None, None) is None


class Quiet:
    """A request that never disconnects, and says when the stream reached its live loop."""

    def __init__(self) -> None:
        self.live = asyncio.Event()

    async def is_disconnected(self) -> bool:
        self.live.set()
        return False


def label(chunk: str) -> str:
    return "gap" if chunk.startswith("event: stream.gap") else chunk.split("\n", maxsplit=1)[0]


async def collect(bus: EventBus, start: int | None, wanted: int) -> list[str]:
    """The first `wanted` data frames of the stream generator, with any gap frames."""
    from aos.entrypoints.api.event_pages import _stream

    frames: list[str] = []
    stream = _stream(Quiet(), bus, start, lambda: None)  # type: ignore[arg-type]
    try:
        async for chunk in stream:
            if chunk.startswith(":"):
                continue
            frames.append(label(chunk))
            if sum(f != "gap" for f in frames) >= wanted:
                break
    finally:
        await stream.aclose()
    return frames


def test_a_resume_id_older_than_the_oldest_stored_row_gets_a_gap(bus: EventBus) -> None:
    for _ in range(8):
        bus.emit("task.created")
    repo: MemoryEvents = bus._repo  # type: ignore[assignment]
    repo.rows = [e for e in repo.rows if e.id >= 5]  # 1-4 pruned away
    assert asyncio.run(collect(bus, 1, 4)) == ["gap", "id: 5", "id: 6", "id: 7", "id: 8"]
    assert asyncio.run(collect(bus, 4, 4)) == ["id: 5", "id: 6", "id: 7", "id: 8"]  # no hole


def test_a_replay_is_capped_at_the_newest_events_with_a_gap_first(
    bus: EventBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aos.entrypoints.api import event_pages

    monkeypatch.setattr(event_pages, "REPLAY_CAP", 3)
    for _ in range(10):
        bus.emit("task.created")
    assert asyncio.run(collect(bus, 1, 3)) == ["gap", "id: 8", "id: 9", "id: 10"]


def test_an_overflowed_live_subscriber_gets_a_gap_then_every_dropped_event_once(
    clock: Clock,
) -> None:
    async def run() -> list[str]:
        from aos.entrypoints.api.event_pages import _stream

        small = EventBus(MemoryEvents(), clock, queue_size=2)  # type: ignore[arg-type]
        request = Quiet()
        stream = _stream(request, small, None, lambda: None)  # type: ignore[arg-type]
        assert (await anext(stream)).startswith(": connected")  # subscribed
        first = asyncio.ensure_future(anext(stream))
        await request.live.wait()  # replay is over; it is waiting on the live queue
        small.emit("task.progress_updated")
        frames = [label(await first)]  # id 1, live; the generator now waits to be read again
        for _ in range(10):  # nobody is reading: the two-slot queue overflows
            small.emit("task.progress_updated")
        async for chunk in stream:
            frames.append(label(chunk))
            if len([f for f in frames if f != "gap"]) == 11:
                break
        await stream.aclose()
        return frames

    assert asyncio.run(run()) == ["id: 1", "gap"] + [f"id: {n}" for n in range(2, 12)]


# --- the emitters ------------------------------------------------------------------


@pytest.fixture
def world(bus: EventBus) -> Iterator[tuple[Team, MemoryJobs, Desk]]:
    jobs, desk = MemoryJobs(), Desk()
    team = build(jobs, desk)
    object.__setattr__(team, "wiring", _with_events(team, bus))
    yield team, jobs, desk
    for gate in desk.gates.values():
        gate.set()
    team.shutdown()


def _with_events(team: Team, bus: EventBus) -> Any:
    from dataclasses import replace

    return replace(team.wiring, events=bus)


def seen(bus: EventBus, job_id: str) -> list[str]:
    return [e.type for e in bus.after(0, 500) if e.job_id == job_id]


def test_a_job_that_completes_logs_its_whole_life(world, bus: EventBus) -> None:  # type: ignore[no-untyped-def]
    team, _, _ = world
    job = team.assign("qa", "do it", project="ghumr")
    until(lambda: "task.completed" in seen(bus, job.id))
    assert seen(bus, job.id) == [
        "task.created",
        "task.assigned",
        "task.started",
        "agent.started",
        "task.completed",
        "qa.result",  # a QA job: her verdict follows the ending
        "agent.completed",
    ]
    done = next(e for e in bus.after(0) if e.type == "task.completed")
    assert (done.member, done.project) == ("qa", "ghumr")
    assert done.data["result"] == "done do it"


def test_a_failed_job_logs_failure(world, bus: EventBus) -> None:  # type: ignore[no-untyped-def]
    team, _, _ = world
    job = team.assign("qa", "fail")
    until(lambda: "task.failed" in seen(bus, job.id))
    assert "agent.completed" in seen(bus, job.id)
    ended = next(e for e in bus.after(0) if e.type == "agent.completed")
    assert ended.data["ok"] is False


def test_pause_resume_cancel_and_retry_are_logged(world, bus: EventBus) -> None:  # type: ignore[no-untyped-def]
    team, _, desk = world
    team.assign("qa", "gate:hold0")
    team.assign("qa", "gate:hold1")
    until(lambda: len(desk.started) >= 2)
    waiting = team.assign("qa", "queued behind")
    team.pause(waiting.id)
    team.resume(waiting.id)
    team.cancel(waiting.id)
    again = team.retry(waiting.id)
    assert seen(bus, waiting.id) == [
        "task.created",
        "task.assigned",
        "task.paused",
        "task.resumed",
        "task.cancelled",
    ]
    assert seen(bus, again.id)[:3] == ["task.created", "task.retried", "task.assigned"]
    retried = next(e for e in bus.after(0) if e.type == "task.retried")
    assert retried.data["retry_of"] == waiting.id


def test_five_agent_steps_in_a_second_make_one_progress_event(world, bus: EventBus, clock) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _ = world
    job = team.assign("qa", "gate:steps")
    until(lambda: "task.started" in seen(bus, job.id))
    stored = jobs.rows[job.id]
    for n in range(5):
        team._note(stored, "tool" if n % 2 else "said", f"step {n}")
    progress = [e for e in bus.after(0) if e.type == "task.progress_updated"]
    assert len(progress) == 1
    assert progress[0].job_id == job.id


def test_a_change_of_presence_is_logged_once(world, bus: EventBus) -> None:  # type: ignore[no-untyped-def]
    team, _, _ = world
    now = BASE
    team.presence.note(Event(now, "qa", "thinking", "reading", "j1"))
    team.presence.note(Event(now, "qa", "thinking", "still reading", "j1"))  # no change of state
    team.presence.note(Event(now, "qa", "tool", "running", "j1"))
    team.presence.note(Event(now, "qa", "done", "", "j1"))
    states = [e.data["state"] for e in bus.after(0) if e.type == "agent.status_changed"]
    assert states == ["thinking", "working", "idle"]


class Approvals:
    def __init__(self) -> None:
        self.rows: dict[str, Any] = {}

    def save(self, request: Any) -> None:
        self.rows[request.id] = request

    def get(self, request_id: str) -> Any:
        return self.rows.get(request_id)


def test_approval_request_and_decision_are_logged(bus: EventBus) -> None:
    executor = Executor(
        registry=build_registry(),
        tools={},
        approvals=Approvals(),  # type: ignore[arg-type]
        actions=SimpleNamespace(),  # type: ignore[arg-type]
        now=lambda: START,
        announce=approval_announcer(bus, lambda: None),
    )
    first = executor.request("shell.run", {"command": "dir"}, target="dir")
    second = executor.request("shell.run", {"command": "ls"}, target="ls")
    executor.decide(first.id, granted=True, via=Channel.LOCAL_UI)
    executor.decide(second.id, granted=False, via=Channel.LOCAL_UI)
    found = bus.after(0)
    assert types(found) == [
        "approval.requested",
        "approval.requested",
        "approval.approved",
        "approval.rejected",
    ]
    assert found[0].data["approval_id"] == first.id
    assert found[0].data["tool"] == "shell.run"


# --- bus guards -----------------------------------------------------------------------


def test_an_unknown_event_type_is_refused(bus: EventBus) -> None:
    assert bus.emit("task.typo\nevent: injected") is None
    assert bus.after(0) == []


def test_data_that_is_not_json_is_made_readable_not_lost(bus: EventBus) -> None:
    import json
    from enum import Enum
    from pathlib import Path

    class Colour(Enum):
        RED = "red"

    event = bus.emit(
        "task.created",
        data={
            "when": START,
            "c": Colour.RED,
            "p": Path("a/b"),
            "n": None,
            "ok": True,
            "xs": (1, "x"),
        },
    )
    assert event is not None
    assert event.data["when"] == str(START)
    assert event.data["p"] == str(Path("a/b"))
    assert event.data["n"] is None
    assert event.data["xs"] == [1, "x"]
    json.dumps(event.as_json())


def test_a_bus_subscribed_to_after_close_hands_back_a_closed_subscription(bus: EventBus) -> None:
    bus.close()
    sub = bus.subscribe()
    assert sub.closed
    assert bus.subscribers() == 0


def test_the_last_throttled_step_is_sent_when_the_window_closes(
    bus: EventBus, clock: Clock
) -> None:
    bus.progress("j1", "qa", "", "first")
    clock.advance(0.5)
    bus.progress("j1", "qa", "", "second")
    bus.progress("j1", "qa", "", "third")  # the latest one is the one kept
    bus.flush_due()  # window still open
    assert [e.data["detail"] for e in bus.after(0)] == ["first"]
    clock.advance(2)
    bus.flush_due()
    assert [e.data["detail"] for e in bus.after(0)] == ["first", "third"]
    bus.flush_due()
    assert len(bus.after(0)) == 2  # nothing is sent twice


def test_a_job_that_ends_sends_its_last_held_step_first(bus: EventBus) -> None:
    bus.progress("j1", "qa", "", "first")
    bus.progress("j1", "qa", "", "last")
    bus.flush("j1")
    assert [e.data["detail"] for e in bus.after(0)] == ["first", "last"]


def test_a_failed_emit_does_not_use_up_the_window(clock: Clock) -> None:
    repo = MemoryEvents()
    flaky = EventBus(repo, clock)  # type: ignore[arg-type]
    real = repo.append

    def broken(*fields):  # type: ignore[no-untyped-def]
        raise OSError

    repo.append = broken  # type: ignore[method-assign]
    assert flaky.progress("j1", "qa", "", "lost") is None
    repo.append = real  # type: ignore[method-assign]
    assert flaky.progress("j1", "qa", "", "kept") is not None


def test_the_throttle_evicts_only_its_oldest_entries(clock: Clock) -> None:
    from aos.app.events import bus as module

    small = EventBus(MemoryEvents(), clock)  # type: ignore[arg-type]
    for n in range(module._THROTTLE_KEPT + 1):
        small.progress(f"j{n}", "qa", "", "x")
    assert small.progress("j1", "qa", "", "again") is None  # still throttled
    assert small.progress("j0", "qa", "", "again") is not None  # the oldest was evicted


# --- the transitions ------------------------------------------------------------------


def job_in(status: JobStatus, **over: Any) -> Job:
    return Job(id="t1", member="qa", title="T", brief="B", created_at=BASE, status=status, **over)


def moves(bus: EventBus, old: JobStatus | None, new: JobStatus) -> list[str]:
    from aos.app.events.jobs import announce_change

    announce_change(bus, job_in(old) if old else None, job_in(new))
    return types(bus.after(0))


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (JobStatus.CREATED, JobStatus.IN_PROGRESS, ["task.started", "agent.started"]),
        (JobStatus.ASSIGNED, JobStatus.IN_PROGRESS, ["task.started", "agent.started"]),
        (JobStatus.IN_PROGRESS, JobStatus.WAITING_APPROVAL, ["task.progress_updated"]),
        (JobStatus.WAITING_APPROVAL, JobStatus.IN_PROGRESS, ["task.progress_updated"]),
        (JobStatus.PAUSED, JobStatus.ASSIGNED, ["task.resumed"]),
        (JobStatus.CREATED, JobStatus.ASSIGNED, ["task.assigned"]),
        (JobStatus.IN_PROGRESS, JobStatus.ASSIGNED, ["agent.completed", "task.assigned"]),
        (JobStatus.IN_PROGRESS, JobStatus.PAUSED, ["agent.completed", "task.paused"]),
        (JobStatus.WAITING_APPROVAL, JobStatus.PAUSED, ["agent.completed", "task.paused"]),
        (JobStatus.ASSIGNED, JobStatus.PAUSED, ["task.paused"]),
        (
            JobStatus.IN_PROGRESS,
            JobStatus.COMPLETED,
            ["task.completed", "qa.result", "agent.completed"],  # job_in is a QA job
        ),
        (JobStatus.WAITING_APPROVAL, JobStatus.CANCELLED, ["task.cancelled", "agent.completed"]),
        (JobStatus.ASSIGNED, JobStatus.FAILED, ["task.failed", "qa.result"]),
        (JobStatus.PLANNING, JobStatus.UNDER_REVIEW, []),
    ],
)
def test_each_transition_logs_what_it_means(
    bus: EventBus, old: JobStatus, new: JobStatus, expected: list[str]
) -> None:
    assert moves(bus, old, new) == expected


def test_a_stopped_run_is_closed_with_a_failed_agent_completion(bus: EventBus) -> None:
    moves(bus, JobStatus.IN_PROGRESS, JobStatus.PAUSED)
    ended = next(e for e in bus.after(0) if e.type == "agent.completed")
    assert ended.data["ok"] is False


def test_a_park_is_a_progress_note_carrying_the_status(bus: EventBus) -> None:
    moves(bus, JobStatus.IN_PROGRESS, JobStatus.WAITING_APPROVAL)
    (note,) = bus.after(0)
    assert note.data["status"] == "waiting_approval"


# --- team wiring ----------------------------------------------------------------------


def test_a_failing_read_before_the_save_never_stops_the_save(
    world,
    bus: EventBus,  # type: ignore[no-untyped-def]
) -> None:
    from dataclasses import replace

    team, jobs, _ = world

    class BrokenGet:
        def __getattr__(self, name: str) -> Any:
            return getattr(jobs, name)

        def get(self, job_id: str) -> None:
            raise OSError

    object.__setattr__(team, "wiring", replace(team.wiring, jobs=BrokenGet()))
    job = job_in(JobStatus.ASSIGNED)
    team._save(job)
    assert jobs.rows["t1"] == job
    assert types(bus.after(0)) == ["task.created", "task.assigned"]  # logged as new


def test_approval_events_carry_the_job_they_belong_to(world, bus: EventBus) -> None:  # type: ignore[no-untyped-def]
    from aos.app.team import team as team_module

    team, jobs, _ = world
    announce = approval_announcer(bus, lambda: team)
    running = job_in(JobStatus.IN_PROGRESS, project="ghumr")
    jobs.save(running)
    token = team_module._current_job.set("t1")
    try:
        announce("approval.requested", {"approval_id": "a1"})
    finally:
        team_module._current_job.reset(token)
    parked = Job(
        id="t2",
        member="qa",
        title="P",
        brief="B",
        created_at=BASE,
        status=JobStatus.WAITING_APPROVAL,
        approvals=("a9",),
        project="bazaar",
    )
    jobs.save(parked)
    announce("approval.approved", {"approval_id": "a9"})  # a decision from the UI, outside a job
    asked, decided = bus.after(0)
    assert (asked.job_id, asked.member, asked.project) == ("t1", "qa", "ghumr")
    assert (decided.job_id, decided.member, decided.project) == ("t2", "qa", "bazaar")


def test_pausing_a_running_job_logs_the_member_going_idle(world, bus: EventBus) -> None:  # type: ignore[no-untyped-def]
    team, _, desk = world
    job = team.assign("qa", "gate:p", project="ghumr")
    until(lambda: "gate:p" in desk.started)
    team.presence.note(Event(BASE, "qa", "thinking", "working", job.id))
    team.pause(job.id)
    until(lambda: any(e.data.get("state") == "idle" for e in bus.after(0)))
    idle = next(e for e in bus.after(0) if e.data.get("state") == "idle")
    assert (idle.type, idle.member, idle.job_id, idle.project) == (
        "agent.status_changed",
        "qa",
        job.id,
        "ghumr",
    )


# --- the real runtime -----------------------------------------------------------------


def test_the_real_runtime_wires_team_and_executor_to_the_bus(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from alembic import command
    from alembic.config import Config

    from aos.adapters.system.settings import Settings
    from aos.common import paths
    from aos.entrypoints.service.wiring import build as build_runtime

    root = tmp_path / "root"
    (root / "data" / "dev").mkdir(parents=True)
    monkeypatch.setattr(paths, "project_root", lambda: root)
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(paths.database_file("dev")))
    repo_root = paths.Path(__file__).resolve().parents[2]
    config = Config(str(repo_root / "alembic.ini"))
    config.set_main_option("script_location", str(repo_root / "migrations"))
    command.upgrade(config, "head")

    runtime = build_runtime(Settings(environment="dev", timezone="Asia/Kolkata"))
    try:
        job = runtime.team.assign("qa", "say hello")
        runtime.executor.request("shell.run", {"command": "dir"}, target="dir")
        until(lambda: any(e.job_id == job.id for e in runtime.bus.after(0)))
        found = types(runtime.bus.after(0, 500))
        assert "task.created" in found
        assert "approval.requested" in found
    finally:
        runtime.team.shutdown()


# --- the service host ---------------------------------------------------------------


def test_the_host_prunes_the_log_to_thirty_days_once_a_day() -> None:
    old = EventBus(MemoryEvents(), lambda: datetime.now(UTC) - timedelta(days=40))  # type: ignore[arg-type]
    old.emit("task.created")
    repo = MemoryEvents()
    repo.rows = list(old.after(0))
    pruner = EventBus(repo, lambda: datetime.now(UTC))  # type: ignore[arg-type]
    pruner.emit("task.created")
    host = ServiceHost(SimpleNamespace())  # type: ignore[arg-type]
    runtime = SimpleNamespace(bus=pruner)
    host._prune_events_if_due(runtime)  # type: ignore[arg-type]
    assert len(repo.rows) == 1
    pruner.emit("task.started")
    host._prune_events_if_due(runtime)  # type: ignore[arg-type]
    assert len(repo.rows) == 2  # already pruned today
