"""Signed messages between two computers: every way one can be wrong is refused."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from aos.app.devices.envelope import (
    MAX_BYTES,
    MAX_NONCES,
    RateLimit,
    Refused,
    ReplayCache,
    check,
    parse,
    seal,
)
from aos.app.devices.hub import BURST
from tests.unit.devices_support import Clock, World, identity


def poll(world: World, **changes: Any) -> bytes:
    raw, _ = seal(
        changes.pop("key", world.agent_key),
        changes.pop("to", world.hub_key.id),
        changes.pop("purpose", "poll"),
        changes.pop("body", {}),
        now=changes.pop("now", world.clock),
        **changes,
    )
    return raw


def altered(raw: bytes, **fields: Any) -> bytes:
    return json.dumps({**json.loads(raw), **fields}).encode()


def test_a_right_message_is_answered_with_a_signed_answer_to_that_very_request(
    tmp_path: Path,
) -> None:
    w = World(tmp_path)
    raw = poll(w)
    answer = parse(w.handle("poll", raw))
    nonce = json.loads(raw)["nonce"]
    check(answer, w.hub_key.public, to=w.agent_key.id, purpose="reply:poll", re=nonce,
          now=w.clock())  # fmt: skip
    assert answer.content() == {"work": None}
    with pytest.raises(Refused, match="another request"):
        check(answer, w.hub_key.public, to=w.agent_key.id, purpose="reply:poll", re="0" * 32,
              now=w.clock())  # fmt: skip


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda raw: altered(raw, body='{"hello":true}'), "bad signature"),
        (lambda raw: altered(raw, time=json.loads(raw)["time"] + 1), "bad signature"),
        (lambda raw: altered(raw, nonce="a" * 32), "bad signature"),
        (lambda raw: altered(raw, sig="0" * 128), "bad signature"),
        (lambda raw: altered(raw, sig=""), "bad sig"),
        (lambda raw: altered(raw, extra="x"), "wrong fields"),
        (lambda raw: altered(raw, time="now"), "wrong types"),
        (lambda raw: altered(raw, time=True), "wrong types"),
        (lambda raw: altered(raw, **{"from": "../../etc"}), "bad from"),
        (lambda raw: raw[:-5], "not JSON"),
        (lambda _raw: b"[]", "wrong fields"),
        (lambda _raw: b"[" * 20_000, "not JSON|wrong fields"),
        (lambda raw: raw + b" " * MAX_BYTES, "too large"),
    ],
)
def test_an_altered_or_malformed_message_is_refused(
    tmp_path: Path, change: Callable[[bytes], bytes], why: str
) -> None:
    w = World(tmp_path)
    with pytest.raises(Refused, match=why):
        w.handle("poll", change(poll(w)))


def test_a_forged_sender_is_refused(tmp_path: Path) -> None:
    w = World(tmp_path)
    stranger = identity()
    with pytest.raises(Refused, match="unknown computer"):
        w.handle("poll", poll(w, key=stranger))
    with pytest.raises(Refused, match="bad signature"):  # says it is the paired one
        w.handle("poll", altered(poll(w, key=stranger), **{"from": w.agent_key.id}))


def test_a_replayed_message_is_refused(tmp_path: Path) -> None:
    w = World(tmp_path)
    raw = poll(w)
    w.handle("poll", raw)
    with pytest.raises(Refused, match="replayed"):
        w.handle("poll", raw)


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"body": "\ud800"}, "broken text"),
        ({"re": "\udfff"}, "broken text"),
        ({"time": 10**400}, "no such time"),
        ({"time": -(10**400)}, "no such time"),
        ({"time": -1}, "no such time"),
    ],
)
def test_half_characters_and_impossible_times_are_refused_not_a_crash(
    tmp_path: Path, fields: dict[str, Any], why: str
) -> None:
    w = World(tmp_path)
    with pytest.raises(Refused, match=why):
        w.handle("poll", altered(poll(w), **fields))


def test_half_a_character_hidden_in_a_signed_body_is_refused(tmp_path: Path) -> None:
    w = World(tmp_path)
    message = replace(parse(poll(w)), body='{"note":"\\ud800"}')
    with pytest.raises(Refused, match="broken text"):
        message.content()


def test_a_message_from_before_a_restart_is_refused(tmp_path: Path) -> None:
    w = World(tmp_path)
    raw = poll(w)
    w.handle("poll", raw)
    w.clock.pass_(5)
    again = World(tmp_path, clock=w.clock, hub_key=w.hub_key, agent_key=w.agent_key)
    with pytest.raises(Refused, match="before this listener started"):
        again.handle("poll", raw)


@pytest.mark.parametrize("skew", [-61, 61])
def test_a_stale_or_future_message_is_refused(tmp_path: Path, skew: float) -> None:
    w = World(tmp_path)
    with pytest.raises(Refused, match="60 second window"):
        w.handle("poll", poll(w, now=lambda: w.clock() + skew))


def test_a_message_for_another_computer_or_purpose_is_refused(tmp_path: Path) -> None:
    w = World(tmp_path)
    with pytest.raises(Refused, match="another computer"):
        w.handle("poll", poll(w, to=identity().id))
    with pytest.raises(Refused, match="wrong purpose"):
        w.handle("result", poll(w))
    with pytest.raises(Refused, match="no such purpose"):
        w.handle("settings", poll(w, purpose="settings"))


def test_a_removed_computer_is_refused_at_once(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.handle("poll", poll(w))
    w.book.remove(w.agent_key.id)
    w.hub.forget(w.agent_key.id)
    with pytest.raises(Refused, match="unknown computer"):
        w.handle("poll", poll(w))


def test_the_rate_limit_comes_before_everything(tmp_path: Path) -> None:
    w = World(tmp_path)
    for _ in range(BURST):
        with pytest.raises(Refused, match="not JSON"):
            w.handle("poll", b"x")
    with pytest.raises(Refused, match="too many"):
        w.handle("poll", poll(w))


def test_the_limits_stay_small_and_fail_closed() -> None:
    clock = Clock(1000.0)
    limit = RateLimit(60, 2, clock)
    assert [limit.allows("a") for _ in range(3)] == [True, True, False]
    clock.pass_(1)
    assert limit.allows("a")
    for n in range(400):
        limit.allows(str(n))
    assert len(limit._left) <= 256
    cache, key = ReplayCache(clock), identity()
    clock.pass_(1)
    for _ in range(3):
        cache.take(parse(seal(key, "", "poll", {}, now=clock)[0]))
    cache._seen[key.id].update({str(n): clock() for n in range(MAX_NONCES)})
    with pytest.raises(Refused, match="too many"):
        cache.take(parse(seal(key, "", "poll", {}, now=clock)[0]))
