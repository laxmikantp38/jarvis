"""Work for another computer: expiry, once only, approval bound to one computer, honest results."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.computer.result import DONE, FAILED, NEEDS_APPROVAL, REFUSED, UNVERIFIED
from aos.app.devices.agent import EXPIRED, NO_HUB, WRONG_APPROVAL, Agent
from aos.app.devices.book import DeviceBook, Peer
from aos.app.devices.envelope import Refused
from aos.app.devices.ledger import Ledger
from aos.app.devices.mailbox import BUSY, MAX_WAITING, NO_RESULT, NOT_TAKEN, Mailbox
from aos.app.devices.remote import (
    NOT_MAIN,
    TOOL,
    DeviceRun,
    Remote,
    device_spec,
    level_of,
)
from aos.app.devices.work import Answer, Approval, Work, fingerprint, new_work, read_work
from aos.app.system.role import Role
from aos.domain.execution.approval import Channel, Outcome
from aos.domain.execution.permission import Level
from aos.entrypoints.service.device_wiring import LocalRunner
from tests.unit.devices_support import Wire, World, about, identity, peer_of
from tests.unit.test_computer_control import world


class Side:
    """The second computer: an `Agent` with a counted runner, on the fake wire."""

    def __init__(self, w: World, folder: Path, runner: Any = None) -> None:
        self.ran: list[Work] = []
        self.wire = Wire(w)
        self.told: list[dict[str, object]] = []
        self.book = DeviceBook(folder / "second.json", "second")
        self.book.add(peer_of(w.hub_key, "first"))
        self.runner = runner or (lambda work, _main: Answer(DONE, f"did {work.tool}"))

        def run(work: Work, main: Peer) -> Answer:
            self.ran.append(work)
            return self.runner(work, main)

        self.agent = Agent(
            identity=w.agent_key,
            book=self.book,
            client=lambda: self.wire,
            runner=run,
            ledger=Ledger(folder / "done.json", w.clock),
            about=lambda: about("second"),
            now=w.clock,
            tell=lambda _kind, facts: self.told.append(facts),
        )
        self.agent.start()

    def stop(self) -> None:
        self.agent.stop()


@pytest.fixture
def pair(tmp_path: Path) -> Any:
    w = World(tmp_path, hold_s=0.2)
    side = Side(w, tmp_path)
    yield w, side
    side.stop()


def until(test: Any, seconds: float = 3.0) -> None:
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.01)


def test_work_runs_there_once_and_its_result_comes_back(pair: Any) -> None:
    w, side = pair
    until(lambda: side.agent.hub is not None)
    done = w.hub.send(w.agent_key.id, new_work("desktop.open", {"app": "notepad"}, w.clock()))
    assert (done.status, done.evidence) == (DONE, "did desktop.open")
    assert [r.inputs for r in side.ran] == [{"app": "notepad"}]
    assert side.agent.ledger.recent()[0]["status"] == DONE


def test_an_offline_computer_is_said_at_once_and_nothing_waits(tmp_path: Path) -> None:
    w = World(tmp_path)
    began = time.monotonic()
    done = w.hub.send(w.agent_key.id, new_work("desktop.open", {"app": "x"}, w.clock()))
    assert (done.status, done.stage) == (FAILED, "offline") and time.monotonic() - began < 0.2
    assert not w.hub._mailbox(w.agent_key.id)._jobs


def test_work_queued_while_it_reconnects_is_not_lost_in_its_hello(tmp_path: Path) -> None:
    w = World(tmp_path, hold_s=0.2)
    w.hub._mailbox(w.agent_key.id).heard()  # its last sign of life was a moment ago
    answers: list[Answer] = []
    work = new_work("desktop.open", {"app": "word"}, now=w.clock())
    asking = threading.Thread(target=lambda: answers.append(w.hub.send(w.agent_key.id, work)))
    asking.start()
    time.sleep(0.05)
    side = Side(w, tmp_path)
    asking.join(5)
    side.stop()
    assert [a.status for a in answers] == [DONE]
    assert len(side.ran) == 1


def test_the_same_id_never_runs_twice_even_after_a_restart(tmp_path: Path) -> None:
    clock = World(tmp_path).clock
    work = new_work("desktop.open", {"app": "x"}, clock())
    first = Ledger(tmp_path / "l.json", clock)
    assert first.begin(work, "h") and not first.begin(work, "h")
    again = Ledger(tmp_path / "l.json", clock)
    assert not again.begin(work, "h")
    assert [(i, a.status) for i, a in again.untold("h")] == [(work.id, UNVERIFIED)]


def test_a_damaged_or_unwritable_ledger_runs_nothing_older(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = World(tmp_path).clock
    work = new_work("desktop.open", {"app": "x"}, clock())
    (tmp_path / "l.json").write_text("{", encoding="utf-8")
    clock.pass_(1)
    ledger = Ledger(tmp_path / "l.json", clock)
    assert not ledger.begin(work, "h")
    clock.pass_(1)

    def full(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("aos.app.devices.ledger.write_whole", full)
    assert not ledger.begin(new_work("desktop.open", {"app": "x"}, clock()), "h")


def test_a_lost_result_is_unverified_told_later_and_never_run_again(tmp_path: Path) -> None:
    w = World(tmp_path, hold_s=0.2)
    side = Side(w, tmp_path)
    try:
        until(lambda: side.agent.hub is not None)
        side.wire.lose = {"start"}  # it said go, but the answer never came back
        done = w.hub.send(w.agent_key.id, new_work("desktop.open", {"app": "x"}, w.clock()))
        assert (done.status, done.evidence) == (UNVERIFIED, NO_RESULT)
        assert side.ran == []
    finally:
        side.stop()


def test_expired_work_and_an_approval_for_another_computer_do_not_run(pair: Any) -> None:
    w, side = pair
    until(lambda: side.agent.hub is not None)
    now, inputs = w.clock(), {"app": "x"}
    late = Work("a" * 24, "desktop.open", inputs, now - 61, now - 1)
    assert w.hub.send(w.agent_key.id, late).evidence == EXPIRED
    for wrong in (
        fingerprint(identity().id, "desktop.open", inputs),
        fingerprint(w.agent_key.id, "desktop.open", {"app": "y"}),
        fingerprint(w.agent_key.id, "desktop.window", inputs),
    ):
        given = Approval("1", Channel.LOCAL_UI, wrong)
        done = w.hub.send(w.agent_key.id, new_work("desktop.open", inputs, now, given))
        assert (done.status, done.evidence) == (REFUSED, WRONG_APPROVAL)
    assert side.ran == []


def test_no_go_while_the_main_computer_is_switched_off(pair: Any) -> None:
    w, side = pair
    until(lambda: side.agent.hub is not None)
    w.hub.may_send = lambda: False
    done = w.hub.send(w.agent_key.id, new_work("desktop.open", {"app": "x"}, w.clock()))
    assert (done.status, done.evidence) == (FAILED, NOT_TAKEN) and side.ran == []


def test_the_emergency_stop_and_a_removal_take_back_what_has_not_started() -> None:
    box = Mailbox()
    box.heard()
    answers: list[Answer] = []
    work = new_work("desktop.open", {"app": "x"}, 0)
    waiting = threading.Thread(target=lambda: answers.append(box.put(work)))
    waiting.start()
    until(lambda: bool(box._jobs))
    assert box.stop() == 1
    waiting.join(2)
    assert answers[0].status == REFUSED and not box.start(work.id)
    box.close("removed")
    assert box.put(work).stage == "offline"


def test_only_so_much_waits_and_a_result_counts_once() -> None:
    async def not_gone() -> bool:
        return False

    box = Mailbox(start_s=0.5, run_s=0.5)
    box.heard()
    works = [new_work("desktop.open", {"app": str(n)}, 0) for n in range(MAX_WAITING + 1)]
    answers: dict[str, Answer] = {}

    def put(work: Work) -> None:
        answers[work.id] = box.put(work)

    threads = [threading.Thread(target=put, args=(work,)) for work in works[:-1]]
    for one in threads:
        one.start()
    until(lambda: len(box._jobs) == MAX_WAITING)
    assert box.put(works[-1]).evidence == BUSY
    work = asyncio.run(box.next(0, not_gone))
    assert work is not None
    assert not box.result(work.id, Answer(DONE, "early"))  # it was never told to go
    assert box.start(work.id) and not box.start(work.id)
    assert box.result(work.id, Answer(DONE, "ok")) and not box.result(work.id, Answer(DONE, "no"))
    box.stop()
    for one in threads:
        one.join(2)
    assert answers[work.id].evidence == "ok"


def test_work_is_not_put_into_a_closed_connection() -> None:
    async def gone() -> bool:
        return True

    box = Mailbox(start_s=0.2)
    box.heard()
    answers: list[Answer] = []
    work = new_work("desktop.open", {"app": "x"}, 0)
    waiting = threading.Thread(target=lambda: answers.append(box.put(work)))
    waiting.start()
    until(lambda: bool(box._jobs))
    assert asyncio.run(box.next(1, gone)) is None
    waiting.join(2)
    assert answers[0].stage == "not_taken" and not box.online()


@pytest.mark.parametrize(
    "change",
    [
        {"tool": "system.powershell"},
        {"tool": "desktop.type"},
        {"tool": "device.run"},
        {"id": "x"},
        {"inputs": {"app": 1}},
        {"inputs": {"app": "x" * 501}},
        {"inputs": {str(n): "x" for n in range(9)}},
        {"expires": 0},
        {"expires": 1e12},
        {"expires": True},
        {"approval": {"id": "1"}},
        {"approval": {"id": "1", "via": "voice", "fingerprint": "x"}},
    ],
)
def test_odd_work_is_refused_before_it_is_looked_at(change: dict[str, Any]) -> None:
    good = new_work("desktop.open", {"app": "x"}, 100.0).as_json()
    assert read_work(good).tool == "desktop.open"
    with pytest.raises(Refused):
        read_work({**good, **change})


def test_with_no_main_computer_it_says_so_and_one_that_refuses_is_named(tmp_path: Path) -> None:
    w = World(tmp_path)
    side = Side(w, tmp_path)
    side.stop()
    side.agent._stop.clear()
    side.wire.up = False
    assert not side.agent.serve_once() and side.agent.problem == NO_HUB
    side.wire.up = True
    w.book.remove(w.agent_key.id)
    assert not side.agent.serve_once()
    assert "first refused this computer" in side.agent.problem


def test_it_finds_the_new_main_computer_after_a_takeover(tmp_path: Path) -> None:
    w = World(tmp_path, hold_s=0.1)
    side = Side(w, tmp_path)
    try:
        until(lambda: side.agent.hub is not None and side.agent.hub.id == w.hub_key.id)
        third = World(tmp_path / "third", clock=w.clock, agent_key=w.agent_key, hold_s=0.1)
        side.book.add(peer_of(third.hub_key, "third"))
        old, new = side.wire, Wire(third)
        side.agent.client = lambda: SimpleNamespace(  # type: ignore[assignment, return-value]
            post=lambda peer, *rest: (new if peer.id == third.hub_key.id else old).post(
                peer, *rest
            ),
            abort=lambda: None,
        )
        old.up = False
        until(lambda: side.agent.hub is not None and side.agent.hub.id == third.hub_key.id, 6)
        done = third.hub.send(w.agent_key.id, new_work("desktop.open", {"app": "x"}, w.clock()))
        assert done.status == DONE
    finally:
        side.stop()


# --- the main computer's executor and the other computer's own rules ----------------------------


def sending(tmp_path: Path, answer: Any = None) -> SimpleNamespace:
    """The main computer's own executor and `Remote`, with what it sends kept in a list."""
    home = world(tmp_path)
    w = World(tmp_path)
    sent: list[Work] = []
    held: list[str] = []
    online = [True]
    registry = home.executor.registry

    def send(ident: str, work: Work) -> Answer:
        assert ident == w.agent_key.id
        sent.append(work)
        return answer(work) if answer else Answer(DONE, "notepad is open")

    registry.register(device_spec(registry))
    home.executor.tools[TOOL] = DeviceRun(
        registry, w.book, send, lambda: held[0] if held else None, w.clock
    )
    remote = Remote(
        home.executor,
        home.control,
        w.book,
        lambda _ident: online[0],
        lambda: held[0] if held else None,
        lambda _at: "21:40",
    )
    home.executor.decisions.append(lambda r, granted: remote.decided(r, granted=granted))
    peer = w.book.get(w.agent_key.id)
    return SimpleNamespace(
        remote=remote, peer=peer, sent=sent, held=held, online=online, home=home, w=w
    )


