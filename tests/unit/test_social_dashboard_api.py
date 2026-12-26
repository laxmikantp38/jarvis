"""The social dashboard: the pending count comes from the approvals, a yes goes through the local
approval path with the platforms he picked, and a missing number is never shown as 0."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.domain.execution.approval import Channel, Outcome, Request
from aos.domain.execution.brief import CHECK_PREFIX, POST_MARK
from aos.domain.execution.permission import Level
from aos.domain.marketing.insight import FIRST, SocialInsight
from aos.domain.marketing.publication import LIVE, TEST, Publication, PublicationStatus
from aos.entrypoints.api.social_insight_api import register_social_insight_api
from aos.entrypoints.api.social_review_api import register_social_review_api
from tests.unit.test_workspace_ui_api import PORT, make_runtime

NOW = datetime.now(UTC).replace(microsecond=0)
LOCAL = {"Origin": f"http://127.0.0.1:{PORT}"}


class Approvals:
    def __init__(self, rows: list[Request]) -> None:
        self.rows = {r.id: r for r in rows}

    def get(self, request_id: str) -> Request | None:
        return self.rows.get(request_id)

    def recent(self, limit: int) -> list[Request]:
        return list(self.rows.values())[:limit]


class Executor:
    def __init__(self, rows: list[Request]) -> None:
        self.approvals = Approvals(rows)
        self.calls: list[dict[str, Any]] = []

    def decide(self, request_id: str, **how: Any) -> Request:
        self.calls.append({"id": request_id, **how})
        request = self.approvals.rows[request_id]
        outcome = Outcome.GRANTED if how["granted"] else Outcome.REFUSED
        decided = replace(request, outcome=outcome, decided_at=NOW, decided_by=how["via"])
        self.approvals.rows[request_id] = decided
        return decided


class Publications:
    def __init__(self, rows: list[Publication]) -> None:
        self.rows = rows

    def recent(self, limit: int = 50) -> list[Publication]:
        return self.rows[:limit]

    def save(self, publication: Publication) -> None:
        self.rows = [publication if p.id == publication.id else p for p in self.rows]


def _ask(request_id: str, platforms: str) -> Request:
    card = f"{POST_MARK}  platform: {platforms}\n  scheduled: now\n{CHECK_PREFIX}asset=abc"
    return Request(
        request_id, "marketing.publish", Level.APPROVAL, "Publish a post", "a1", card, NOW, "f"
    )


def _post(pid: str, status: PublicationStatus, mode: str = TEST, **more: Any) -> Publication:
    return Publication(pid, "a1", "v1", "instagram", mode, NOW, NOW, status=status, **more)


def _runtime(publications: list[Publication], readings: list[SocialInsight]) -> SimpleNamespace:
    runtime = make_runtime()
    runtime.executor = Executor([_ask("r1", "instagram"), _ask("r2", "instagram, facebook")])
    runtime.team.decided = lambda request_id, granted: False
    runtime.team.job_waiting_on = lambda request_id: None
    store = Publications(publications)
    runtime.studio.results = SimpleNamespace(
        insights=SimpleNamespace(
            publications=store,
            readings=lambda ids: {
                i: [r for r in readings if r.publication_id == i]
                for i in ids
                if any(r.publication_id == i for r in readings)
            },
        )
    )
    return runtime


def _client(runtime: SimpleNamespace) -> TestClient:
    app = FastAPI()
    register_social_review_api(app, runtime)  # type: ignore[arg-type]
    register_social_insight_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}")


def test_the_overview_counts_waiting_posts_from_the_approvals_and_says_test() -> None:
    later = NOW + timedelta(hours=3)
    rows = [
        _post("p1", PublicationStatus.PUBLISHED, platform_post_id="dry-1", published_at=NOW),
        _post("p2", PublicationStatus.FAILED),
        _post("p3", PublicationStatus.PENDING, scheduled_for=later),
    ]
    body = _client(_runtime(rows, [])).get("/api/social/overview?workspace=ghumr").json()
    (ghumr,) = body["workspaces"]
    assert ghumr["test"] is True
    assert ghumr["counts"] == {"upcoming": 1, "pending_approval": 2, "published": 1, "failed": 1}


def test_instagram_only_goes_through_the_local_approval_with_those_platforms() -> None:
    runtime = _runtime([], [])
    api = _client(runtime)
    centre = api.get("/api/social/approvals").json()
    first = next(p for p in centre["pending"] if p["id"] == "r1")
    assert first["package"]["ig_caption"] == "Festive Anarkali"
    assert first["asked_platforms"] == ["instagram"]
    refused = api.post("/api/social/approvals/r1/facebook", headers=LOCAL)
    assert refused.status_code == 409, "never a platform the post was not asked for"
    assert api.post("/api/social/approvals/r2/instagram").status_code == 403, "local only"
    assert api.post("/api/social/approvals/r2/instagram", headers=LOCAL).json()["ok"] is True
    (call,) = runtime.executor.calls
    assert call["via"] is Channel.LOCAL_UI
    assert call["chosen"] == (("platforms", "instagram"),)
    assert api.post("/api/social/approvals/r1/reject", headers=LOCAL).json()["ok"] is True
    assert runtime.executor.calls[-1]["granted"] is False


def test_a_scheduled_post_moves_and_a_published_one_does_not() -> None:
    rows = [
        _post("p1", PublicationStatus.PENDING, scheduled_for=NOW + timedelta(hours=2)),
        _post("p2", PublicationStatus.PUBLISHED, platform_post_id="x", published_at=NOW),
    ]
    runtime = _runtime(rows, [])
    api = _client(runtime)
    at = (NOW + timedelta(days=1)).isoformat()
    moved = api.post("/api/social/publications/p1/reschedule", json={"at": at}, headers=LOCAL)
    assert moved.json()["ok"] is True
    store = runtime.studio.results.insights.publications
    assert store.rows[0].scheduled_for == NOW + timedelta(days=1)
    again = api.post("/api/social/publications/p2/reschedule", json={"at": at}, headers=LOCAL)
    assert again.status_code == 409


def test_numbers_say_not_available_with_the_reason_and_test_posts_have_none() -> None:
    rows = [
        _post("p1", PublicationStatus.PUBLISHED, platform_post_id="dry-1", published_at=NOW),
        _post("p2", PublicationStatus.PUBLISHED, LIVE, platform_post_id="ig", published_at=NOW),
    ]
    reading = SocialInsight("p2", FIRST, NOW, {"likes": 0, "reach": None}, "token lacks x")
    posts = _client(_runtime(rows, [reading])).get("/api/social/insights").json()["posts"]
    test, live = posts
    assert test["test"] is True and "test post" in test["note"]
    assert live["stages"]["48h"]["metrics"] == {"likes": 0, "reach": None}
    assert live["stages"]["48h"]["reason"] == "token lacks x"
