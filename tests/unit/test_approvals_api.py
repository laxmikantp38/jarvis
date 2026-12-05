"""Approvals as JSON: pending with their job, deciding (L2 and L3), expiry, history, redirects."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Channel, Request
from aos.domain.execution.permission import Level
from aos.entrypoints.api.approvals_api import register_approvals
from aos.entrypoints.api.floor import register_floor

OWN = {"Origin": "http://127.0.0.1:8765"}
CLOCK = {"now": datetime(2026, 11, 28, 10, 0, tzinfo=UTC)}


class Approvals:
    def __init__(self) -> None:
        self.rows: dict[str, Request] = {}

    def save(self, request: Request) -> None:
        self.rows[request.id] = request

    def get(self, request_id: str) -> Request | None:
        return self.rows.get(request_id)

    def pending(self) -> list[Request]:
        return [r for r in self.rows.values() if r.outcome.value == "pending"]

    def by_fingerprint(self, fingerprint: str) -> list[Request]:
        return [r for r in self.rows.values() if r.fingerprint == fingerprint]

    def recent(self, limit: int) -> list[Request]:
        return sorted(self.rows.values(), key=lambda r: r.requested_at, reverse=True)[:limit]


class Actions:
    def append(self, action: object) -> None: ...

    def recent(self, limit: int = 50) -> list:
        return []

    def completed_fingerprints(self) -> set[str]:
        return set()


class Team:
    """Parks one job on one approval and records what was decided."""

    def __init__(self, approval_id: str = "") -> None:
        self.waiting = approval_id
        self.carried: list[tuple[str, bool]] = []

    def job_waiting_on(self, approval_id: str) -> SimpleNamespace | None:
        if approval_id != self.waiting:
            return None
        return SimpleNamespace(id="j1", title="Ship it", member="engineer", project="ghumr")

    def member(self, key: str) -> SimpleNamespace:
        return SimpleNamespace(key=key, name="Ada")

    def decided(self, approval_id: str, *, granted: bool) -> bool:
        self.carried.append((approval_id, granted))
        return approval_id == self.waiting


def world(team: Team | None = None) -> SimpleNamespace:
    repo = Approvals()
    executor = Executor(
        registry=build_registry(),
        tools={},
        approvals=repo,  # type: ignore[arg-type]
        actions=Actions(),  # type: ignore[arg-type]
        now=lambda: CLOCK["now"],
    )
    return SimpleNamespace(
        executor=executor,
        team=team,
        settings=SimpleNamespace(server=SimpleNamespace(port=8765)),
    )


def client(runtime: SimpleNamespace) -> TestClient:
    app = FastAPI()
    register_approvals(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


@pytest.fixture(autouse=True)
def _clock(monkeypatch: pytest.MonkeyPatch) -> None:
    CLOCK["now"] = datetime.now(UTC)
    monkeypatch.setattr("aos.entrypoints.api.approvals_api.utc_now", lambda: CLOCK["now"])


def ask(runtime: SimpleNamespace, tool: str) -> Request:
    return runtime.executor.request(tool, {"x": "1"}, target="the thing")


def test_pending_shows_action_target_level_time_left_and_job() -> None:
    runtime = world()
    request = ask(runtime, "repo.push")
    runtime.team = Team(request.id)
    body = client(runtime).get("/api/approvals").json()
    [item] = body["pending"]
    assert (item["id"], item["level"], item["target"]) == (request.id, 2, "the thing")
    assert item["action"] and item["consequences"]
    assert 28 <= item["left_minutes"] <= 30
    assert item["job"] == {
        "id": "j1",
        "title": "Ship it",
        "member": "engineer",
        "member_name": "Ada",
        "project": "ghumr",
    }
    assert item["project"] == "ghumr"
    assert body["history"] == []


def test_approving_an_l2_request_resumes_the_job() -> None:
    runtime = world()
    request = ask(runtime, "repo.push")
    runtime.team = Team(request.id)
    response = client(runtime).post(f"/api/approvals/{request.id}/approve", headers=OWN)
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert "carrying on" in response.json()["message"]
    assert runtime.team.carried == [(request.id, True)]
    body = client(runtime).get("/api/approvals").json()
    assert body["pending"] == []
    assert [(h["id"], h["outcome"], h["decided_by"]) for h in body["history"]] == [
        (request.id, "granted", "local-ui")
    ]


def test_an_l3_request_can_be_approved_from_this_screen() -> None:
    runtime = world(Team())
    request = ask(runtime, "files.delete")
    response = client(runtime).post(f"/api/approvals/{request.id}/approve", headers=OWN)
    assert response.status_code == 200
    assert runtime.executor.approvals.get(request.id).outcome.value == "granted"


def test_deny_refuses_and_the_job_carries_on_without_it() -> None:
    runtime = world()
    request = ask(runtime, "repo.push")
    runtime.team = Team(request.id)
    response = client(runtime).post(f"/api/approvals/{request.id}/deny", headers=OWN)
    assert response.status_code == 200
    assert response.json()["message"].startswith("Refused")
    assert runtime.team.carried == [(request.id, False)]
    [done] = client(runtime).get("/api/approvals").json()["history"]
    assert done["outcome"] == "refused"


def test_an_expired_request_says_expired_and_leaves_the_list() -> None:
    runtime = world(Team())
    request = ask(runtime, "repo.push")
    CLOCK["now"] = request.requested_at + timedelta(minutes=31)
    web = client(runtime)
    assert web.get("/api/approvals").json()["pending"] == []
    response = web.post(f"/api/approvals/{request.id}/approve", headers=OWN)
    assert response.status_code == 409
    assert "expired" in response.json()["message"]
    assert web.get("/api/approvals").json()["history"][0]["outcome"] == "expired"


def test_an_unknown_request_is_refused_with_a_message() -> None:
    response = client(world(Team())).post("/api/approvals/nope/approve", headers=OWN)
    assert response.status_code == 409
    assert response.json()["ok"] is False


def test_a_cross_site_decision_is_refused_and_changes_nothing() -> None:
    runtime = world(Team())
    request = ask(runtime, "files.delete")
    web = client(runtime)
    for headers in ({"Origin": "http://evil.example"}, {}):
        response = web.post(f"/api/approvals/{request.id}/approve", headers=headers)
        assert response.status_code == 403
    assert runtime.executor.approvals.get(request.id).outcome.value == "pending"


def test_only_approve_and_deny_are_verbs() -> None:
    assert client(world(Team())).post("/api/approvals/x/maybe", headers=OWN).status_code == 404


def test_history_keeps_the_last_fifty() -> None:
    runtime = world(Team())
    for i in range(60):
        request = ask(runtime, "repo.push")
        stored = runtime.executor.approvals.get(request.id)
        runtime.executor.approvals.save(
            replace(stored, requested_at=stored.requested_at - timedelta(seconds=60 - i))
        )
        runtime.executor.decide(request.id, granted=True, via=Channel.LOCAL_UI)
    assert len(client(runtime).get("/api/approvals").json()["history"]) == 50


def test_old_agent_urls_redirect_to_the_new_section() -> None:
    web = client(world())
    for path in ("/agent", "/agent/decide"):
        response = web.get(path, follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["location"] == "/approvals"


def floor_client(runtime: SimpleNamespace) -> TestClient:
    app = FastAPI()
    register_floor(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


@pytest.mark.parametrize("verb", ["approve", "deny"])
def test_the_older_floor_routes_refuse_cross_site_and_unmarked_requests(verb: str) -> None:
    runtime = world(Team())
    request = ask(runtime, "files.delete")
    web = floor_client(runtime)
    for headers in ({"Origin": "http://evil.example"}, {}):
        assert web.post(f"/api/{verb}/{request.id}", headers=headers).status_code == 403
    assert runtime.executor.approvals.get(request.id).outcome.value == "pending"


def test_the_older_floor_routes_decide_from_this_origin() -> None:
    runtime = world(Team())
    granted = ask(runtime, "files.delete")
    refused = ask(runtime, "repo.push")
    web = floor_client(runtime)
    assert web.post(f"/api/approve/{granted.id}", headers=OWN).json()["ok"] is True
    assert web.post(f"/api/deny/{refused.id}", headers=OWN).json()["ok"] is True
    assert runtime.executor.approvals.get(granted.id).outcome.value == "granted"
    assert runtime.executor.approvals.get(refused.id).outcome.value == "refused"


def test_the_action_log_and_tool_list_are_served() -> None:
    runtime = world(Team())
    when = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)
    done = Action(
        id="x1",
        tool="repo.push",
        level=Level.APPROVAL,
        inputs={},
        started_at=when,
        finished_at=when,
        result=Result.SUCCEEDED,
        fingerprint="f",
        approved_by=Channel.LOCAL_UI,
        landed=("main",),
    )
    runtime.executor.actions.recent = lambda limit=50: [done][:limit]  # type: ignore[method-assign]
    web = client(runtime)
    [row] = web.get("/api/approvals/actions").json()["actions"]
    assert (row["tool"], row["level"], row["result"]) == ("repo.push", 2, "succeeded")
    assert (row["detail"], row["authorised_by"]) == ("main", "local-ui")
    tools = web.get("/api/approvals/tools").json()["tools"]
    assert tools[0]["level"] == 3
    assert next(t for t in tools if t["name"] == "files.delete")["needs_approval"] is True
    assert next(t for t in tools if t["name"] == "files.read")["needs_approval"] is False


def test_a_granted_request_still_reads_granted_after_its_window_and_history_sorts_by_decision() -> (
    None
):
    runtime = world(Team())
    first = ask(runtime, "repo.push")
    second = ask(runtime, "repo.push")
    # Decided in the opposite order to how they were asked.
    CLOCK["now"] = first.requested_at + timedelta(minutes=1)
    runtime.executor.decide(second.id, granted=True, via=Channel.LOCAL_UI)
    CLOCK["now"] = first.requested_at + timedelta(minutes=2)
    runtime.executor.decide(first.id, granted=False, via=Channel.LOCAL_UI)
    CLOCK["now"] = first.requested_at + timedelta(hours=3)
    rows = client(runtime).get("/api/approvals").json()["history"]
    assert [(r["id"], r["outcome"]) for r in rows] == [
        (first.id, "refused"),
        (second.id, "granted"),
    ]
