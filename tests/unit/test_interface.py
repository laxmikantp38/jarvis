"""The local interface.

Every section exists so the navigation does not lie, and the ones with no data
yet say so rather than rendering a zero (NFR-18).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.system.settings import Settings
from aos.app.context.modes import Modes
from aos.app.deciding.advisor import Advisor
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.finance.goals import Goals, seed_goals
from aos.app.finance.ledger import Ledger
from aos.app.review.weekly import WeeklyReview
from aos.domain.content.footage import FootageReserve
from aos.domain.notification.policy import NotificationPolicy
from aos.domain.scheduling.recurrence import EVERY_DAY, Recurrence
from aos.domain.scheduling.trigger import NotificationClass, Trigger
from aos.domain.work.event import Event
from aos.domain.work.project import Project, ProjectStatus
from aos.domain.work.task import Task
from aos.entrypoints.api.app import create_app

KOLKATA = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 9, 19, 10, 0, tzinfo=UTC)


class Repo:
    """One stand-in covering every repository the pages read."""

    def __init__(
        self,
        triggers: list[Trigger] | None = None,
        tasks: list[Task] | None = None,
        projects: list[Project] | None = None,
        events: list[Event] | None = None,
        clips: int = 0,
    ) -> None:
        self._triggers = triggers or []
        self._tasks = tasks or []
        self._projects = projects or []
        self._events = events or []
        self._reserve = FootageReserve(clips_available=clips)
        self.facts_store: dict[str, str] = {}

    def all(self) -> list:  # triggers / projects share this name
        return self._triggers or self._projects

    def open_tasks(self, project_key: str | None = None) -> list[Task]:
        return list(self._tasks)

    def recent(self, limit: int = 50) -> list[Event]:
        return list(self._events)

    def get(self) -> FootageReserve:
        return self._reserve


class Triggers(Repo):
    def all(self) -> list[Trigger]:
        return list(self._triggers)


class Projects(Repo):
    def all(self) -> list[Project]:
        return list(self._projects)


class Facts:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = values or {}

    def all(self) -> dict[str, str]:
        return dict(self._values)

    def get(self, key: str) -> tuple[str, object] | None:
        value = self._values.get(key)
        return (value, None) if value is not None else None

    def set(self, key: str, value: str, confidentiality: object) -> None:
        self._values[key] = value


class Channel:
    def __init__(self, name: str, *, real: bool) -> None:
        self._name, self._real = name, real

    @property
    def name(self) -> str:
        return self._name

    @property
    def reaches_a_real_person(self) -> bool:
        return self._real

    def send(self, message: object) -> object:
        raise NotImplementedError

    def start(self, on_message: object) -> None: ...

    def stop(self) -> None: ...


class _Ledger:
    """Stands in for both revenue and expense repositories."""

    def add(self, record: object) -> None: ...

    def all(self, certainty: object = None) -> list:
        return []

    def since(self, start: object) -> list:
        return []


class _GoalStore:
    def __init__(self) -> None:
        self.items = {g.key: g for g in seed_goals(None, date(2026, 8, 10), date(2027, 2, 10))}

    def all(self) -> list:
        return list(self.items.values())

    def get(self, key: str):
        return self.items.get(key)

    def children_of(self, key: str) -> list:
        return [g for g in self.items.values() if g.parent_key == key]

    def save(self, goal) -> None:
        self.items[goal.key] = goal

    def add_missing(self, goals: list) -> list[str]:
        return []


class Runtime:
    """Only the attributes the pages touch."""

    def __init__(self, repo: Repo, **overrides: object) -> None:
        self.settings = Settings(environment="dev", timezone="Asia/Kolkata")
        self.zone = KOLKATA
        self.triggers = overrides.get("triggers", Triggers())
        self.tasks = repo
        self.projects = overrides.get("projects", Projects())
        self.events = repo
        self.footage = repo
        self.facts = overrides.get("facts", Facts())
        self.channels = overrides.get("channels", [Channel("console", real=False)])
        revenue = _Ledger()
        self.goals = _GoalStore()
        self.ledger = Ledger(
            revenue=revenue,  # type: ignore[arg-type]
            expenses=_Ledger(),  # type: ignore[arg-type]
            events=repo,  # type: ignore[arg-type]
            now=lambda: NOW,
        )
        self.goal_engine = Goals(
            goals=self.goals,  # type: ignore[arg-type]
            revenue=revenue,  # type: ignore[arg-type]
            now=lambda: NOW,
        )
        self.clock = _Clock()
        self.reels = _Content()
        self.decisions = _Judgements()
        self.experiments = _Judgements()
        self.modes = Modes(
            facts=self.facts,  # type: ignore[arg-type]
            zone=KOLKATA,
            now=lambda: NOW,
        )
        self.agent = None
        self.executor = Executor(
            registry=build_registry(),
            tools={},
            approvals=_Approvals(),  # type: ignore[arg-type]
            actions=_ActionLog(),  # type: ignore[arg-type]
            now=lambda: NOW,
        )
        self.advisor = Advisor(
            tasks=repo,  # type: ignore[arg-type]
            projects=self.projects,  # type: ignore[arg-type]
            now=lambda: NOW,
        )
        self.review = WeeklyReview(
            advisor=self.advisor,
            ledger=self.ledger,
            goals=self.goal_engine,
            projects=self.projects,  # type: ignore[arg-type]
            tasks=repo,  # type: ignore[arg-type]
            events=repo,  # type: ignore[arg-type]
            zone=KOLKATA,
            now=lambda: NOW,
        )
        self.notifier = ChannelNotifier(
            channels=[Channel("console", real=False)],  # type: ignore[list-item]
            policy=NotificationPolicy(daily_budget=12),
            zone=KOLKATA,
            now=lambda: NOW,
        )


class _Content:
    def all(self) -> list:
        return []

    def get(self, item_id: str) -> None:
        return None

    def save(self, item: object) -> None: ...

    def record(self, reading: object) -> None: ...

    def readings(self) -> list:
        return []


class _Judgements:
    """Stands in for both the decision and experiment repositories."""

    def save(self, item: object) -> None: ...

    def get(self, item_id: str) -> None:
        return None

    def all(self) -> list:
        return []

    def matching(self, phrase: str) -> list:
        return []

    def concluded(self) -> list:
        return []


class _Approvals:
    def save(self, request: object) -> None: ...

    def get(self, request_id: str) -> None:
        return None

    def pending(self) -> list:
        return []

    def by_fingerprint(self, fingerprint: str) -> list:
        return []

    def recent(self, limit: int) -> list:
        return []


class _ActionLog:
    def append(self, action: object) -> None: ...

    def recent(self, limit: int = 50) -> list:
        return []

    def completed_fingerprints(self) -> set[str]:
        return set()


class _Clock:
    def now_utc(self) -> datetime:
        return NOW

    def now_local(self) -> datetime:
        return NOW.astimezone(KOLKATA)


def client(runtime: Runtime) -> TestClient:
    return TestClient(create_app(runtime))  # type: ignore[arg-type]


def a_trigger() -> Trigger:
    return Trigger(
        key="wake",
        title="Morning",
        body="Time to get up.",
        recurrence=Recurrence(at=time(6, 0), days=EVERY_DAY),
        notification_class=NotificationClass.CRITICAL,
        next_due_at=datetime(2026, 9, 20, 0, 30, tzinfo=UTC),
    )


class TestTheOldOfficeIsGone:
    @pytest.mark.parametrize(
        "path", ["/legacy/office", "/legacy", "/static/floor.js", "/static/floor.css"]
    )
    def test_the_old_pages_and_scripts_answer_404(self, path: str) -> None:
        assert client(Runtime(Repo())).get(path).status_code == 404

    def test_the_new_office_is_the_single_page_app(self) -> None:
        response = client(Runtime(Repo())).get("/office")

        assert response.status_code == 200
        assert "<nav>" not in response.text

    def test_the_apis_the_new_app_uses_still_answer(self) -> None:
        web = client(Runtime(Repo()))

        assert web.get("/api/state").status_code != 404
        assert web.get("/api/talk").status_code != 404
        assert web.get("/api/overview").status_code == 200
        # A route that exists refuses a bad verb or an unknown job, it is never a missing route.
        assert web.post("/api/jobs/none/pause").status_code in (400, 403, 503)
        assert web.post("/api/jobs/none/bogus").status_code == 404

    def test_the_old_agent_page_now_opens_the_new_interface(self) -> None:
        web = client(Runtime(Repo()))

        response = web.get("/agent", follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["location"] == "/approvals"


class TestRealData:
    def test_a_project_that_does_not_exist_yet_is_labelled(self) -> None:
        projects = Projects(
            projects=[
                Project(
                    key="naxova",
                    name="Naxova",
                    objective="Form the company.",
                    status=ProjectStatus.NOT_YET_FORMED,
                )
            ]
        )
        listed = client(Runtime(Repo(), projects=projects)).get("/api/projects?all=1").json()

        assert [(p["key"], p["status"]) for p in listed["projects"]] == [
            ("naxova", "not-yet-formed")
        ]