def test_a_command_goes_through_the_executor_and_is_recorded(tmp_path: Path) -> None:
    s = sending(tmp_path)
    for _ in range(2):  # the same order twice is two orders
        assert s.remote.act(s.peer, "desktop.open", {"app": "notepad"}).status == DONE
    assert len({w.id for w in s.sent}) == 2
    assert s.home.executor.actions.rows[-1].tool == TOOL
    assert not s.home.tools["desktop.open"].calls


@pytest.mark.parametrize(
    "tool", ["system.powershell", "desktop.type", "desktop.click", "files.delete", "system.power",
             "marketing.publish", "device.run", "no.such"],
)  # fmt: skip
def test_nothing_off_the_list_is_sent(tmp_path: Path, tool: str) -> None:
    s = sending(tmp_path)
    assert s.remote.act(s.peer, tool, {}).status == REFUSED
    call = {"device": s.peer.id, "tool": tool, "inputs": "{}"}
    assert level_of(s.home.executor.registry, call) is Level.HIGH_RISK
    assert not s.home.executor.tools[TOOL].invoke(call).ok and s.sent == []


def test_l3_never_travels_whatever_is_approved(tmp_path: Path) -> None:
    s = sending(tmp_path)
    s.home.executor.registry.set_level("desktop.open", Level.HIGH_RISK)
    assert s.remote.act(s.peer, "desktop.open", {"app": "x"}).status == REFUSED
    call = {"device": s.peer.id, "tool": "desktop.open", "inputs": '{"app": "x"}'}
    asked = s.home.executor.request(TOOL, call, "x")
    s.home.executor.decide(asked.id, granted=True, via=Channel.LOCAL_UI)
    s.home.executor.run(TOOL, call, "x", approval_id=asked.id)
    assert s.sent == []


