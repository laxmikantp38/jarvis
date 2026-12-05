"""The owner rates a reply good or poor; a poor one with a reason becomes a lesson in memory.

Real SQLite, migrated by the real migrations, so the table, the repository and the memory
are the ones the service uses.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.channel.telegram_channel import _buttons
from aos.adapters.persistence.sqlite import work_repository
from aos.adapters.persistence.sqlite.conversation_repository import SqliteConversationRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.feedback_repository import SqliteFeedbackRepository
from aos.adapters.persistence.sqlite.studio_repository import SqliteJobRepository
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteProjectMemoryRepository,
    SqliteProjectRepository,
)
from aos.app.feedback.service import FeedbackService
from aos.app.intake.feedback_commands import ASK, UNKNOWN, FeedbackCommands
from aos.app.work.project_memory import OWNER_MARK, ProjectMemory
from aos.app.work.projects import default_projects
from aos.domain.team.conversation import Message
from aos.domain.team.feedback import Feedback, FeedbackError
from aos.domain.team.job import Job
from aos.domain.work.memory import MemoryKind
from aos.entrypoints.api.feedback_api import register_feedback_api
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.ports.channel import DeliveryResult, InboundMessage, OutboundMessage
from tests.unit.test_durable_jobs import (  # restore_agents: autouse, puts real agents back
    Desk,
    MemoryJobs,
    build,
    restore_agents,  # noqa: F401
    until,
)
from tests.unit.test_intake import build as build_intake

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
OWN = {"Origin": "http://127.0.0.1:8765"}
POST_REPLY = "Here is the GHUMR post: Kalamkari kurta, now only 1299 rupees, shop today."


@dataclass
class World:
    service: FeedbackService
    memory: ProjectMemory
    repo: SqliteFeedbackRepository
    conversation: SqliteConversationRepository
    jobs: SqliteJobRepository
    clock: list[datetime]

    def job(self, job_id: str, member: str, project: str, brief: str, result: str) -> int:
        """A finished job that began in the conversation; returns the reply's message id."""
        job = Job(job_id, member, brief[:40], brief, NOW, project=project)
        self.jobs.save(job.finished(NOW, result, ok=True))
        self.conversation.add(Message(member, "owner", brief, NOW, "telegram", project, job_id))
        said = self.conversation.add(
            Message(member, "assistant", result, NOW, "telegram", project, job_id)
        )
        return said.id

    def lessons(self, project: str) -> list[str]:
        return [e.text for e in self.memory.entries(project)]


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    sessions = session_factory(create_sqlite_engine(database))
    projects = SqliteProjectRepository(sessions)
    projects.add_missing(default_projects())
    clock = [NOW]
    memory = ProjectMemory(projects, SqliteProjectMemoryRepository(sessions), lambda: clock[0])
    repo = SqliteFeedbackRepository(sessions)
    conversation = SqliteConversationRepository(sessions)
    jobs = SqliteJobRepository(sessions)
    service = FeedbackService(repo, memory, conversation, jobs, lambda: clock[0])
    yield World(service, memory, repo, conversation, jobs, clock)
    work_repository._FTS_WARNED.clear()


def client(world: World) -> TestClient:
    app = FastAPI()
    runtime = SimpleNamespace(
        settings=SimpleNamespace(server=SimpleNamespace(port=8765)),
        feedback=world.service,
        team=SimpleNamespace(members=[SimpleNamespace(key="manager", name="Meera")]),
    )
    register_feedback_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


def said(text: str, reply_to: str = "", channel: str = "telegram") -> InboundMessage:
    return InboundMessage(channel, "1", "me", text, NOW, reply_to_text=reply_to)


