"""The speaker check inside an open talk: one note, now and then, and a guard that only refuses."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from aos.app.identity.listening import PhraseTap
from aos.app.identity.talk import EVERY_S, TalkIdentity
from aos.domain.identity.decision import Status
from aos.domain.identity.people import Role
from tests.unit.identity_support import (
    RAVI,
    STRANGER,
    MemorySecrets,
    engine_in,
    person,
    silence,
    speech,
)


class Talk:
    def __init__(self, tmp_path: Path, guard: bool = False, enrolled: bool = True) -> None:
        self.keys = MemorySecrets()
        self.engine: Any = engine_in(tmp_path, self.keys)
        if enrolled:
            self.engine.store.change(
                lambda p: p.put(person()).put(person("Ravi", RAVI, Role.TEAM))
            )
        self.time = 100.0
        self.waiting: list[Callable[[], None]] = []
        self.talk = TalkIdentity(self.engine, guard, lambda: self.time, self.waiting.append)

    def say(self, seconds: float = 4.0) -> str:
        """Sound arrives in 64 ms chunks; checks that were started run at once."""
        self.hear(speech(seconds))
        return self.talk.take_note()

    def hear(self, pcm: bytes) -> None:
        for start in range(0, len(pcm), 2048):
            self.talk.heard(pcm[start : start + 2048])
            while self.waiting:
                self.waiting.pop(0)()


def test_one_note_and_at_most_one_check_in_thirty_seconds(tmp_path: Path) -> None:
    room = Talk(tmp_path)
    room.talk.opened()
    note = room.say()
    assert "sounds like Asha (owner), high confidence" in note
    assert "approves nothing" in note
    assert room.say(8) == "" and room.engine.voice.calls == 1
    room.time += EVERY_S
    assert room.say() == "" and room.engine.voice.calls == 2  # the same person: nothing new
    room.time += EVERY_S
    room.engine.voice.vector = STRANGER
    assert "unknown speaker" in room.say()
    assert room.talk.speaker is not None and room.talk.speaker.status is Status.UNKNOWN


def test_nothing_happens_outside_a_talk_or_with_nobody_enrolled(tmp_path: Path) -> None:
    room = Talk(tmp_path)
    assert room.say() == ""
    room.talk.opened()
    room.talk.closed()
    assert room.say() == "" and room.talk.who_spoke(speech(4)) == []
    empty = Talk(tmp_path / "other", enrolled=False)
    empty.talk.opened()
    assert empty.say(10) == ""
    assert room.engine.voice.calls == empty.engine.voice.calls == 0


def test_a_check_that_ends_after_its_talk_is_thrown_away(tmp_path: Path) -> None:
    room = Talk(tmp_path)
    room.talk.opened()
    for start in range(0, 32_000 * 4, 2048):
        room.talk.heard(speech(4)[start : start + 2048])
    (late,) = room.waiting
    room.talk.closed()
    room.talk.opened()
    late()
    assert room.talk.take_note() == "" and room.talk.speaker is None


def test_silence_costs_no_model_and_speech_after_it_is_still_checked(tmp_path: Path) -> None:
    room = Talk(tmp_path)
    room.talk.opened()
    room.hear(silence(40))
    assert room.engine.voice.calls == 0 and len(room.talk._audio) <= 10 * 32_000
    assert "Asha" in room.say(6)


def test_a_deleted_person_is_forgotten_by_the_open_talk(tmp_path: Path) -> None:
    room = Talk(tmp_path, guard=True)
    room.talk.opened()
    room.hear(speech(4))
    assert room.talk.withholds_private() is False
    room.engine.delete("asha")
    assert room.talk.take_note() == "" and room.talk.speaker is None
    assert room.talk.withholds_private() is True


def test_a_failed_check_never_stops_the_talk_or_logs_its_detail(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    room = Talk(tmp_path)

    def fail() -> None:
        raise RuntimeError("detail with 0.12345")

    room.engine.voice.before = fail
    room.talk.opened()
    assert room.say() == ""
    assert "RuntimeError" in caplog.text and "0.12345" not in caplog.text


def test_a_phrase_being_enrolled_is_taken_before_anything_else_hears_it(tmp_path: Path) -> None:
    tap = PhraseTap(lambda: "")
    talk = TalkIdentity(engine_in(tmp_path), tap=tap)
    assert talk.takes(b"\x01\x02") is False
    tap.recording = True
    assert talk.takes(b"\x01\x02") is True


# ---------------------------------------------------------------- guard_private


def test_without_the_guard_nothing_is_refused(tmp_path: Path) -> None:
    room = Talk(tmp_path)
    room.engine.voice.vector = STRANGER
    room.talk.opened()
    assert "unknown" in room.say()
    assert room.talk.refuses("ask_team") == "" and not room.talk.withholds_private()


def test_the_guard_holds_until_the_owner_is_recognised_and_again_after(tmp_path: Path) -> None:
    room = Talk(tmp_path, guard=True)
    room.talk.opened()
    for tool in ("ask_team", "recall", "remember", "approvals_waiting", "quit_app", "new_tool"):
        assert "only the owner's recognised voice" in room.talk.refuses(tool)
    assert room.talk.refuses("stand_by") == ""
    room.say()
    assert room.talk.refuses("ask_team") == ""
    for other in (RAVI, STRANGER, (0.72, 0.69, 0.0)):  # known but not the owner; unknown; unclear
        room.time += EVERY_S
        room.engine.voice.vector = other
        assert "no private memory" in room.say()
        assert room.talk.refuses("ask_team") and room.talk.withholds_private()
    room.talk.closed()
    room.talk.opened()
    assert room.talk.withholds_private()


@pytest.mark.parametrize("trouble", ["locked", "error", "nobody"])
def test_the_guard_stays_shut_when_the_check_cannot_run(tmp_path: Path, trouble: str) -> None:
    room = Talk(tmp_path, guard=True, enrolled=trouble != "nobody")
    if trouble == "locked":
        room.keys.kept.clear()
    if trouble == "error":

        def fail() -> None:
            raise RuntimeError

        room.engine.voice.before = fail
    room.talk.opened()
    assert "unknown speaker" in room.say()
    assert room.talk.refuses("ask_team")