def test_offline_is_answered_with_when_it_was_seen(tmp_path: Path) -> None:
    s = sending(tmp_path)
    s.online[0] = False
    s.w.book.seen(s.peer.id, s.w.clock(), "")
    done = s.remote.act(s.peer, "desktop.open", {"app": "x"})
    assert done.evidence == "Your second is offline (last seen 21:40)" and s.sent == []


def test_a_standby_or_switched_off_computer_sends_nothing(tmp_path: Path) -> None:
    s = sending(tmp_path)
    s.held.append(NOT_MAIN)
    assert s.remote.act(s.peer, "desktop.open", {"app": "x"}).evidence == NOT_MAIN
    assert s.sent == []


def test_an_approval_is_for_one_computer_and_one_command(tmp_path: Path) -> None:
    s = sending(tmp_path)
    executor = s.home.executor
    executor.registry.set_level("desktop.open", Level.APPROVAL)
    done = s.remote.act(s.peer, "desktop.open", {"app": "notepad"})
    assert done.status == NEEDS_APPROVAL and s.sent == []
    asked = executor.approvals.get(done.approval_id)
    assert asked.level is Level.APPROVAL and "second" in asked.target and "notepad" in asked.target
    s.remote._waiting.clear()  # so that only the calls below use it
    executor.decide(asked.id, granted=True, via=Channel.TELEGRAM)
    right = {"device": s.peer.id, "tool": "desktop.open", "inputs": '{"app": "notepad"}'}
    third = identity()
    s.w.book.add(peer_of(third, "third"))
    for wrong in (
        {**right, "device": third.id},
        {**right, "inputs": '{"app": "calc"}'},
        {**right, "tool": "desktop.window"},
    ):
        executor.registry.set_level("desktop.window", Level.APPROVAL)
        executor.run(TOOL, wrong, "x", approval_id=asked.id)
        assert s.sent == []
    executor.run(TOOL, right, "x", approval_id=asked.id)
    assert len(s.sent) == 1
    given = s.sent[0].approval
    assert given.via is Channel.TELEGRAM
    assert given.fingerprint == fingerprint(s.peer.id, "desktop.open", {"app": "notepad"})
    assert executor.approvals.get(asked.id).outcome is Outcome.USED