class TestRating:
    def test_good_in_the_ui_stores_a_row_and_nothing_in_memory(self, world: World) -> None:
        reply = world.job("j-good", "manager", "ghumr", "plan a post", POST_REPLY)
        answer = client(world).post(
            "/api/feedback", json={"message_id": reply, "rating": "good"}, headers=OWN
        )
        assert answer.status_code == 200
        stored = world.repo.find(message_id=reply)
        assert stored is not None
        assert (stored.rating, stored.member, stored.project, stored.job_id) == (
            "good",
            "manager",
            "ghumr",
            "j-good",
        )
        assert stored.request_excerpt == "plan a post"
        assert stored.reply_excerpt.startswith("Here is the GHUMR post")
        assert world.lessons("ghumr") == []

    def test_poor_with_a_reason_becomes_one_failed_owner_lesson(self, world: World) -> None:
        reply = world.job("j-poor", "manager", "ghumr", "write a ghumr post", POST_REPLY)
        body = {"message_id": reply, "rating": "poor", "reason": "don't put prices on GHUMR posts"}
        first = client(world).post("/api/feedback", json=body, headers=OWN).json()
        again = client(world).post("/api/feedback", json=body, headers=OWN).json()
        assert first["lesson_in"] == "ghumr"
        assert again["ok"]  # the duplicate lesson is skipped, the rating still stands
        entries = world.memory.entries("ghumr")
        assert len(entries) == 1
        assert entries[0].kind is MemoryKind.FAILED
        assert entries[0].source == "owner"
        assert entries[0].text == (
            "Owner marked poor: don't put prices on GHUMR posts (asked: write a ghumr post)"
        )
        assert len(world.repo.since(NOW - timedelta(days=1))) == 1  # rated again, replaced

    def test_poor_without_a_reason_stores_only_the_row(self, world: World) -> None:
        world.job("j-bare", "manager", "ghumr", "plan", POST_REPLY)
        recorded = world.service.record("poor", job_id="j-bare")
        assert recorded.feedback.rating == "poor"
        assert recorded.lesson_in == ""
        assert world.lessons("ghumr") == []

    def test_a_correction_is_kept_as_an_owner_decision(self, world: World) -> None:
        world.job("j-fix", "manager", "ghumr", "price rule", POST_REPLY)
        world.service.record(
            "poor", "the price rule is MRP minus 10%", job_id="j-fix", correction=True
        )
        entry = world.memory.entries("ghumr")[0]
        assert entry.kind is MemoryKind.DECISION
        assert entry.text.startswith("Owner correction: the price rule is MRP minus 10%")

    def test_a_later_related_job_sees_the_lesson_as_an_owner_instruction(
        self, world: World
    ) -> None:
        world.job("j-1", "manager", "ghumr", "write a ghumr post", POST_REPLY)
        world.service.record("poor", "no prices on GHUMR creative", job_id="j-1")
        world.memory.remember("ghumr", "Instagram is the main channel", source="manager")
        brief = world.memory.context_for("ghumr", "plan a GHUMR post with creative")
        line = next(b for b in brief.splitlines() if "no prices on GHUMR creative" in b)
        assert OWNER_MARK in line
        assert "outranks older notes" in brief
        team_line = next(b for b in brief.splitlines() if "Instagram is the main channel" in b)
        assert OWNER_MARK not in team_line

    def test_a_bazaar_lesson_stays_in_bazaar(self, world: World) -> None:
        world.job("j-bz", "manager", "bazaar", "bazaar banner", "Banner done")
        recorded = world.service.record("poor", "banner text too small", job_id="j-bz")
        assert recorded.lesson_in == "bazaar"
        assert len(world.lessons("bazaar")) == 1
        assert world.lessons("ghumr") == []

    def test_no_workspace_and_no_general_workspace_keeps_the_table_only(self, world: World) -> None:
        world.job("j-none", "chief", "", "what time is it", "It is nine.")
        recorded = world.service.record("poor", "wrong zone", job_id="j-none")
        assert recorded.lesson_in == ""
        assert all(world.lessons(p) == [] for p in ("ghumr", "bazaar", "personal"))

    def test_an_unknown_reply_is_refused(self, world: World) -> None:
        with pytest.raises(FeedbackError):
            world.service.record("poor", job_id="nope")
        answer = client(world).post(
            "/api/feedback", json={"job_id": "nope", "rating": "poor"}, headers=OWN
        )
        assert answer.status_code == 400
        assert client(world).post("/api/feedback", json={"rating": "good"}).status_code == 403


class TestStats:
    def test_ten_rated_with_three_poor_is_thirty_percent(self, world: World) -> None:
        for n in range(10):
            world.repo.add(
                Feedback(
                    "manager",
                    "poor" if n < 3 else "good",
                    NOW - timedelta(days=1),
                    job_id=f"j{n}",
                    reason=f"why {n}" if n < 3 else "",
                )
            )
        world.repo.add(Feedback("manager", "poor", NOW - timedelta(days=20), job_id="old"))
        body = client(world).get("/api/feedback/stats").json()
        meera = body["members"][0]
        assert meera["name"] == "Meera"
        assert meera["days_7"] == {"rated": 10, "poor": 3, "poor_rate": 30.0}
        assert meera["days_30"]["rated"] == 11
        assert sorted(meera["reasons"]) == ["why 0", "why 1", "why 2"]


