"""Two members were renamed: their old names must still reach them."""

from __future__ import annotations

import pytest

from aos.app.intake.addressing import EVERYDAY_WORDS
from aos.domain.team.formerly import FORMERLY
from aos.domain.team.members import find, roster

TEAM = roster("Marvis")


@pytest.mark.parametrize(("old", "key"), sorted(FORMERLY.items()))
def test_an_old_name_finds_the_same_member(old: str, key: str) -> None:
    member = find(TEAM, old.title())
    assert member is not None and member.key == key
    assert old not in member.name.lower()


def test_an_old_name_that_is_a_word_still_needs_a_comma() -> None:
    assert "dev" in EVERYDAY_WORDS