def test_his_yes_sends_it_and_a_no_does_not(tmp_path: Path) -> None:
    s = sending(tmp_path)
    s.home.executor.registry.set_level("desktop.open", Level.APPROVAL)
    first = s.remote.act(s.peer, "desktop.open", {"app": "a"})
    s.home.executor.decide(first.approval_id, granted=False, via=Channel.LOCAL_UI)
    second = s.remote.act(s.peer, "desktop.open", {"app": "b"})
    s.home.executor.decide(second.approval_id, granted=True, via=Channel.LOCAL_UI)
    until(lambda: bool(s.sent))
    time.sleep(0.05)
    assert [w.inputs for w in s.sent] == [{"app": "b"}]


def test_when_the_other_computer_wants_a_yes_he_is_asked_here(tmp_path: Path) -> None:
    def answer(work: Work) -> Answer:
        if work.approval is None:
            return Answer(NEEDS_APPROVAL, "asks", "approval")
        return Answer(DONE, "ok")

    s = sending(tmp_path, answer)
    done = s.remote.act(s.peer, "desktop.open", {"app": "a"})
    assert done.status == NEEDS_APPROVAL and len(s.sent) == 1
    s.home.executor.decide(done.approval_id, granted=True, via=Channel.LOCAL_UI)
    until(lambda: len(s.sent) == 2)
    assert s.sent[1].approval is not None and s.sent[1].id != s.sent[0].id


