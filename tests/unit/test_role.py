"""One computer is the main one: the role logic with a fake Telegram and clock, and its gates."""

from __future__ import annotations

import io
import logging
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.channel.standby_gate import StandbyGate
from aos.adapters.channel.telegram_probe import TelegramProbe
from aos.adapters.social import transport
from aos.app.system.lifecycle import Lifecycle, RunMarker
from aos.app.system.role import Answer, Probed, Role, RoleKeeper, RoleStore
from aos.domain.execution.action import Result
from aos.entrypoints.service.role_wiring import RoleFollower, hold_publishing
from aos.ports.channel import DeliveryResult
from aos.ports.media import MediaError

TOKEN = "123456:very-secret-token"
START = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.at = START

    def now(self) -> datetime:
        return self.at

    def pass_(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


class Script:
    """A probe that gives the scripted answers in turn, the last one for ever."""

    def __init__(self, clock: Clock, *answers: Answer | Probed) -> None:
        self.clock = clock
        self.answers = [a if isinstance(a, Probed) else Probed(a) for a in answers]
        self.calls = 0

    def __call__(self, wait: float) -> Probed:
        self.calls += 1
        probed = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        self.clock.pass_(wait if probed.answer is Answer.FREE else 1)
        return probed


def keeper(
    tmp_path: Path,
    clock: Clock,
    probe: Any,
    *,
    setting: str = "auto",
    said: list[dict[str, object]] | None = None,
) -> RoleKeeper:
    def wait(seconds: float) -> bool:
        clock.pass_(seconds)
        return False

    return RoleKeeper(
        setting=setting,
        probe=probe,
        store=RoleStore(tmp_path / "role.json"),
        now=clock.now,
        computer="desk",
        announce=(said if said is not None else []).append,
        wait=wait,
        jitter=lambda low, _high: max(low, 0.0),
    )


def started(tmp_path: Path, clock: Clock, *answers: Answer | Probed) -> RoleKeeper:
    role = keeper(tmp_path, clock, Script(clock, *answers))
    role.begin()
    assert role.role is Role.CHECKING
    role.step()
    return role


class TestStarting:
    def test_nobody_reading_makes_it_the_main_computer(self, tmp_path: Path) -> None:
        said: list[dict[str, object]] = []
        clock = Clock()
        role = keeper(tmp_path, clock, Script(clock, Answer.FREE), said=said)
        role.begin()
        role.step()
        assert role.active
        assert said[-1]["role"] == "active"
        assert RoleStore(tmp_path / "role.json").load() is Role.ACTIVE

    def test_another_copy_reading_makes_it_stand_by(self, tmp_path: Path) -> None:
        role = started(tmp_path, Clock(), Answer.TAKEN)
        assert role.role is Role.STANDBY
        assert "standby" in (role.refusal() or "")

    def test_unread_messages_that_sit_there_mean_nobody_is_reading(self, tmp_path: Path) -> None:
        assert started(tmp_path, Clock(), Probed(Answer.PENDING, 7)).active

    def test_unread_messages_that_move_on_mean_someone_is(self, tmp_path: Path) -> None:
        role = started(tmp_path, Clock(), Probed(Answer.PENDING, 7), Probed(Answer.PENDING, 8))
        assert role.role is Role.STANDBY

    def test_an_early_answer_is_asked_again(self, tmp_path: Path) -> None:
        assert started(tmp_path, Clock(), Answer.PENDING, Answer.TAKEN).role is Role.STANDBY

    def test_offline_on_the_first_run_is_the_main_computer(self, tmp_path: Path) -> None:
        assert started(tmp_path, Clock(), Answer.OFFLINE).active

    def test_offline_keeps_the_last_role_and_asks_again_later(self, tmp_path: Path) -> None:
        RoleStore(tmp_path / "role.json").save(Role.STANDBY)
        role = started(tmp_path, Clock(), Answer.OFFLINE)
        assert role.role is Role.STANDBY

    def test_started_offline_it_stands_by_once_the_network_shows_another(
        self, tmp_path: Path
    ) -> None:
        role = started(tmp_path, Clock(), Answer.OFFLINE, Answer.TAKEN)
        assert role.active
        role.step()
        assert role.role is Role.STANDBY

    def test_a_fixed_setting_is_never_probed(self, tmp_path: Path) -> None:
        clock = Clock()
        probe = Script(clock, Answer.FREE)
        role = keeper(tmp_path, clock, probe, setting="standby")
        role.begin()
        role.step()
        assert role.role is Role.STANDBY and probe.calls == 0
        assert role.take_over()[0] is False

    def test_without_telegram_it_is_simply_the_main_computer(self, tmp_path: Path) -> None:
        role = keeper(tmp_path, Clock(), None)
        role.begin()
        assert role.active and role.refusal() is None


class FakeTelegram:
    """One reader at a time: a new long poll ends the one waiting, which is told 409."""

    def __init__(self, wait: float) -> None:
        self.wait = wait
        self.turn = 0
        self.changed = threading.Condition()

    def __call__(self, _wait: float) -> Probed:
        with self.changed:
            self.turn += 1
            mine = self.turn
            self.changed.notify_all()
            kicked = self.changed.wait_for(lambda: self.turn != mine, self.wait)
        return Probed(Answer.TAKEN if kicked else Answer.FREE)


def test_two_computers_starting_together_end_with_one_main(tmp_path: Path) -> None:
    telegram = FakeTelegram(wait=0.4)
    clock = Clock()
    roles = []
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        role = keeper(tmp_path / name, clock, telegram)
        role.begin()
        roles.append(role)
    threads = [threading.Thread(target=r.step) for r in roles]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert sorted(r.role.value for r in roles) == ["active", "standby"]


class TestStandby:
    def test_it_takes_over_when_two_probes_in_a_row_are_free(self, tmp_path: Path) -> None:
        clock = Clock()
        role = started(tmp_path, clock, Answer.TAKEN, Answer.FREE)
        probe = role._probe
        assert role.step() == pytest.approx(300, abs=61)  # not due yet
        assert probe.calls == 1  # type: ignore[union-attr]
        clock.pass_(301)
        role.step()
        assert role.active
        assert probe.calls == 3  # type: ignore[union-attr]

    @pytest.mark.parametrize(
        "answers",
        [
            (Answer.FREE, Answer.TAKEN),
            (Answer.TAKEN,),
            (Answer.OFFLINE,),
            (Answer.FREE, Answer.OFFLINE),
        ],
    )
    def test_anything_else_keeps_it_standing_by(
        self, tmp_path: Path, answers: tuple[Answer, ...]
    ) -> None:
        clock = Clock()
        role = started(tmp_path, clock, Answer.TAKEN, *answers)
        clock.pass_(400)
        role.step()
        assert role.role is Role.STANDBY

    def test_only_what_was_queued_before_waits(self, tmp_path: Path) -> None:
        clock = Clock()
        role = started(tmp_path, clock, Answer.TAKEN)
        assert role.holds(clock.now() - timedelta(hours=1))
        assert not role.holds(clock.now() + timedelta(seconds=1))


class TestConflicts:
    def active(self, tmp_path: Path, clock: Clock) -> RoleKeeper:
        return started(tmp_path, clock, Answer.FREE)

    def test_one_conflict_is_ignored(self, tmp_path: Path) -> None:
        clock = Clock()
        role = self.active(tmp_path, clock)
        role.conflict()
        clock.pass_(120)
        role.conflict()
        assert role.active

    def test_unbroken_conflict_steps_down(self, tmp_path: Path) -> None:
        clock = Clock()
        role = self.active(tmp_path, clock)
        for _ in range(3):
            role.conflict()
            clock.pass_(20)
        assert role.active  # 40 s so far
        role.conflict()
        assert role.role is Role.STANDBY

    @pytest.mark.parametrize("break_", ["polled", "interrupted"])
    def test_an_answered_poll_or_lost_network_starts_the_count_again(
        self, tmp_path: Path, break_: str
    ) -> None:
        clock = Clock()
        role = self.active(tmp_path, clock)
        for i in range(6):  # never more than 40 s between breaks
            role.conflict()
            clock.pass_(20)
            if i in (1, 2):
                getattr(role, break_)()
        assert role.active

    def test_conflicts_are_logged_once_per_episode(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = Clock()
        role = self.active(tmp_path, clock)
        with caplog.at_level(logging.WARNING, logger="aos.app.system.role"):
            for _ in range(10):
                role.conflict()
                clock.pass_(2)
        assert len(caplog.records) == 1 and caplog.records[0].exc_info is None


class TestClaim:
    def test_it_keeps_reading_past_the_others_step_down_then_announces(
        self, tmp_path: Path
    ) -> None:
        clock = Clock()
        role = started(tmp_path, clock, Answer.TAKEN)
        asked = clock.now()
        assert role.take_over()[0]
        assert role.role is Role.CHECKING and role.refusal()
        role.step()
        assert role.active
        assert clock.now() - asked >= timedelta(seconds=90)
        assert role.took_over() and not role.took_over()

    def test_the_claimer_does_not_yield_for_three_minutes(self, tmp_path: Path) -> None:
        clock = Clock()
        role = started(tmp_path, clock, Answer.TAKEN, Answer.FREE)
        role.take_over()
        asked = clock.now()
        role.step()
        while clock.now() - asked < timedelta(seconds=175):
            role.conflict()
            clock.pass_(5)
        assert role.active
        while clock.now() - asked < timedelta(seconds=250):
            role.conflict()
            clock.pass_(5)
        assert role.role is Role.STANDBY

    def test_taking_over_the_main_computer_changes_nothing(self, tmp_path: Path) -> None:
        role = started(tmp_path, Clock(), Answer.FREE)
        assert role.take_over() == (True, "This is already the main computer.")


class Reply(io.BytesIO):
    def __enter__(self) -> Reply:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class TestProbe:
    def probe(self, answer: Any, seconds: float = 20.0) -> tuple[Probed, list[str]]:
        urls: list[str] = []
        ticks = iter([0.0, seconds])

        def opener(url: str, timeout: float) -> Reply:
            urls.append(url)
            if isinstance(answer, BaseException):
                raise answer
            return Reply(answer)

        return TelegramProbe(TOKEN, opener, lambda: next(ticks))(20), urls

    def test_it_never_confirms_an_offset(self) -> None:
        probed, urls = self.probe(b'{"ok":true,"result":[{"update_id":42}]}')
        assert probed == Probed(Answer.PENDING, 42)
        assert "offset" not in urls[0] and "allowed_updates" not in urls[0]

    def test_a_quiet_full_wait_is_free_and_a_quick_empty_answer_is_not(self) -> None:
        assert self.probe(b'{"result":[]}')[0].answer is Answer.FREE
        assert self.probe(b'{"result":[]}', seconds=1)[0].answer is Answer.PENDING

    @pytest.mark.parametrize(
        ("code", "body", "answer"),
        [
            (409, b'{"description":"terminated by other getUpdates request"}', Answer.TAKEN),
            (409, b'{"description":"while webhook is active"}', Answer.OFFLINE),
            (401, b"{}", Answer.OFFLINE),
        ],
    )
    def test_refusals(self, code: int, body: bytes, answer: Answer) -> None:
        url = f"https://api.telegram.org/bot{TOKEN}/getUpdates"
        refusal = urllib.error.HTTPError(url, code, "no", {}, io.BytesIO(body))  # type: ignore[arg-type]
        assert self.probe(refusal)[0].answer is answer

    def test_the_token_is_never_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        url = f"https://api.telegram.org/bot{TOKEN}/getUpdates"
        with caplog.at_level(logging.DEBUG):
            self.probe(urllib.error.URLError(f"cannot reach {url}"))
            self.probe(urllib.error.HTTPError(url, 500, url, {}, io.BytesIO(b"")))  # type: ignore[arg-type]
        assert caplog.records and TOKEN not in caplog.text


class Channel:
    name = "telegram"
    reaches_a_real_person = True

    def __init__(self) -> None:
        self.log: list[str] = []

    def start(self, _handler: Any) -> None:
        self.log.append("start")

    def stop(self) -> None:
        self.log.append("stop")

    def send(self, _message: Any) -> DeliveryResult:
        self.log.append("send")
        return DeliveryResult(self.name, delivered=True)

    def send_card(self, *_: Any) -> DeliveryResult:
        self.log.append("card")
        return DeliveryResult(self.name, delivered=True)


def test_standby_neither_connects_nor_sends() -> None:
    inner, active = Channel(), [False]
    gate = StandbyGate(inner, lambda: active[0])
    gate.start(lambda _m: None)
    assert not gate.send(SimpleNamespace()).delivered  # type: ignore[arg-type]
    assert not gate.send_card("t", (), ()).delivered
    assert inner.log == []
    active[0] = True
    gate.sync()
    gate.sync()
    assert gate.send_card("t", (), ()).delivered
    active[0] = False
    gate.sync()
    assert inner.log == ["start", "card", "stop"]


class TestPublishing:
    def test_the_executor_refuses_without_spending_the_approval(self, tmp_path: Path) -> None:
        from aos.app.execution.executor import Executor

        role = started(tmp_path, Clock(), Answer.TAKEN)
        recorded: list[Any] = []
        spent: list[Any] = []
        ran: list[Any] = []
        spec = SimpleNamespace(level_for=lambda _i: 3, idempotent=True)
        registry = SimpleNamespace(usable=lambda _n: spec, shown=lambda _n, given: given)
        executor = Executor(
            registry=registry,  # type: ignore[arg-type]
            tools={"marketing.publish": SimpleNamespace(invoke=ran.append)},  # type: ignore[dict-item]
            approvals=SimpleNamespace(save=spent.append, get=lambda _i: None),  # type: ignore[arg-type]
            actions=SimpleNamespace(append=recorded.append, completed_fingerprints=set),  # type: ignore[arg-type]
            now=lambda: START,
        )
        studio = SimpleNamespace()
        hold_publishing(role, executor, studio)  # type: ignore[arg-type]
        try:
            action = executor.run("marketing.publish", {"asset_id": "a"}, "ghumr", approval_id="x")
            assert action.result is Result.REFUSED  # type: ignore[union-attr]
            assert "standby" in (action.error or "")  # type: ignore[union-attr]
            assert ran == [] and spent == []
            assert "standby" in studio.hold()
        finally:
            transport.hold_public_writes(lambda: None)

    def test_the_publishing_service_refuses_before_anything(self) -> None:
        from aos.app.marketing.publishing import Publishing
        from aos.app.marketing.studio import StudioError

        studio = SimpleNamespace(hold=lambda: "on standby")
        service = Publishing(studio, None, lambda _b: "live")  # type: ignore[arg-type]
        with pytest.raises(StudioError, match="on standby"):
            service.publish("a", [])

    def test_no_public_write_leaves_a_standby_computer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def never(*_: object, **__: object) -> None:
            raise AssertionError("a call was made")

        monkeypatch.setattr(urllib.request, "urlopen", never)
        monkeypatch.setitem(transport._state, "allowed", True)
        transport.hold_public_writes(lambda: "on standby")
        try:
            request = transport.https_request(
                "https://graph.facebook.com/v1/me/feed", data=b"x", method="POST"
            )
            with pytest.raises(MediaError, match="on standby"):
                transport.send(request)
        finally:
            transport.hold_public_writes(lambda: None)


def test_a_standby_start_tells_the_app_but_not_the_phone(tmp_path: Path) -> None:
    sent: list[Any] = []
    events: list[str] = []
    life = Lifecycle(
        marker=RunMarker(tmp_path / "running", lambda: START),
        notifier=SimpleNamespace(submit=sent.append),  # type: ignore[arg-type]
        announce=lambda kind, _data: events.append(kind),
        name="Helper",
        version="1",
        zone=UTC,  # type: ignore[arg-type]
        now=lambda: START,
        last_beat=lambda: None,
        resumed=lambda: 0,
    )
    life.on_start(send=False)
    life.on_clean_stop(send=False)
    assert sent == [] and events == ["system.started"]
    assert not (tmp_path / "running").exists()


def test_promotion_catches_up_once_and_demotion_stops_the_work(tmp_path: Path) -> None:
    clock = Clock()
    role = started(tmp_path, clock, Answer.TAKEN)
    done: list[str] = []
    runtime = SimpleNamespace(
        role=role,
        channels=[],
        lifecycle=SimpleNamespace(on_start=lambda send: done.append(f"hello {send}") or ""),
        scheduler=SimpleNamespace(catch_up=lambda _now: done.append("catch up") or []),
        team=SimpleNamespace(kick=lambda: done.append("kick")),
        notifier=SimpleNamespace(send_now=lambda r: done.append(r.body)),
    )
    follower = RoleFollower(runtime)  # type: ignore[arg-type]
    follower.follow()
    assert done == ["hello False"] and not follower.active
    role.take_over()
    follower.follow()
    assert done == ["hello False"]
    role.step()
    follower.follow()
    follower.follow()
    assert done[1:] == ["catch up", "kick", "desk is now the main computer."]
    for _ in range(60):
        role.conflict()
        clock.pass_(5)
    follower.follow()
    assert not follower.active
