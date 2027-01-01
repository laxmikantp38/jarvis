"""A job never waits for itself, or for the work it is part of: neither could ever end."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from aos.app.team import tools

JOBS = {
    "plan": SimpleNamespace(id="plan", parent=""),
    "numbers": SimpleNamespace(id="numbers", parent="plan"),
}


class FakeTeam:
    def __init__(self) -> None:
        self.waited: list[list[str]] = []

    def job(self, job_id: str) -> SimpleNamespace | None:
        return JOBS.get(job_id)

    def wait(self, ids: list[str], timeout: float) -> list[object]:
        self.waited.append(ids)
        return []


@pytest.mark.parametrize("ids", ["numbers", "plan", "other, numbers\n"])
def test_a_job_is_refused_its_own_wait(monkeypatch: pytest.MonkeyPatch, ids: str) -> None:
    team = FakeTeam()
    monkeypatch.setattr(tools, "current_job", lambda: "numbers")
    answer = tools.Wait(team).invoke({"job_ids": ids})  # type: ignore[arg-type]
    assert not answer.ok
    assert "you are doing now" in answer.error
    assert team.waited == []


@pytest.mark.parametrize(("running", "ids"), [("plan", "numbers"), ("", "plan")])
def test_other_work_is_still_waited_for(
    monkeypatch: pytest.MonkeyPatch, running: str, ids: str
) -> None:
    team = FakeTeam()
    monkeypatch.setattr(tools, "current_job", lambda: running)
    assert tools.Wait(team).invoke({"job_ids": ids}).ok  # type: ignore[arg-type]
    assert team.waited == [[ids]]