@pytest.mark.parametrize(
    ("given", "status"),
    [(DONE, DONE), (UNVERIFIED, UNVERIFIED), (FAILED, FAILED), (REFUSED, REFUSED)],
)
def test_the_result_is_told_as_it_is(tmp_path: Path, given: str, status: str) -> None:
    s = sending(tmp_path, lambda _work: Answer(given, "what it saw"))
    done = s.remote.act(s.peer, "desktop.open", {"app": "a"})
    assert (done.status, done.evidence) == (status, "what it saw")


def test_the_other_computers_own_switches_win(tmp_path: Path) -> None:
    there = world(tmp_path)
    paused = [False]
    runner = LocalRunner(there.control, lambda: paused[0])
    main = peer_of(identity(), "first")
    work = new_work("desktop.open", {"app": "x"}, 0)
    assert runner(work, main).status == DONE
    there.control.switch.set(False)
    done = runner(work, main)
    assert (done.status, done.stage) == (REFUSED, "switched_off")
    there.control.switch.set(True)
    paused[0] = True
    assert runner(new_work("system.info", {}, 0), main).status == REFUSED
    paused[0] = False
    there.executor.registry.set_enabled("desktop.open", enabled=False)
    assert runner(work, main).status == REFUSED
    assert len(there.tools["desktop.open"].calls) == 1


def test_an_l2_order_runs_there_only_with_his_yes_and_is_recorded(tmp_path: Path) -> None:
    there = world(tmp_path)
    there.executor.registry.set_level("desktop.open", Level.APPROVAL)
    runner = LocalRunner(there.control, lambda: False)
    main = peer_of(identity(), "first")
    assert runner(new_work("desktop.open", {"app": "x"}, 0), main).status == NEEDS_APPROVAL
    assert there.executor.approvals.rows == {}  # nothing left waiting on that computer
    given = Approval("1", Channel.TELEGRAM, "checked by the agent")
    assert runner(new_work("desktop.open", {"app": "x"}, 0, given), main).status == DONE
    assert there.executor.actions.rows[-1].approved_by is Channel.TELEGRAM
    there.executor.registry.set_level("desktop.open", Level.HIGH_RISK)
    assert runner(new_work("desktop.open", {"app": "x"}, 0, given), main).status == REFUSED
    assert len(there.tools["desktop.open"].calls) == 1


def test_orders_lift_only_the_standby_hold() -> None:
    from aos.app.devices.orders import standby_hold, under_orders

    role = SimpleNamespace(role=Role.STANDBY, refusal=lambda: "standby")
    assert standby_hold(role) == "standby"  # type: ignore[arg-type]
    with under_orders():
        assert standby_hold(role) is None  # type: ignore[arg-type]
        assert role.refusal() == "standby"  # what publishing asks is not changed
        role.role = Role.CHECKING
        assert standby_hold(role) == "standby"  # type: ignore[arg-type]
    role.role = Role.STANDBY
    assert standby_hold(role) == "standby"  # type: ignore[arg-type]


def test_no_member_of_the_team_holds_the_tool() -> None:
    from aos.adapters.system.settings import Settings
    from aos.domain.team.members import roster_of

    assert not [m.key for m in roster_of(Settings()) if m.holds(TOOL)]
