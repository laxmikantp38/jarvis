"""The personal assistant tells stories: whole, not fact-checked, and fit for who is there."""

from __future__ import annotations

from pathlib import Path

from aos.app.agent.loop import Outcome
from aos.app.review.answer_check import Rules, substantial
from aos.app.team.companion import Companion
from aos.domain.execution.claims import check_reply
from aos.domain.notification.plain_words import LIMIT, for_phone, report
from aos.domain.team.business_stories import REAL, real_story
from aos.domain.team.companion import MARKER
from aos.domain.team.stories import MARK, in_short

STORY = f"{MARK} The little cloud\n\n" + "The little cloud drifted over the hill. " * 40


def test_she_can_tell_stories_in_every_manner_and_on_a_call() -> None:
    her = Companion()
    for mode in ("companion", "professional", "quiet"):
        assert her.update({"mode": mode})
        for on_call in (False, True):
            how = her.manner(on_call=on_call)
            assert how.startswith(MARKER)
            assert "For a child:" in how
            assert "Romantic, for him alone" in how
            assert "never sexual or explicit" in how


def test_a_story_in_the_thread_is_remembered_by_its_title_only() -> None:
    assert in_short(STORY) == "(You told him a story: The little cloud)"


def test_a_written_real_story_makes_way_for_the_next(tmp_path: Path) -> None:
    her = Companion(tmp_path / "companion.json")
    assert REAL[0].facts in her.manner()
    her.replied(STORY)
    assert REAL[0].facts in her.manner(), "a child's story changes nothing"
    her.replied(f"{MARK} **Dhirubhai Ambani**\n\nHe went to Aden.")
    assert REAL[1].facts in her.manner()
    assert REAL[1].facts in Companion(tmp_path / "companion.json").manner(), "kept over a restart"


def test_every_real_story_is_another() -> None:
    assert len({real_story(turn).title for turn in range(len(REAL))}) == len(REAL)
    assert real_story(len(REAL)) == REAL[0]


def test_with_somebody_else_there_only_a_childrens_story() -> None:
    how = Companion().manner(owner_speaking=False)
    assert "For a child:" in how
    assert "Romantic, for him alone" not in how


def test_a_story_reaches_his_phone_whole_and_other_messages_stay_short() -> None:
    assert len(STORY) > LIMIT
    assert for_phone(STORY) == STORY.strip()
    assert for_phone(report("Mona", "a story", STORY)) == STORY.strip()
    assert len(for_phone(STORY.replace(MARK, ""))) < LIMIT + 40


def test_a_story_is_not_checked_for_facts() -> None:
    assert not substantial(Outcome(reply=STORY, steps=1), Rules())
    assert substantial(Outcome(reply=STORY.replace(MARK, ""), steps=1), Rules())


def test_what_a_character_says_is_not_a_claim_of_hers() -> None:
    assert check_reply(f'{MARK} Rain\n\n"I wrote you a letter," she said.', ()) == []
    assert check_reply("I wrote you a letter.", ()) == ["I wrote"]
