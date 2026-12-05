"""The chat shows a short version of a long result; the stored text is not changed."""

from __future__ import annotations

from aos.domain.team.chat_brief import MAX_CHARS, brief_of


def test_short_text_needs_no_brief() -> None:
    assert brief_of("Done. The post is scheduled.") is None


def test_first_two_sentences_of_a_long_result() -> None:
    text = "**Summary** of the week.\n\nThe site is up. Orders rose 12%.\n- a\n- b"
    assert brief_of(text) == "Summary of the week."
    text = "The site is up. Orders rose 12%. Three carts were abandoned."
    assert brief_of(text) == "The site is up. Orders rose 12%."


def test_brief_is_capped_and_plain() -> None:
    long = "# Heading " + "word " * 100
    short = brief_of(long)
    assert short is not None and len(short) <= MAX_CHARS and "#" not in short


def test_empty_text() -> None:
    assert brief_of("") is None
