"""Taking over needs a whole unbroken hold: one lost probe is not a confirmation."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from aos.app.system.role import Answer, Role
from tests.unit.test_role import START, Clock, Script, started


def test_one_lost_probe_does_not_finish_a_claim(tmp_path: Path) -> None:
    clock = Clock()
    role = started(
        tmp_path, clock, Answer.TAKEN, Answer.TAKEN, Answer.OFFLINE, Answer.TAKEN, Answer.FREE
    )
    role.take_over()
    asked = clock.now()
    role.step()
    assert role.active and role.took_over()
    assert clock.now() - asked >= timedelta(seconds=90)  # a whole hold after the blip


@pytest.mark.parametrize(
    "answers",
    [
        (Answer.OFFLINE,),
        (*[Answer.TAKEN] * 40, Answer.OFFLINE),
        (*[Answer.TAKEN] * 40, Answer.OFFLINE, Answer.TAKEN),  # back, but not for long enough
    ],
)
def test_a_claim_that_never_held_leaves_it_on_standby(
    tmp_path: Path, answers: tuple[Answer, ...]
) -> None:
    clock = Clock()
    role = started(tmp_path, clock, Answer.TAKEN, *answers)
    role.take_over()
    asked = clock.now()
    role.step()
    assert role.role is Role.STANDBY and role.refusal() and not role.took_over()
    assert clock.now() - asked >= timedelta(seconds=150)  # it did try until the limit
    assert role.holds(START - timedelta(hours=1))


def test_after_a_lost_claim_it_still_takes_over_once_nobody_reads(tmp_path: Path) -> None:
    clock = Clock()
    role = started(tmp_path, clock, Answer.TAKEN, Answer.OFFLINE)
    role.take_over()
    role.step()
    role._probe = Script(clock, Answer.FREE)
    clock.pass_(61)
    role.step()
    assert role.active
