"""One name heard by several computers: one of them answers."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Mapping
from typing import Any

import pytest

from aos.app.devices.wake import ELSEWHERE, OPEN_TALK, ROUND_S, TOO_OLD, Verdict, WakeDesk
from aos.app.devices.wake_client import FAILED, LIMIT_S, SLOW, WakeTurn


def desk(*others: str, round_s: float = 0.12) -> WakeDesk:
    return WakeDesk(lambda: set(others), "main", round_s=round_s)


def heard(at: WakeDesk, bids: Mapping[str, float], gap: float = 0.0) -> dict[str, Verdict]:
    """Everybody asks, each on its own thread, `gap` seconds apart."""
    said: dict[str, Verdict] = {}

    def ask(who: str, level: float) -> None:
        said[who] = at.ask(who, level, 20)

    threads = []
    for who, level in bids.items():
        one = threading.Thread(target=ask, args=(who, level))
        one.start()
        threads.append(one)
        time.sleep(gap)
    for one in threads:
        one.join(3)
    return said


def winners(said: Mapping[str, Verdict]) -> list[str]:
    return [who for who, verdict in said.items() if verdict.answer]


@pytest.mark.parametrize(
    ("bids", "winner"),
    [
        ({"main": 0.3, "mac": 0.8}, "mac"),
        ({"mac": 0.2, "main": 0.6}, "main"),
        ({"main": 0.4, "mac": 0.5, "office": 0.9}, "office"),
        ({"office": 0.5, "mac": 0.9, "main": 0.1}, "mac"),
    ],
)
def test_the_loudest_of_two_or_three_answers(bids: dict[str, float], winner: str) -> None:
    said = heard(desk("mac", "office"), bids, gap=0.01)
    assert winners(said) == [winner]
    assert {v.why for who, v in said.items() if who != winner} == {ELSEWHERE}


def test_a_tie_goes_to_the_computer_used_last() -> None:
    at = desk("mac", "office")
    at.used("office")
    assert winners(heard(at, {"main": 0.80, "mac": 0.82, "office": 0.78}, 0.01)) == ["office"]
    fresh = desk("mac")
    assert winners(heard(fresh, {"mac": 0.5, "main": 0.5}, 0.01)) == ["main"]


def test_only_one_talk_at_a_time_until_it_is_over() -> None:
    at = desk("mac", "office")
    assert winners(heard(at, {"mac": 0.9})) == ["mac"]
    assert at.ask("office", 1.0, 0) == Verdict(False, OPEN_TALK)
    assert at.opened("main") == Verdict(False, OPEN_TALK)
    at.done("office")  # not its talk to end
    assert at.ask("main", 1.0, 0).why == OPEN_TALK
    at.done("mac")
    assert at.opened("main").answer


def test_a_late_ask_for_the_same_call_loses() -> None:
    at = desk("mac", "office")
    assert winners(heard(at, {"mac": 0.2})) == ["mac"]
    at.done("mac")
    assert at.ask("office", 1.0, 100) == Verdict(False, ELSEWHERE)


def test_a_computer_that_went_away_does_not_hold_the_talk() -> None:
    there = {"mac"}
    at = WakeDesk(lambda: set(there), "main", round_s=0.05)
    assert at.opened("mac").answer
    there.clear()
    assert at.ask("main", 0.5, 0).answer


def test_a_call_heard_long_ago_or_oddly_does_not_answer() -> None:
    at = desk("mac")
    for age in (2001, -1, float("nan"), float("inf")):
        assert at.ask("mac", 0.9, age) == Verdict(False, TOO_OLD)
    assert at.ask("mac", float("nan"), 0).answer  # no level counts as silence, alone it wins


def test_the_round_is_a_quarter_second_and_nobody_waits_alone() -> None:
    assert ROUND_S == 0.25
    began = time.monotonic()
    assert desk(round_s=5).ask("main", 0.5, 0).answer
    assert heard(desk("mac", round_s=5), {"main": 0.2, "mac": 0.3})["mac"].answer
    assert time.monotonic() - began < 1
    began = time.monotonic()
    WakeDesk(lambda: {"mac"}, "main").ask("main", 0.5, 0)
    assert 0.2 < time.monotonic() - began < 0.5


class FakeDesk:
    """The service's side: answers `says`, after `takes` seconds."""

    def __init__(self, says: bool = True, takes: float = 0.0, shared: bool = True) -> None:
        self.says, self.takes, self.shared = says, takes, shared
        self.sent: list[dict[str, Any]] = []

    @property
    def events(self) -> list[str]:
        return [str(body["event"]) for body in self.sent]

    def wake(self, body: Mapping[str, Any]) -> Verdict:
        self.sent.append(dict(body))
        if body["event"] == "heard":
            time.sleep(self.takes)
            return Verdict(self.says, "" if self.says else ELSEWHERE)
        return Verdict(True)


def finish(turn: WakeTurn) -> None:
    if turn._worker is not None:
        turn._worker.shutdown(wait=True)


def test_alone_nothing_is_asked_and_no_thread_is_made() -> None:
    at = FakeDesk(says=False, shared=False)
    for turn in (WakeTurn(lambda: at), WakeTurn(lambda: None)):
        assert asyncio.run(turn.ask("nova", 0.4)).answer
        turn.opened()
        turn.done()
        assert turn._worker is None
    assert at.sent == []


def test_a_won_talk_is_given_back_once_and_a_lost_one_too() -> None:
    at = FakeDesk()
    turn = WakeTurn(lambda: at)
    assert asyncio.run(turn.ask("nova", 0.4, 30)).answer
    turn.opened()  # it was asked already
    turn.done()
    turn.done()
    at.says = False
    assert asyncio.run(turn.ask("nova", 0.4)).why == ELSEWHERE
    turn.done()
    turn.opened()  # the button: nobody was asked
    turn.done()
    finish(turn)
    assert at.sent[0] == {"event": "heard", "name": "nova", "loudness": 0.4, "age_ms": 30}
    assert at.events == ["heard", "done", "heard", "done", "opened", "done"]


def test_the_wait_has_a_hard_limit_and_a_late_yes_is_given_back() -> None:
    at = FakeDesk(takes=0.8)
    turn = WakeTurn(lambda: at)

    async def ask() -> tuple[Verdict, float]:
        began = time.monotonic()
        return await turn.ask("nova", 0.4), time.monotonic() - began

    verdict, took = asyncio.run(ask())
    assert verdict == Verdict(False, SLOW)
    assert LIMIT_S == 0.4 and took < 0.55
    finish(turn)
    assert at.events == ["heard", "done"]


def test_a_failure_is_silence() -> None:
    class Broken(FakeDesk):
        def wake(self, _body: Mapping[str, Any]) -> Verdict:
            raise OSError("down")

    assert asyncio.run(WakeTurn(Broken).ask("nova", 0.4)) == Verdict(False, FAILED)
