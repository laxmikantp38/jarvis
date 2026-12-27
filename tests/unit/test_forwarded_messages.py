"""Forwarded words are somebody else's: they decide nothing and order nothing."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.intake.routing import NOT_HIS_WORDS
from aos.domain.execution.approval import Outcome
from tests.unit import test_intake as ti


@pytest.mark.parametrize("channel", ["telegram", "telegram-account"])
@pytest.mark.parametrize("voice", [False, True])
@pytest.mark.parametrize("words", ["approve {id}", "yes {id}", "yes", "deny {id}", "/stop", "stop",
                                   "spent 500 lunch", "please publish the reel"])  # fmt: skip
def test_nothing_forwarded_is_acted_on(channel: str, voice: bool, words: str) -> None:
    intake, replies, _ = ti.build()
    run = intake.execution.executor
    tool = next(t for t in run.registry.all() if t.level.name == "APPROVAL")
    asked = run.request(tool.name, dict.fromkeys(tool.inputs, "x"), target="t")
    said = dataclasses.replace(
        ti.message(words.format(id=asked.id), channel), secondhand=True, voice=voice
    )
    intake.handle(said, replies.append)
    assert replies == [NOT_HIS_WORDS]
    assert run.approvals.get(asked.id).outcome is Outcome.PENDING


def test_it_does_not_answer_a_waiting_question() -> None:
    intake, replies, _ = ti.build()
    intake.changes["telegram"] = (intake.now(), "abcd1234")
    intake.pending["telegram"] = (intake.now(), "", "a request")
    intake.handle(dataclasses.replace(ti.message("ghumr"), secondhand=True), replies.append)
    assert "telegram" in intake.changes and "telegram" in intake.pending


def test_his_own_words_still_decide() -> None:
    intake, replies, _ = ti.build()
    run = intake.execution.executor
    tool = next(t for t in run.registry.all() if t.level.name == "APPROVAL")
    asked = run.request(tool.name, dict.fromkeys(tool.inputs, "x"), target="t")
    intake.handle(ti.message(f"deny {asked.id}"), replies.append)
    assert run.approvals.get(asked.id).outcome is not Outcome.PENDING


def test_the_bot_marks_forwarded_text_and_voice() -> None:
    from aos.adapters.channel.telegram_channel import _secondhand

    chat = SimpleNamespace(type="private")
    message: Any = SimpleNamespace(forward_origin=object(), chat=chat)
    assert _secondhand(message)
    assert not _secondhand(SimpleNamespace(forward_origin=None, chat=chat))