class TestTelegram:
    def test_a_final_reply_gets_good_and_poor_buttons(self) -> None:
        markup = _buttons((), "abc123")
        assert markup is not None
        data = [b.callback_data for row in markup.inline_keyboard for b in row]
        assert data == ["/rate good abc123", "/rate poor abc123"]
        assert _buttons((), "") is None

    def test_team_notify_marks_a_final_reply_with_its_job(self) -> None:
        sent: list[OutboundMessage] = []

        class Phone:
            name = "telegram"
            reaches_a_real_person = True

            def send(self, message: OutboundMessage) -> DeliveryResult:
                sent.append(message)
                return DeliveryResult("telegram", delivered=True)

        notify = TeamNotify([Phone()])  # type: ignore[list-item]
        notify.reply("telegram", "Meera: done", (), "j9")
        notify.reply("local-ui", "Meera: done", (), "j9")
        assert [m.feedback for m in sent] == ["j9"]

    def test_poor_button_asks_why_then_stores_the_reason(self, world: World) -> None:
        world.job("j-tg", "manager", "ghumr", "ghumr reel", POST_REPLY)
        commands = FeedbackCommands(world.service, lambda: world.clock[0])
        assert commands.take(said("/rate poor j-tg")) == ASK
        stored = world.repo.find(job_id="j-tg")
        assert stored is not None
        assert (stored.rating, stored.reason) == ("poor", "")
        answer = commands.take(said("too salesy"))
        assert answer is not None
        assert "ghumr" in answer
        assert world.repo.find(job_id="j-tg").reason == "too salesy"  # type: ignore[union-attr]
        assert world.lessons("ghumr")[0].startswith("Owner marked poor: too salesy")
        assert commands.take(said("make a reel for bazaar")) is None  # the wait is over

    def test_skip_leaves_only_the_mark_and_a_repeat_tap_is_one_row(self, world: World) -> None:
        world.job("j-skip", "manager", "ghumr", "ghumr reel", POST_REPLY)
        commands = FeedbackCommands(world.service, lambda: world.clock[0])
        commands.take(said("/rate poor j-skip"))
        commands.take(said("/rate poor j-skip"))
        assert commands.take(said("skip")) == "OK, noted without a reason."
        assert len(world.repo.since(NOW - timedelta(days=1))) == 1
        assert world.lessons("ghumr") == []

    def test_a_late_or_long_answer_is_not_taken_as_the_reason(self, world: World) -> None:
        world.job("j-late", "manager", "ghumr", "ghumr reel", POST_REPLY)
        commands = FeedbackCommands(world.service, lambda: world.clock[0])
        commands.take(said("/rate poor j-late"))
        world.clock[0] = NOW + timedelta(minutes=11)
        assert commands.take(said("too salesy")) is None
        assert world.lessons("ghumr") == []

    def test_a_new_request_after_poor_is_routed_not_taken_as_the_reason(self, world: World) -> None:
        world.job("j-req", "manager", "ghumr", "ghumr reel", POST_REPLY)
        intake, replies, _ = build_intake()
        intake = replace(intake, feedback=FeedbackCommands(world.service, lambda: NOW))
        intake.handle(said("/rate poor j-req"), replies.append)
        intake.handle(said("make a reel for the ruby jhumki"), replies.append)
        assert replies[0] == ASK
        assert replies[1].startswith("No model is configured")  # reached the request path
        assert world.repo.find(job_id="j-req").reason == ""  # type: ignore[union-attr]
        assert world.lessons("ghumr") == []

    def test_poor_as_a_reply_names_the_member_and_job(self, world: World) -> None:
        world.job("j-quote", "manager", "ghumr", "ghumr post", POST_REPLY)
        commands = FeedbackCommands(world.service, lambda: world.clock[0])
        answer = commands.take(said("/poor too long", reply_to=f"GHUMR: Meera: {POST_REPLY}"))
        assert answer is not None
        assert answer.startswith("Noted")
        stored = world.repo.find(job_id="j-quote")
        assert stored is not None
        assert (stored.member, stored.reason) == ("manager", "too long")

    def test_poor_on_an_unknown_message_says_so(self, world: World) -> None:
        commands = FeedbackCommands(world.service, lambda: world.clock[0])
        assert commands.take(said("/poor too long", reply_to="Approved.")) == UNKNOWN
        assert commands.take(said("/poor too long")) == UNKNOWN

    def test_the_intake_answers_a_rating_before_anything_else(self, world: World) -> None:
        world.job("j-in", "manager", "ghumr", "ghumr post", POST_REPLY)
        intake, replies, _ = build_intake()
        intake = replace(intake, feedback=FeedbackCommands(world.service, lambda: NOW))
        intake.handle(said("/rate good j-in"), replies.append)
        assert replies == ["Thanks, noted."]
        assert world.repo.find(job_id="j-in").rating == "good"  # type: ignore[union-attr]

    def test_the_team_reports_a_finished_job_with_its_id_for_the_buttons(self) -> None:
        rated: list[tuple[str, str]] = []

        class Notify:
            def __call__(self, origin: str, text: str, files: tuple[str, ...]) -> None:
                rated.append((origin, ""))

            def reply(self, origin: str, text: str, files: tuple[str, ...], job_id: str) -> None:
                rated.append((origin, job_id))

        team = build(MemoryJobs(), Desk(), notify=Notify())
        job = team.assign("manager", "plan posts", origin="telegram")
        until(lambda: bool(rated))
        assert rated == [("telegram", job.id)]


def test_a_critique_line_after_poor_is_the_reason_even_with_action_words() -> None:
    from aos.app.intake.feedback_commands import CRITIQUE

    for text in ("don't put prices on GHUMR posts", "too long, make it shorter"):
        assert text.lower().startswith(CRITIQUE)
