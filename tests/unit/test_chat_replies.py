"""The chat's "on it" line is short and human, with no job id; results in the thread get a brief."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from aos.app.intake.routing import Routing
from aos.entrypoints.api.floor import _brief


class _Team:
    def talk(self, member: str, text: str, **_: Any) -> Any:
        return SimpleNamespace(id="abc123", project="")

    def label(self, project: str) -> str:
        return ""

    def wait(self, ids: list[str], timeout: float) -> list[Any]:
        return []  # still running

    def member(self, key: str) -> Any:
        return SimpleNamespace(key=key, name="Meera Kapoor")


def _routing() -> Routing:
    routing = Routing()
    routing.team = _Team()  # type: ignore[assignment]
    return routing


def test_on_it_in_the_app_has_no_job_id() -> None:
    line = _routing()._through_team("manager", "make a plan", "local-ui")
    assert line == "On it — I'll get back to you."
    assert "abc123" not in line and "job" not in line


def test_on_it_on_telegram_names_the_member_without_the_job_id() -> None:
    line = _routing()._through_team("manager", "make a plan", "telegram")
    assert line.startswith("Meera Kapoor is on it")
    assert "abc123" not in line


def test_a_job_result_in_the_thread_gets_a_brief_and_other_lines_do_not() -> None:
    long = "The site is up. Orders rose 12%. Three carts were abandoned.\n- more\n- more"
    result = SimpleNamespace(speaker="assistant", kind="text", job_id="j1", text=long)
    assert _brief(result) == {"brief": "The site is up. Orders rose 12%."}
    assert _brief(SimpleNamespace(speaker="owner", kind="text", job_id="j1", text=long)) == {}
    assert _brief(SimpleNamespace(speaker="assistant", kind="text", job_id="", text=long)) == {}
    card = SimpleNamespace(speaker="assistant", kind="approval", job_id="j1", text=long)
    assert _brief(card) == {}
