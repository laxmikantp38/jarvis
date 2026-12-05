"""The team meeting: API and guards, minutes from real jobs, the auto-end, phrases and /meeting,
the personal/business separation and the events. Fakes and a temp file only."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from aos.adapters.persistence.sqlite.conversation_repository import SqliteConversationRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.models import Base
from aos.app.meeting.meeting import (
    MAX_MEETING,
    MeetingError,
    Meetings,
    words_end_meeting,
    words_say_meeting,
)
from aos.app.team.conversation import Conversation
from aos.domain.events.entry import TYPES
from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import roster
from aos.domain.work.project import Division, Project
from aos.entrypoints.api.meeting_api import register_meeting_api
from aos.ports.channel import SLASH_COMMANDS, InboundMessage
from tests.unit.test_intake import NOW
from tests.unit.test_intake import build as build_intake

BASE = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
SAME = {"Origin": "http://127.0.0.1:8420", "Host": "127.0.0.1:8420"}


class Clock:
    def __init__(self) -> None:
        self.at = BASE

    def __call__(self) -> datetime:
        return self.at

    def later(self, **delta: float) -> None:
        self.at += timedelta(**delta)


class Bus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, kind: str, **fields: Any) -> None:
        assert kind in TYPES
        self.events.append((kind, fields.get("data", {})))


def job(member: str, title: str, status: JobStatus, project: str = "ghumr", **more: Any) -> Job:
    base = Job(id=f"{member}-{title}"[:20], member=member, title=title, brief="", created_at=BASE)
    return replace(base, status=status, project=project, **more)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    created = create_sqlite_engine(tmp_path / "aos.db")
    Base.metadata.create_all(created)
    yield created
    created.dispose()


class World:
    def __init__(self, engine: Engine, tmp_path: Path, jobs: list[Job]) -> None:
        self.clock = Clock()
        self.bus = Bus()
        self.sent: list[str] = []
        self.conversation = Conversation(
            SqliteConversationRepository(session_factory(engine)), self.clock
        )
        people = {m.key: m for m in roster("Chief")}
        self.team = SimpleNamespace(
            members=tuple(people.values()),
            board=lambda limit=60: jobs,
            member=people.get,
            wiring=SimpleNamespace(conversation=self.conversation),
        )
        self.meetings = Meetings(
            team=self.team,  # type: ignore[arg-type]
            path=tmp_path / "state" / "meeting.json",
            now=self.clock,
            bus=self.bus,  # type: ignore[arg-type]
            projects=lambda: [
                Project("etu", "Explore The Unmapped", "travel", division=Division.PERSONAL),
                Project("ghumr", "GHUMR", "saris", division=Division.BUSINESS),
            ],
            send=self.sent.append,
        )


def world(engine: Engine, tmp_path: Path, jobs: list[Job] | None = None) -> World:
    return World(engine, tmp_path, jobs or [])


JOBS = [
    job("engineer", "Build the wishlist", JobStatus.IN_PROGRESS),
    job("qa", "Test checkout", JobStatus.COMPLETED),
    job("manager", "Post the reel", JobStatus.WAITING_APPROVAL),
    job("producer", "Cut the Ladakh vlog", JobStatus.PLANNING, project="etu"),
]


class TestMinutes:
    def test_built_from_each_attendees_real_jobs(self, engine: Engine, tmp_path: Path) -> None:
        w = world(engine, tmp_path, JOBS)
        text = w.meetings.minutes(w.meetings.call("Weekly sync"))
        assert text.startswith("Team meeting: Weekly sync")
        assert "working on Build the wishlist" in text
        assert "last finished: Test checkout" in text
        assert "waiting on you: Post the reel" in text

    def test_an_idle_member_is_not_given_invented_work(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path, [])
        text = w.meetings.minutes(w.meetings.call())
        assert text.count("nothing running") == 4
        assert "working on" not in text

    def test_a_failed_job_is_a_blocker(self, engine: Engine, tmp_path: Path) -> None:
        w = world(engine, tmp_path, [job("qa", "Test checkout", JobStatus.FAILED)])
        assert "blocked: Test checkout failed" in w.meetings.minutes(w.meetings.call())

    def test_jobs_keep_running_the_meeting_changes_nothing(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        jobs = list(JOBS)
        w = world(engine, tmp_path, jobs)
        w.meetings.call()
        assert jobs == JOBS


class TestSeparation:
    def test_a_personal_item_is_marked_and_stays_in_the_chiefs_own_thread(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path, JOBS)
        w.meetings.call()
        mine = w.conversation.repo.active("chief", 10)
        assert len(mine) == 1
        assert "Cut the Ladakh vlog (personal)" in mine[0].text
        assert mine[0].project == ""  # untagged: an employee's context never carries it
        for key in ("engineer", "qa", "manager", "producer"):
            assert w.conversation.repo.active(key, 10) == []
        assert "Cut the Ladakh vlog (personal)" in w.sent[0]  # his own copy on his phone

    def test_business_members_context_never_includes_it(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path, JOBS)
        w.meetings.call()
        visible = [m for m in w.conversation.repo.active("chief", 10) if m.project]
        assert visible == []


class TestLifecycle:
    def test_started_and_ended_events_and_the_state_file(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path)
        started = w.meetings.call("Sync", ["engineer", "qa"])
        assert started.attendees == ("engineer", "qa")
        assert w.meetings.current() is not None
        assert (tmp_path / "state" / "meeting.json").is_file()
        w.meetings.end()
        assert w.meetings.current() is None
        assert [e for e, _ in w.bus.events] == ["meeting.started", "meeting.ended"]
        assert w.bus.events[1][1]["reason"] == "owner"

    def test_one_meeting_at_a_time_and_ending_none_is_refused(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path)
        with pytest.raises(MeetingError):
            w.meetings.end()
        w.meetings.call()
        with pytest.raises(MeetingError):
            w.meetings.call()

    def test_unknown_members_are_refused(self, engine: Engine, tmp_path: Path) -> None:
        with pytest.raises(MeetingError):
            world(engine, tmp_path).meetings.call("x", ["nobody"])

    def test_it_ends_itself_two_minutes_after_the_minutes(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path)
        w.meetings.call()
        w.clock.later(seconds=119)
        assert w.meetings.current() is not None
        w.clock.later(seconds=2)
        assert w.meetings.current() is None
        assert w.bus.events[-1] == (
            "meeting.ended",
            {"meeting": w.bus.events[-1][1]["meeting"], "reason": "time"},
        )

    def test_ten_minutes_is_the_longest_it_can_last(self) -> None:
        assert timedelta(minutes=10) == MAX_MEETING

    def test_a_meeting_survives_a_restart_through_the_state_file(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        w = world(engine, tmp_path)
        w.meetings.call("Sync")
        again = Meetings(team=w.team, path=w.meetings.path, now=w.clock)  # type: ignore[arg-type]
        assert again.current() is not None and again.current().topic == "Sync"  # type: ignore[union-attr]


class TestApi:
    def client(self, engine: Engine, tmp_path: Path) -> tuple[TestClient, World]:
        w = world(engine, tmp_path, JOBS)
        app = FastAPI()
        runtime = SimpleNamespace(
            settings=SimpleNamespace(server=SimpleNamespace(port=8420)), meetings=w.meetings
        )
        register_meeting_api(app, runtime)  # type: ignore[arg-type]
        return TestClient(app), w

    def test_none_then_call_then_end(self, engine: Engine, tmp_path: Path) -> None:
        c, _ = self.client(engine, tmp_path)
        assert c.get("/api/meeting").json() == {"meeting": None}
        made = c.post("/api/meeting", json={"topic": "Sync"}, headers=SAME)
        assert made.status_code == 200
        assert made.json()["meeting"]["attendees"] == ["engineer", "qa", "manager", "producer"]
        assert c.get("/api/meeting").json()["meeting"]["topic"] == "Sync"
        assert c.post("/api/meeting", json={}, headers=SAME).status_code == 409
        assert c.post("/api/meeting/end", headers=SAME).status_code == 200
        assert c.get("/api/meeting").json() == {"meeting": None}
        assert c.post("/api/meeting/end", headers=SAME).status_code == 409

    def test_changes_are_refused_from_another_site(self, engine: Engine, tmp_path: Path) -> None:
        c, _ = self.client(engine, tmp_path)
        foreign = {"Origin": "http://evil.example", "Host": "127.0.0.1:8420"}
        assert c.post("/api/meeting", json={}, headers=foreign).status_code == 403
        assert c.post("/api/meeting/end", headers=foreign).status_code == 403
        assert c.post("/api/meeting", json={}).status_code == 403

    def test_bad_members_are_a_400_or_409(self, engine: Engine, tmp_path: Path) -> None:
        c, _ = self.client(engine, tmp_path)
        assert c.post("/api/meeting", json={"members": "qa"}, headers=SAME).status_code == 400
        assert c.post("/api/meeting", json={"members": ["nobody"]}, headers=SAME).status_code == 409


class TestWords:
    @pytest.mark.parametrize(
        "said",
        ["call a meeting", "Team meeting", "start a meeting.", "meeting", "Call a meeting please"],
    )
    def test_clear_requests_call_one(self, said: str) -> None:
        assert words_say_meeting(said) == ""

    def test_a_topic_is_taken(self) -> None:
        assert words_say_meeting("team meeting about the sale") == "the sale"
        assert words_say_meeting("Call a meeting about Diwali stock!") == "Diwali stock"

    @pytest.mark.parametrize(
        "said",
        [
            "meeting on friday at 5",
            "I have a meeting later",
            "reschedule the team meeting",
            "status",
        ],
    )
    def test_other_sentences_are_left_for_the_chief(self, said: str) -> None:
        assert words_say_meeting(said) is None

    def test_ending_phrases(self) -> None:
        assert words_end_meeting("End the meeting.")
        assert not words_end_meeting("end of the month")


class TestIntake:
    def intake(self, engine: Engine, tmp_path: Path) -> tuple[Any, World, list[str]]:
        w = world(engine, tmp_path, JOBS)
        intake, _, _ = build_intake()
        intake = replace(intake, meetings=w.meetings, team=w.team)  # type: ignore[arg-type]
        return intake, w, []

    def say(self, intake: Any, text: str) -> str:
        lines: list[str] = []
        intake.handle(InboundMessage("local-ui", "1", "owner", text, received_at=NOW), lines.append)
        return lines[-1]

    def test_a_phrase_calls_the_meeting_and_another_ends_it(
        self, engine: Engine, tmp_path: Path
    ) -> None:
        intake, w, _ = self.intake(engine, tmp_path)
        assert "meeting room" in self.say(intake, "call a meeting")
        assert w.meetings.current() is not None
        assert "already on" in self.say(intake, "team meeting")
        assert "over" in self.say(intake, "end the meeting")
        assert w.meetings.current() is None

    def test_telegram_slash_meeting_and_the_menu(self, engine: Engine, tmp_path: Path) -> None:
        assert "meeting" in dict(SLASH_COMMANDS)
        intake, w, _ = self.intake(engine, tmp_path)
        assert "meeting room" in self.say(intake, "/meeting")
        assert "over" in self.say(intake, "/meeting end")
        assert "meeting room" in self.say(intake, "/meeting the sale")
        assert w.meetings.current().topic == "the sale"  # type: ignore[union-attr]

    def test_the_events_are_known_types(self) -> None:
        assert {"meeting.started", "meeting.ended"} <= TYPES
