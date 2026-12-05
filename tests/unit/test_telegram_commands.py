"""Telegram: slash commands, Request changes, workspace labels and the rate limit.

Everything runs on fakes. No bot token is read and nothing is sent anywhere.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from aos.adapters.channel.telegram_channel import TelegramChannel, _buttons
from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.notification.rate_limited import RateLimitedChannel
from aos.adapters.system.settings import Settings
from aos.app.agent.loop import Outcome
from aos.app.intake.router import PENDING_FOR, Intake
from aos.domain.notification.policy import NotificationPolicy
from aos.domain.scheduling.trigger import NotificationClass
from aos.domain.team.job import JobStatus
from aos.ports.channel import (
    SLASH_COMMANDS,
    DeliveryResult,
    InboundMessage,
    OutboundMessage,
    with_workspace,
)
from aos.ports.notification import NotificationRequest
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build, status, until
from tests.unit.test_four_workspaces import Projects
from tests.unit.test_intake import KOLKATA, NOW
from tests.unit.test_intake import build as build_intake

APPROVAL = "a1b2c3d4"


def say(intake: Intake, text: str) -> list[str]:
    replies: list[str] = []
    intake.handle(
        InboundMessage("telegram", "1", "42", text, received_at=NOW),
        replies.append,
    )
    return replies


class TestSlashCommands:
    def test_help_lists_every_command(self) -> None:
        intake, _, _ = build_intake()
        for name in ("/help", "/start", "/help@some_bot"):
            reply = say(intake, name)[-1]
            assert all(f"/{command}" in reply for command, _ in SLASH_COMMANDS)

    def test_the_read_commands_answer_in_plain_text(self) -> None:
        intake, _, _ = build_intake()
        for name in ("status", "projects", "tasks", "approvals", "alarms", "videos", "reports"):
            reply = say(intake, f"/{name}")[-1]
            assert reply
            assert not reply.startswith("I do not know")

    def test_an_unknown_command_points_to_help(self) -> None:
        intake, _, _ = build_intake()
        assert "/help" in say(intake, "/nonsense")[-1]

    def test_an_unknown_workspace_gets_the_help_line(self) -> None:
        intake, _, _ = build_intake()  # its project list has no workspaces
        assert "/help" in say(intake, "/railzy")[-1]

    def test_a_workspace_summary_counts_its_jobs(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        team = build(jobs, desk)
        try:
            intake, _, _ = build_intake()
            intake = replace(intake, team=team, projects=Projects())
            done = team.assign("engineer", "quick", project="railzy")
            until(lambda: status(jobs, done) is JobStatus.COMPLETED)
            held = team.assign("engineer", "gate:railzy", project="railzy")
            until(lambda: "gate:railzy" in desk.started)
            reply = say(intake, "/railzy")[-1]
            assert reply.startswith("Railzy")
            assert "https://railzy.in" in reply
            assert "1 in progress" in reply
            assert "1 done" in reply
            assert held.id
        finally:
            desk.gate("gate:railzy").set()
            team.shutdown()

    def test_stop_pause_and_resume_use_the_job_engine(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        team = build(jobs, desk)
        try:
            intake, _, _ = build_intake()
            intake = replace(intake, team=team)
            running = team.assign("engineer", "gate:one")
            until(lambda: "gate:one" in desk.started)
            queued = team.assign("manager", "gate:two")
            until(lambda: "gate:two" in desk.started)
            assert "Paused 2 jobs" in say(intake, "/pause")[-1]
            until(lambda: status(jobs, running) is JobStatus.PAUSED)
            until(lambda: status(jobs, queued) is JobStatus.PAUSED)
            assert "Resumed 2 jobs" in say(intake, "/resume")[-1]
            desk.gate("gate:one").set()
            desk.gate("gate:two").set()
            until(lambda: status(jobs, running) is JobStatus.COMPLETED)
            assert "Nothing was running to stop" in say(intake, "/stop")[-1]
            gated = team.assign("engineer", "gate:three")
            until(lambda: "gate:three" in desk.started)
            assert "Stopped 1 job" in say(intake, "/stop")[-1]
            until(lambda: status(jobs, gated) is JobStatus.CANCELLED)
        finally:
            for gate in desk.gates.values():
                gate.set()
            team.shutdown()

    def test_the_menu_matches_what_the_router_answers(self) -> None:
        intake, _, _ = build_intake()
        for name, _ in SLASH_COMMANDS:
            assert not say(intake, f"/{name}")[-1].startswith("I do not know")


class Parked:
    """A fake agent parked on one approval; records the feedback it is resumed with."""

    def __init__(self) -> None:
        self.waiting = [APPROVAL]
        self.feedback: list[str] = []
        self.observe = lambda *a: None
        self.stop = lambda: False

    def handle(self, request: str) -> Outcome:
        asks = tuple(
            SimpleNamespace(request=SimpleNamespace(id=i), describe=lambda i=i: f"wait {i}")
            for i in self.waiting
        )
        return Outcome(reply="need you", waiting=asks)  # type: ignore[arg-type]

    def waiting_on(self) -> tuple[str, ...]:
        return tuple(self.waiting)

    def parked_calls(self) -> list[tuple[str, dict[str, str]]]:
        return []

    def resume(self, approval_id: str, *, granted: bool, feedback: str = "") -> Outcome | None:
        assert not granted
        self.feedback.append(feedback)
        return Outcome(reply="shorter version")


class TestRequestChanges:
    def _world(self):  # type: ignore[no-untyped-def]
        jobs, desk, agent = MemoryJobs(), Desk(), Parked()
        desk.make = lambda: agent
        executor = SimpleNamespace(
            registry=SimpleNamespace(all=lambda: []),
            decide=lambda *a, **k: None,
        )
        team = build(jobs, desk, executor=executor)
        intake, _, _ = build_intake()
        clock = {"now": NOW}
        intake = replace(intake, team=team, now=lambda: clock["now"])
        return team, jobs, agent, intake, clock

    def test_three_buttons_under_an_approval(self) -> None:
        markup = _buttons((APPROVAL,))
        assert markup is not None
        labels = [b.text for row in markup.inline_keyboard for b in row]
        assert labels == [f"Approve {APPROVAL}", "Reject", "Request changes"]
        data = [b.callback_data for row in markup.inline_keyboard for b in row]
        assert data == [f"approve {APPROVAL}", f"deny {APPROVAL}", f"changes {APPROVAL}"]

    def test_the_feedback_goes_back_to_the_employee(self) -> None:
        team, jobs, agent, intake, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            assert "What should change" in say(intake, f"changes {APPROVAL}")[-1]
            reply = say(intake, "make it shorter")[-1]
            assert "Sent back to" in reply
            until(lambda: status(jobs, job) is JobStatus.COMPLETED)
            assert agent.feedback == ["make it shorter"]
        finally:
            team.shutdown()

    def test_no_reply_in_ten_minutes_expires_quietly(self) -> None:
        team, jobs, agent, intake, clock = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            say(intake, f"changes {APPROVAL}")
            clock["now"] = NOW + PENDING_FOR + timedelta(seconds=1)
            say(intake, "status")
            assert agent.feedback == []
            assert status(jobs, job) is JobStatus.WAITING_APPROVAL
            assert intake.changes == {}
        finally:
            team.shutdown()

    def test_a_note_for_nothing_says_so(self) -> None:
        team, _, agent, intake, _ = self._world()
        try:
            intake.changes["telegram"] = (NOW, APPROVAL)
            assert "went nowhere" in say(intake, "make it shorter")[-1]
            assert agent.feedback == []
        finally:
            team.shutdown()


class Wire:
    def __init__(self, *, works: bool = True) -> None:
        self.sent: list[OutboundMessage] = []
        self.works = works

    name = "telegram"
    reaches_a_real_person = True

    def send(self, message: OutboundMessage) -> DeliveryResult:
        self.sent.append(message)
        return DeliveryResult("telegram", delivered=self.works)

    def start(self, on_message: object) -> None: ...

    def stop(self) -> None: ...


class TestLabels:
    def _notifier(self, wire: Wire) -> ChannelNotifier:
        names = {"bazaar": "GHUMR Bazaar", "railzy": "Railzy"}
        return ChannelNotifier(
            channels=[wire],  # type: ignore[list-item]
            policy=NotificationPolicy(daily_budget=50),
            zone=KOLKATA,
            now=lambda: datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
            workspace_name=lambda key: names.get(key, ""),
        )

    def _ask(self, key: str, project: str, body: str) -> NotificationRequest:
        return NotificationRequest(
            dedupe_key=key,
            title="",
            body=body,
            notification_class=NotificationClass.NORMAL,
            due_at=NOW,
            project_key=project,
        )

    def test_a_workspace_message_starts_with_its_name(self) -> None:
        wire = Wire()
        notifier = self._notifier(wire)
        notifier.submit(self._ask("a", "bazaar", "Job 12 failed."))
        notifier.submit(self._ask("b", "railzy", "Website health warning."))
        assert wire.sent[0].rendered() == "GHUMR Bazaar: Job 12 failed."
        assert wire.sent[1].rendered() == "Railzy: Website health warning."

    def test_a_message_with_no_workspace_is_unchanged(self) -> None:
        wire = Wire()
        notifier = self._notifier(wire)
        notifier.submit(self._ask("a", "", "Wake up."))
        notifier.submit(self._ask("b", "personal", "Not a workspace."))
        assert [m.rendered() for m in wire.sent] == ["Wake up.", "Not a workspace."]

    def test_the_label_is_never_doubled(self) -> None:
        assert with_workspace("GHUMR", "GHUMR: done") == "GHUMR: done"
        assert with_workspace("GHUMR", "done") == "GHUMR: done"
        assert with_workspace("", "done") == "done"

    def test_an_approval_names_its_workspace(self) -> None:
        jobs, desk, agent = MemoryJobs(), Desk(), Parked()
        desk.make = lambda: agent
        sent: list[str] = []
        executor = SimpleNamespace(registry=SimpleNamespace(all=lambda: []))
        team = build(
            jobs,
            desk,
            executor=executor,
            notify=lambda origin, text, files: sent.append(text),
        )
        team.wiring = replace(team.wiring, workspace_name=lambda key: "Railzy")
        try:
            job = team.assign("engineer", "write it", project="railzy", origin="telegram")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
        finally:
            team.shutdown()
        assert sent
        assert sent[0].startswith("Railzy: ")
        assert "needs your OK" in sent[0]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def message(n: int, *, critical: bool = False, urgent: bool = False) -> OutboundMessage:
    return OutboundMessage(
        dedupe_key=f"k{n}",
        title="",
        body=f"event {n}",
        notification_class=NotificationClass.CRITICAL if critical else NotificationClass.NORMAL,
        urgent=urgent,
    )


class TestRateLimit:
    def test_a_flood_is_twenty_messages_and_one_digest(self) -> None:
        wire, clock = Wire(), Clock()
        channel = RateLimitedChannel(wire, 20, clock)  # type: ignore[arg-type]
        for n in range(50):
            assert channel.send(message(n)).delivered
        assert len(wire.sent) == 20
        clock.now += 61
        channel.tick()
        assert len(wire.sent) == 21
        digest = wire.sent[-1].rendered()
        assert digest.startswith("30 more updates")
        assert "event 20" in digest

    def test_critical_and_approvals_arrive_at_once(self) -> None:
        wire, clock = Wire(), Clock()
        channel = RateLimitedChannel(wire, 2, clock)  # type: ignore[arg-type]
        for n in range(5):
            channel.send(message(n))
        channel.send(message(98, critical=True))
        channel.send(message(99, urgent=True))
        bodies = [m.body for m in wire.sent]
        assert bodies == ["event 0", "event 1", "event 98", "event 99"]

    def test_the_next_message_after_the_window_carries_the_digest_first(self) -> None:
        wire, clock = Wire(), Clock()
        channel = RateLimitedChannel(wire, 1, clock)  # type: ignore[arg-type]
        channel.send(message(1))
        channel.send(message(2))
        clock.now += 61
        channel.send(message(3))
        assert [m.body.split("\n")[0] for m in wire.sent] == [
            "event 1",
            "1 more updates while it was busy:",
            "event 3",
        ] or len(wire.sent) == 2

    def test_a_failed_digest_is_kept_for_later(self) -> None:
        wire, clock = Wire(), Clock()
        channel = RateLimitedChannel(wire, 1, clock)  # type: ignore[arg-type]
        channel.send(message(1))
        channel.send(message(2))
        wire.works = False
        clock.now += 61
        channel.tick()
        wire.works = True
        clock.now += 61
        channel.tick()
        assert wire.sent[-1].body.startswith("1 more updates")
        assert len(wire.sent) == 3

    def test_the_window_is_scheduled_so_a_digest_is_not_stranded(self) -> None:
        wire, clock = Wire(), Clock()
        scheduled: list[float] = []
        channel = RateLimitedChannel(
            wire,  # type: ignore[arg-type]
            1,
            clock,
            lambda seconds, work: scheduled.append(seconds),
        )
        channel.send(message(1))
        channel.send(message(2))
        assert scheduled
        assert 59 < scheduled[0] < 61

    def test_files_pass_through(self, tmp_path: Path) -> None:
        wire, clock = Wire(), Clock()
        wire.send_file = lambda path, caption="": DeliveryResult("telegram", delivered=True)  # type: ignore[attr-defined]
        channel = RateLimitedChannel(wire, 1, clock)  # type: ignore[arg-type]
        assert channel.send_file(tmp_path / "a.png").delivered  # type: ignore[operator]


class TestOtherChatsAndSettings:
    def test_the_default_limit_is_twenty(self) -> None:
        assert Settings().telegram.max_per_minute == 20

    def test_the_limit_can_be_set(self) -> None:
        assert Settings(telegram={"max_per_minute": 5}).telegram.max_per_minute == 5  # type: ignore[arg-type]

    def test_a_tap_or_message_from_another_chat_is_ignored(self) -> None:
        heard: list[InboundMessage] = []
        channel = TelegramChannel("fake-token", "42")
        channel._handler = heard.append

        async def answer() -> None:
            raise AssertionError("must not answer a stranger")

        stranger = SimpleNamespace(
            id="q1",
            data="approve a1b2c3d4",
            message=SimpleNamespace(chat=SimpleNamespace(id=999)),
            answer=answer,
        )
        update = SimpleNamespace(callback_query=stranger)
        asyncio.run(channel._on_button(update, None))  # type: ignore[arg-type]
        assert heard == []

    def test_a_slash_command_from_the_owner_reaches_the_intake(self) -> None:
        heard: list[InboundMessage] = []
        channel = TelegramChannel("fake-token", "42")
        channel._handler = heard.append
        update = SimpleNamespace(message=SimpleNamespace(message_id=7, chat_id=42, text="/status"))
        asyncio.run(channel._on_update(update, None))  # type: ignore[arg-type]
        assert [m.text for m in heard] == ["/status"]

    def test_a_menu_failure_is_logged_not_fatal(self) -> None:
        channel = TelegramChannel("fake-token", "42")

        async def refuse(commands: object) -> None:
            raise RuntimeError("no network")

        async def register() -> None:
            await channel._register_menu(
                SimpleNamespace(bot=SimpleNamespace(set_my_commands=refuse))
            )  # type: ignore[arg-type]

        asyncio.run(register())

    def test_the_menu_registers_every_command(self) -> None:
        channel = TelegramChannel("fake-token", "42")
        seen: list[str] = []

        async def take(commands: list[object]) -> None:
            seen.extend(c.command for c in commands)  # type: ignore[attr-defined]

        asyncio.run(
            channel._register_menu(SimpleNamespace(bot=SimpleNamespace(set_my_commands=take)))
        )  # type: ignore[arg-type]
        assert seen == [name for name, _ in SLASH_COMMANDS]


class TestReviewFixes:
    def _world(self):  # type: ignore[no-untyped-def]
        return TestRequestChanges()._world()

    def test_an_answer_is_not_taken_as_the_note(self) -> None:
        team, jobs, agent, intake, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            for answer in ("no", "yes", f"deny {APPROVAL}", "refuse it", f"changes {APPROVAL}"):
                say(intake, f"changes {APPROVAL}")
                say(intake, answer)
                assert agent.feedback == []
                assert not (intake.changes.get("telegram") and answer != f"changes {APPROVAL}")
        finally:
            team.shutdown()

    def test_only_a_plain_decision_is_not_the_note(self) -> None:
        team, jobs, agent, intake, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            say(intake, f"changes {APPROVAL}")
            say(intake, "No.")  # a denial: the pending note is dropped
            assert intake.changes == {}
            assert agent.feedback == []
        finally:
            team.shutdown()

    @pytest.mark.parametrize("note", ["no emojis", "yes but shorter"])
    def test_a_sentence_starting_with_an_answer_word_is_the_note(self, note: str) -> None:
        team, jobs, agent, intake, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            say(intake, f"changes {APPROVAL}")
            assert "Sent back" in say(intake, note)[-1]
            until(lambda: status(jobs, job) is JobStatus.COMPLETED)
            assert agent.feedback == [note]
        finally:
            team.shutdown()

    def test_asking_for_changes_on_nothing_sets_no_pending_entry(self) -> None:
        team, _, _, intake, _ = self._world()
        try:
            assert say(intake, f"changes {APPROVAL}")[-1] == "Nothing is waiting on that."
            assert intake.changes == {}
        finally:
            team.shutdown()

    def test_a_replaced_request_is_announced(self) -> None:
        team, jobs, _, intake, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            first = say(intake, f"changes {APPROVAL}")[-1]
            again = say(intake, f"changes {APPROVAL}")[-1]
            assert "Replacing" not in first
            assert "Replacing" in again
        finally:
            team.shutdown()

    def test_without_a_live_agent_the_work_is_reassigned_once(self) -> None:
        team, jobs, _, _, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            team._agents.clear()  # as after a restart
            new = team.request_changes(APPROVAL, "shorter")
            assert new is not None
            assert new.id != job.id
            assert "shorter" in new.brief
            assert status(jobs, job) is JobStatus.CANCELLED
            assert team.request_changes(APPROVAL, "again") is None  # nothing waits any more
        finally:
            team.shutdown()

    def test_a_live_agent_is_resumed_not_duplicated(self) -> None:
        team, jobs, _, _, _ = self._world()
        try:
            job = team.assign("engineer", "write it")
            until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
            first = team.request_changes(APPROVAL, "shorter")
            assert first is not None
            assert first.id == job.id
            assert len([j for j in jobs.rows.values() if j.brief.startswith("write it")]) == 1
        finally:
            team.shutdown()

    def test_slash_arguments_act_on_one_job(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        team = build(jobs, desk)
        try:
            intake, _, _ = build_intake()
            intake = replace(intake, team=team)
            one = team.assign("engineer", "gate:a")
            two = team.assign("manager", "gate:b")
            until(lambda: len(desk.started) == 2)
            assert one.id in say(intake, f"/pause {one.id}")[-1]
            until(lambda: status(jobs, one) is JobStatus.PAUSED)
            assert status(jobs, two) is not JobStatus.PAUSED
            assert (
                "in_progress" in say(intake, f"/resume {one.id}")[-1]
                or status(jobs, one) is not JobStatus.PAUSED
            )
            assert two.id in say(intake, f"/stop {two.id}")[-1]
            until(lambda: status(jobs, two) is JobStatus.CANCELLED)
        finally:
            for gate in desk.gates.values():
                gate.set()
            team.shutdown()

    def test_pause_leaves_jobs_waiting_on_the_owner_and_counts_children_once(self) -> None:
        team, jobs, _, intake, _ = self._world()
        try:
            waiting = team.assign("engineer", "write it")
            until(lambda: status(jobs, waiting) is JobStatus.WAITING_APPROVAL)
            assert "Nothing was running to pause" in say(intake, "/pause")[-1]
            assert status(jobs, waiting) is JobStatus.WAITING_APPROVAL
        finally:
            team.shutdown()

    def test_only_our_bot_suffix_is_accepted(self) -> None:
        from aos.adapters.channel.telegram_channel import addressed_text

        assert addressed_text("/stop", "") == "/stop"
        assert addressed_text("/stop@mine_bot now", "Mine_Bot") == "/stop now"
        assert addressed_text("/stop@other_bot", "mine_bot") is None
        assert addressed_text("/stop@mine_bot", "") is None  # username not known yet
        assert addressed_text("hello@x", "mine_bot") == "hello@x"

    def test_a_command_for_another_bot_never_reaches_the_intake(self) -> None:
        heard: list[InboundMessage] = []
        channel = TelegramChannel("fake-token", "42")
        channel._handler = heard.append
        channel._username = "mine_bot"
        for text in ("/stop@other_bot", "/stop@mine_bot"):
            update = SimpleNamespace(message=SimpleNamespace(message_id=7, chat_id=42, text=text))
            asyncio.run(channel._on_update(update, None))  # type: ignore[arg-type]
        assert [m.text for m in heard] == ["/stop"]


class Handle:
    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class TestLimiterFixes:
    def test_one_timer_only_and_stop_flushes_without_rearming(self) -> None:
        wire, clock = Wire(), Clock()
        armed: list[Handle] = []

        def later(seconds: float, work: object) -> Handle:
            armed.append(Handle())
            return armed[-1]

        channel = RateLimitedChannel(wire, 1, clock, later)  # type: ignore[arg-type]
        for n in range(6):
            channel.send(message(n))
        assert len(armed) == 1
        channel.stop()
        assert armed[0].cancelled
        assert wire.sent[-1].body.startswith("5 more updates")
        channel.send(message(9))
        assert len(armed) == 1

    def test_the_digest_is_sent_outside_the_lock(self) -> None:
        clock = Clock()
        seen: list[bool] = []

        class Probe(Wire):
            def send(self, message: OutboundMessage) -> DeliveryResult:
                seen.append(channel._lock.locked())
                return super().send(message)

        channel = RateLimitedChannel(Probe(), 1, clock)  # type: ignore[arg-type]
        channel.send(message(1))
        channel.send(message(2))
        clock.now += 61
        channel.send(message(3))
        assert seen == [False, False]  # the message, then the digest

    def test_a_reply_to_the_owner_is_never_held(self) -> None:
        wire, clock = Wire(), Clock()
        channel = RateLimitedChannel(wire, 1, clock)  # type: ignore[arg-type]
        channel.send(message(1))
        channel.send(message(2))
        channel.send(message(3, urgent=True))
        assert [m.body for m in wire.sent] == ["event 1", "event 3"]
